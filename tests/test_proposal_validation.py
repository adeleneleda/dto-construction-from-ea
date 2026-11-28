"""Tests for proposal validation (Checkpoint 3).

A valid ServingRelationship proposal (Claims Administration -> Investigate,
experimental model) is validated as generated and then with one thing
changed at a time. Expected statuses follow the documented status model:
`invalid` when the proposal is wrong in itself, `stale` when its context has
changed, `valid_within_supported_constraints` otherwise.
"""

import copy
import inspect
from dataclasses import replace

import pytest

import feedback.proposal_validation
from feedback.config import load_semantic_rule
from feedback.proposal_validation import INVALID, STALE, VALID, validate_proposal, \
    with_validation
from feedback.proposals import proposal_record_id
from fingerprint import sha256_of
from proposal_support import (
    EXPERIMENTAL_MODEL, INVESTIGATE, INVESTIGATE_EVENTS, ROOT, SERVICE, VALIDATE, event,
    evidence_id, experimental_dto, reference_dto,
)
from runtime.invocation import load_observation_binding

LATER = "2026-10-30T11:31:00Z"


@pytest.fixture(scope="module")
def experimental():
    return experimental_dto()


@pytest.fixture(scope="module")
def run(experimental):
    return experimental.run(INVESTIGATE_EVENTS)


def validate(run, proposal=None, interpretations=None, assessments=None, records=None,
             dto=None, feedback=None, binding=None, as_of=None):
    dto = dto or run.dto
    return validate_proposal(
        proposal or run.proposals[0],
        run.interpretations if interpretations is None else interpretations,
        run.assessments if assessments is None else assessments,
        run.records if records is None else records,
        binding or dto.binding, feedback or dto.feedback, dto.scope, dto.skeleton, dto.context,
        as_of or run.as_of)


def altered(run, recompute_id=True, **relationship):
    proposal = copy.deepcopy(run.proposals[0])
    proposal["relationship"].update(relationship)
    if recompute_id:
        proposal["proposal_id"] = proposal_record_id(proposal)
    return proposal


def failed(result):
    return set(result["failed_checks"])


# --- Valid proposal ---------------------------------------------------------

def test_valid_proposal(run):
    result = validate(run)
    assert result["status"] == VALID == "valid_within_supported_constraints"
    assert result["failed_checks"] == []
    assert result["dimensions"] == {
        "structural_admissibility": True, "evidential_sufficiency": True,
        "provenance_consistency": True,
        "semantic_appropriateness": "not_assessed: requires practitioner review",
        "practitioner_approval": "pending"}
    assert {c["category"] for c in result["checks"]} == {
        "schema", "architectural", "evidential", "interpretation", "eligibility",
        "configuration", "integrity"}
    assert all(c["detail"] for c in result["checks"])
    assert result["reproduced_eligibility_outcome"] == "eligible"


def test_validation_does_not_change_the_proposal_identity(run):
    result = validate(run)
    validated = with_validation(run.proposals[0], result)
    assert validated["proposal_id"] == proposal_record_id(validated) == \
        run.proposals[0]["proposal_id"]
    assert validated["validation"]["status"] == VALID
    assert validated["review"]["status"] == "pending"


def test_validation_modifies_nothing(run, experimental):
    scope, skeleton = copy.deepcopy(experimental.scope), copy.deepcopy(experimental.skeleton)
    sha = sha256_of(EXPERIMENTAL_MODEL)
    validate(run)
    assert (experimental.scope, experimental.skeleton) == (scope, skeleton)
    assert sha256_of(EXPERIMENTAL_MODEL) == sha


# --- Architectural checks ---------------------------------------------------

@pytest.mark.parametrize("change, expected_failures", [
    # An ApplicationComponent as source.
    ({"source_ea_id": "id-46918", "source_type": "ApplicationComponent"},
     {"source_type", "relationship_direction"}),
    # A BusinessFunction as target.
    ({"target_ea_id": "id-46667", "target_type": "BusinessFunction"},
     {"target_type", "relationship_direction"}),
    # An element that is not in the model.
    ({"target_ea_id": "id-99999"}, {"target_endpoint_exists", "target_type"}),
    # An unsupported relationship type.
    ({"type": "FlowRelationship"}, {"relationship_type_supported"}),
])
def test_structurally_inadmissible_proposals_are_invalid(run, change, expected_failures):
    result = validate(run, altered(run, **change))
    assert result["status"] == INVALID
    assert expected_failures <= failed(result)
    assert result["dimensions"]["structural_admissibility"] is False


def test_reversed_direction_is_invalid(run):
    result = validate(run, altered(run, source_ea_id=INVESTIGATE, source_type="BusinessProcess",
                                   target_ea_id=SERVICE, target_type="ApplicationService"))
    assert result["status"] == INVALID
    (check,) = [c for c in result["checks"] if c["check"] == "relationship_direction"]
    assert not check["passed"] and "reversed" in check["detail"]


def test_existing_direct_relationship_is_detected(run):
    # Retargeted at Validate, which Claims Administration already serves (id-46975).
    result = validate(run, altered(run, target_ea_id=VALIDATE, target_name="Validate"))
    (check,) = [c for c in result["checks"] if c["check"] == "no_equivalent_direct_relationship"]
    assert not check["passed"] and "id-46975" in check["detail"]


def test_altered_proposal_is_invalid(run):
    result = validate(run, altered(run, recompute_id=False, target_ea_id=VALIDATE))
    assert result["status"] == INVALID
    assert "proposal_record_intact" in failed(result)


# --- Evidential checks ------------------------------------------------------

def test_missing_evidence_reference_is_invalid(run):
    proposal = copy.deepcopy(run.proposals[0])
    proposal["support"]["supporting_evidence_ids"] = []
    proposal["proposal_id"] = proposal_record_id(proposal)
    result = validate(run, proposal)
    assert result["status"] == INVALID
    assert "evidence_references_present" in failed(result)


def test_missing_supporting_evidence_makes_the_proposal_stale(run):
    result = validate(run, records=[r for r in run.records
                                    if r.id != evidence_id("invocation-002")])
    assert result["status"] == STALE
    assert {"evidence_resolvable", "eligibility_reproducible"} <= failed(result)


def test_no_remaining_evidence_is_insufficient(run):
    result = validate(run, records=[])
    assert result["status"] == STALE
    assert {"evidence_resolvable", "evidence_meets_rule"} <= failed(result)
    assert result["dimensions"]["evidential_sufficiency"] is False


def test_newly_disputed_evidence_makes_the_proposal_stale(experimental, run):
    late = event("invocation-001", process="validate", execution="investigate-execution-001",
                 ingestion_time="2026-10-30T11:30:00Z")
    store, _, _ = experimental.register([*INVESTIGATE_EVENTS, late])
    now = validate(run, records=store.versions(), as_of=LATER)
    assert now["status"] == STALE
    assert "evidence_undisputed" in failed(now)
    # Validated as of the original time, the later conflict is not yet known.
    assert validate(run, records=store.versions())["status"] == VALID


def test_evidence_about_other_subjects_is_rejected(run):
    result = validate(run, altered(run, target_ea_id=VALIDATE, target_name="Validate"))
    assert result["status"] == INVALID
    assert {"evidence_relevant_to_subjects", "interpretation_concerns_subjects",
            "interpretation_supports_candidate", "proposal_consistent_with_eligibility"} <= \
        failed(result)


# --- Interpretation and eligibility checks -----------------------------------

def test_missing_interpretation_is_invalid(run):
    result = validate(run, interpretations=[])
    assert result["status"] == INVALID
    assert "interpretation_exists" in failed(result)


def test_altered_interpretation_is_invalid(run):
    interpretations = [{**i, "rationale": "changed"} for i in run.interpretations]
    result = validate(run, interpretations=interpretations)
    assert result["status"] == INVALID
    assert {"interpretation_intact", "eligibility_reproducible"} <= failed(result)


def test_missing_or_inconsistent_eligibility_is_invalid(run):
    assert "eligibility_exists" in failed(validate(run, assessments=[]))
    tampered = [{**a, "outcome": "eligible", "proposal_authorised": True,
                 "evidence": {**a["evidence"], "eligible_evidence_ids": []}}
                for a in run.assessments]
    result = validate(run, assessments=tampered)
    assert result["status"] == INVALID
    assert "eligibility_intact" in failed(result)


# --- Context and configuration checks ----------------------------------------

def test_different_ea_model_makes_the_proposal_stale(run):
    reference = reference_dto()
    store, _, _ = reference.register(INVESTIGATE_EVENTS)
    result = validate(run, dto=reference, records=store.versions())
    assert result["status"] == STALE
    assert {"model_fingerprint", "no_equivalent_direct_relationship",
            "selected_scope_fingerprint", "dto_skeleton_fingerprint"} <= failed(result)


def test_stale_model_fingerprint_in_the_proposal(run):
    proposal = copy.deepcopy(run.proposals[0])
    proposal["originating_ea_model"]["sha256"] = "0" * 64
    proposal["proposal_id"] = proposal_record_id(proposal)
    result = validate(run, proposal)
    assert result["status"] != VALID
    assert "model_fingerprint" in failed(result)


def test_modified_semantic_rule_makes_the_proposal_stale(run, experimental):
    rule = load_semantic_rule(ROOT / "experiments/fixtures/service-invocation-to-serving-modified.yml")
    assert (rule.id, rule.version) == (experimental.feedback.semantic_rule.id,
                                       experimental.feedback.semantic_rule.version)
    result = validate(run, feedback=replace(experimental.feedback, semantic_rule=rule))
    assert result["status"] == STALE
    assert {"semantic_rule_fingerprint", "feedback_configuration_fingerprint"} <= failed(result)


def test_modified_binding_makes_the_proposal_stale(run):
    binding = load_observation_binding(ROOT / "experiments/fixtures/process-tracing-modified.yml")
    assert binding.id == run.dto.binding.id
    result = validate(run, binding=binding)
    assert result["status"] == STALE
    assert "observation_binding_fingerprint" in failed(result)


def test_modified_policy_makes_the_proposal_stale(run, experimental):
    policy = replace(experimental.feedback.proposal_policy, limitations=())
    result = validate(run, feedback=replace(experimental.feedback, proposal_policy=policy))
    assert result["status"] == STALE
    assert "proposal_policy_fingerprint" in failed(result)


def test_validator_has_no_scenario_specific_logic():
    source = inspect.getsource(feedback.proposal_validation)
    for term in ("id-46", "Claims Administration", "Investigate", "claims-admin", "ground_truth",
                 "expected_outcomes", "exp-0"):
        assert term not in source


# --- Supported schema, feedback type, operation and candidate key (Checkpoint 4) ---
# A recomputed proposal_id makes an altered proposal intact again: identity is
# not permissibility, so the altered content must be refused on its own terms.

def altered_top_level(run, recompute_id=True, **fields):
    proposal = copy.deepcopy(run.proposals[0])
    proposal.update(fields)
    if recompute_id:
        proposal["proposal_id"] = proposal_record_id(proposal)
    return proposal


@pytest.mark.parametrize("fields, check", [
    ({"operation": "delete_relationship"}, "operation_supported"),
    ({"operation": "modify_relationship"}, "operation_supported"),
    ({"operation": "add_element"}, "operation_supported"),
    ({"operation": "delete_element"}, "operation_supported"),
    ({"feedback_type": "prescriptive"}, "feedback_type_supported"),
    ({"schema_version": "2.0"}, "schema_version_supported"),
    ({"candidate_key": "add_relationship:ServingRelationship:id-46909->id-46659@x"},
     "candidate_key_consistent"),
])
def test_unsupported_proposal_content_is_invalid_even_with_recomputed_id(run, fields, check):
    proposal = altered_top_level(run, **fields)
    result = validate(run, proposal)
    assert "proposal_record_intact" not in failed(result)
    assert result["status"] == INVALID
    assert check in failed(result)


@pytest.mark.parametrize("rel_type", ["FlowRelationship", "AssignmentRelationship",
                                      "CompositionRelationship"])
def test_unsupported_relationship_type_is_invalid_even_with_recomputed_id(run, rel_type):
    result = validate(run, altered(run, type=rel_type))
    assert result["status"] == INVALID
    assert "relationship_type_supported" in failed(result)
    # The candidate_key names the original type, so it no longer matches either.
    assert "candidate_key_consistent" in failed(result)


def test_changed_operation_also_breaks_the_candidate_key(run):
    result = validate(run, altered_top_level(run, operation="delete_relationship"))
    assert {"operation_supported", "candidate_key_consistent"} <= failed(result)


def test_incomplete_proposal_record_is_invalid_without_further_checks(run):
    proposal = copy.deepcopy(run.proposals[0])
    del proposal["relationship"]["target_ea_id"]
    proposal["proposal_id"] = proposal_record_id(proposal)
    result = validate(run, proposal)
    assert result["status"] == INVALID
    assert failed(result) == {"proposal_record_complete"}
    assert {c["category"] for c in result["checks"]} == {"integrity", "schema"}


def test_schema_checks_pass_for_the_generated_proposal(run):
    result = validate(run)
    schema = {c["check"]: c["passed"] for c in result["checks"] if c["category"] == "schema"}
    assert schema == {"schema_version_supported": True, "feedback_type_supported": True,
                      "operation_supported": True, "proposal_record_complete": True,
                      "candidate_key_consistent": True}
