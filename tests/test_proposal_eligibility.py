"""Tests for proposal eligibility, alternative patterns, interpretation provenance
and proposal generation (Checkpoint 3).

Expected outcomes follow from the proposal policy
(proposal_policies/corrective-relationship-addition.yml), the semantic rule
and the models; they are written out here, not derived from the mechanism.
"""

import copy
import inspect
import json
from dataclasses import replace

import pytest

import feedback.eligibility
import feedback.proposals
from feedback.config import load_proposal_policy, POLICY_DIR
from feedback.eligibility import assess_eligibility
from feedback.proposals import ProposalError, ProposalRegistry, generate_proposal
from fingerprint import sha256_of
from interpreters.dependency_conformance import interpretation_record_id
from proposal_support import (
    CONFLICT, EXPERIMENTAL_MODEL, FIXTURES, INVESTIGATE, INVESTIGATE_EVENTS, NEGATIVE_BINDING,
    ORIGINAL, ROOT, SERVICE, SUBJECT, VALIDATE, VALIDATE_SUBJECT, build, event, evidence_id,
    experimental_dto, reference_dto,
)
from runtime.identity import IdentityMapping
from runtime.invocation import load_observation_binding

INCOMPLETE = event("invocation-103", execution=None, event_time="2026-10-30T10:45:00Z",
                   ingestion_time="2026-10-30T10:45:05Z")
UNDISPUTED_102 = event("invocation-102", execution="investigate-execution-102",
                       event_time="2026-10-30T10:40:00Z", ingestion_time="2026-10-30T10:40:05Z")


@pytest.fixture(scope="module")
def reference():
    return reference_dto()


@pytest.fixture(scope="module")
def experimental():
    return experimental_dto()


@pytest.fixture(scope="module")
def scoping_control(tmp_path_factory):
    return build(ORIGINAL, ROOT / "experiments/traversal-rules-scoping-control.yml",
                 tmp_path_factory.mktemp("scoping"), "scoping-control")


@pytest.fixture(scope="module")
def realizing_component(tmp_path_factory):
    return build(FIXTURES / "alt-realizing-component.archimate", ROOT / "traversal-rules.yml",
                 tmp_path_factory.mktemp("alt1"), "alt-realizing-component")


@pytest.fixture(scope="module")
def composite_parent(tmp_path_factory):
    return build(FIXTURES / "alt-composite-parent.archimate", ROOT / "traversal-rules.yml",
                 tmp_path_factory.mktemp("alt2"), "alt-composite-parent")


# --- The central comparison -------------------------------------------------

def test_architectural_omission_is_eligible(experimental):
    run = experimental.run(INVESTIGATE_EVENTS)
    assessment = run.assessment()
    assert assessment["outcome"] == "eligible" and assessment["proposal_authorised"]
    assert all(c["satisfied"] for c in assessment["criteria"])
    assert len(assessment["criteria"]) == 10
    assert assessment["evidence"]["eligible_evidence_ids"] == [
        evidence_id("invocation-001"), evidence_id("invocation-002")]
    assert assessment["alternative_pattern_assessment"]["status"] == \
        "no_supported_alternative_detected"
    (proposal,) = run.proposals
    assert proposal["relationship"] == {
        "type": "ServingRelationship",
        "source_ea_id": SERVICE, "source_type": "ApplicationService",
        "source_name": "Claims Administration",
        "target_ea_id": INVESTIGATE, "target_type": "BusinessProcess",
        "target_name": "Investigate"}
    assert proposal["support"]["interpretation_id"] == run.interpretation()["interpretation_id"]
    assert proposal["support"]["eligibility_assessment_id"] == assessment["assessment_id"]


def test_documented_dependency_gets_no_proposal(reference):
    run = reference.run(INVESTIGATE_EVENTS)
    assessment = run.assessment()
    assert assessment["outcome"] == "not_applicable"
    assert any("already represented" in r for r in assessment["reasons"])
    assert run.proposals == []


def test_scoping_omission_gets_no_proposal(scoping_control):
    run = scoping_control.run(INVESTIGATE_EVENTS)
    assessment = run.assessment()
    assert assessment["interpretation_classification"] == "outside_selected_scope"
    assert assessment["outcome"] == "not_applicable"
    assert any("reconsidering the architectural scope" in r for r in assessment["reasons"])
    assert run.proposals == []


@pytest.mark.parametrize("process, subject_suffix, outcome", [
    ("assess-fraud-risk", "unresolved:assess-fraud-risk", "unresolved_identity"),
    ("legacy-intake", "unresolved:legacy-intake", "unresolved_identity"),
    ("claim-review", "ambiguous:claim-review", "unresolved_identity"),
    ("claims-handling", "id-46667", "unsupported_relationship_pattern"),
])
def test_unresolved_ambiguous_and_unsupported_get_no_proposal(experimental, process,
                                                              subject_suffix, outcome):
    dto = experimental.with_binding(load_observation_binding(NEGATIVE_BINDING))
    run = dto.run([event(process=process)])
    (assessment,) = run.assessments
    assert assessment["subject_id"] == f"dependency_conformance:{SERVICE}:{subject_suffix}"
    assert assessment["outcome"] == outcome
    assert assessment["reasons"]
    assert run.proposals == []


def test_insufficient_evidence_gets_no_proposal(experimental):
    run = experimental.run([INCOMPLETE])
    assert run.assessment()["interpretation_classification"] == "insufficient_evidence"
    assert run.assessment()["outcome"] == "insufficient_undisputed_evidence"
    assert run.proposals == []


# --- Conflict-aware evidence ------------------------------------------------

def test_conflict_alone_cannot_produce_a_proposal(experimental):
    run = experimental.run(CONFLICT)
    assert run.outcomes_by_subject() == {SUBJECT: "insufficient_undisputed_evidence",
                                         VALIDATE_SUBJECT: "not_applicable"}
    assert run.assessment()["evidence"]["eligible_evidence_ids"] == []
    assert run.proposals == []


def test_conflict_arrival_order_does_not_change_eligibility(experimental):
    forward = experimental.run(CONFLICT)
    backward = experimental.run(list(reversed(CONFLICT)))
    assert forward.interpretations == backward.interpretations
    assert forward.assessments == backward.assessments
    assert forward.proposals == backward.proposals == []


def test_undisputed_evidence_still_supports_a_proposal(experimental):
    run = experimental.run([*CONFLICT, UNDISPUTED_102])
    assessment = run.assessment()
    assert assessment["outcome"] == "eligible"
    assert assessment["evidence"]["eligible_evidence_ids"] == [evidence_id("invocation-102")]
    assert assessment["evidence"]["distinct_process_executions"] == ["investigate-execution-102"]
    assert {e["evidence_id"] for e in assessment["evidence"]["excluded"]} == {
        evidence_id("invocation-101")}
    (proposal,) = run.proposals
    assert proposal["support"]["supporting_evidence_ids"] == [evidence_id("invocation-102")]
    assert {e["kind"] for e in proposal["support"]["excluded_evidence"]} == {"disputed"}


def test_insufficient_remaining_evidence_prevents_a_proposal(experimental):
    run = experimental.run([*CONFLICT, INCOMPLETE])
    assessment = run.assessment()
    assert assessment["interpretation_classification"] == "potential_missing_relationship"
    assert assessment["outcome"] == "insufficient_undisputed_evidence"
    assert {(e["evidence_id"], e["kind"]) for e in assessment["evidence"]["excluded"]} == {
        (evidence_id("invocation-101"), "disputed"),
        (evidence_id("invocation-103"), "incomplete_observation")}
    assert run.proposals == []


def test_identical_duplicates_add_no_support(experimental):
    run = experimental.run([event(), event(), event()])
    assessment = run.assessment()
    assert assessment["evidence"]["eligible_evidence_ids"] == [evidence_id("invocation-001")]
    assert assessment["evidence"]["distinct_process_executions"] == ["exec-1"]
    assert len(run.proposals) == 1


def test_disputed_evidence_is_not_a_second_execution(experimental):
    # The disputing payload names another execution of the same process;
    # the identity is still one disputed observation, not two executions.
    run = experimental.run([event(), event(execution="exec-2")])
    assert run.interpretation()["evidence_assessment"]["disputed_evidence_ids"] == [
        evidence_id("invocation-001")]
    assert run.assessment()["outcome"] == "insufficient_undisputed_evidence"


# --- Alternative architectural representations -------------------------------

@pytest.mark.parametrize("fixture, pattern, relationships", [
    ("realizing_component", "realizing-component-serves-process",
     ["fixture-rel-component-serves-investigate", "id-46995"]),
    ("composite_parent", "serves-composite-parent-process",
     ["fixture-rel-serves-handle-claim", "id-46626"]),
])
def test_alternative_pattern_withholds_the_proposal(request, fixture, pattern, relationships):
    dto = request.getfixturevalue(fixture)
    run = dto.run(INVESTIGATE_EVENTS)
    interpretation, assessment = run.interpretation(), run.assessment()
    # The direct relationship is still reported as potentially missing...
    assert interpretation["classification"] == "potential_missing_relationship"
    rel = interpretation["relationship_assessment"]
    assert (rel["present_in_selected_scope"], rel["present_in_originating_ea"]) == (False, False)
    # ...the pattern is detected and traceable...
    alternatives = assessment["alternative_pattern_assessment"]
    assert alternatives["status"] == "alternative_representation_detected"
    detected = [p for p in alternatives["patterns"] if p["detected"]]
    assert [p["pattern_id"] for p in detected] == [pattern]
    assert sorted(r["id"] for r in detected[0]["relationships"]) == relationships
    assert {SERVICE, INVESTIGATE} <= {e["id"] for e in detected[0]["elements"]}
    assert alternatives["searched_in"]["sha256"] == sha256_of(dto.model)
    # ...and no proposal is generated automatically.
    assert assessment["outcome"] == "semantic_investigation_required"
    assert any("semantic investigation" in r for r in assessment["reasons"])
    assert run.proposals == []


def test_no_supported_alternative_is_not_a_claim_of_absence(experimental):
    alternatives = experimental.run(INVESTIGATE_EVENTS).assessment()[
        "alternative_pattern_assessment"]
    assert alternatives["status"] == "no_supported_alternative_detected"
    assert [p["pattern_id"] for p in alternatives["patterns"]] == [
        "realizing-component-serves-process", "serves-composite-parent-process"]
    assert "does not show that no other representation exists" in alternatives["note"]


# --- Interpretation provenance ----------------------------------------------

def test_subject_is_stable_and_records_are_distinct(reference, experimental, scoping_control):
    records = [dto.run(INVESTIGATE_EVENTS).interpretation()
               for dto in (reference, experimental, scoping_control)]
    assert {r["subject_id"] for r in records} == {r["id"] for r in records} == {SUBJECT}
    assert len({r["interpretation_id"] for r in records}) == 3
    # The scoping control uses the same complete model as the reference.
    ref, _, scoping = records
    assert ref["analytical_context"]["originating_ea_model"] == \
        scoping["analytical_context"]["originating_ea_model"]
    assert ref["analytical_context"]["selected_scope"] != \
        scoping["analytical_context"]["selected_scope"]


def test_equivalent_inputs_give_the_same_records(experimental):
    first, second = experimental.run(INVESTIGATE_EVENTS), experimental.run(
        list(reversed(INVESTIGATE_EVENTS)))
    assert first.interpretation()["interpretation_id"] == \
        second.interpretation()["interpretation_id"]
    assert first.assessment()["assessment_id"] == second.assessment()["assessment_id"]
    assert first.proposals[0]["proposal_id"] == second.proposals[0]["proposal_id"]


def test_record_id_survives_serialisation(experimental):
    record = experimental.run(INVESTIGATE_EVENTS).interpretation()
    assert interpretation_record_id(json.loads(json.dumps(record))) == record["interpretation_id"]


@pytest.mark.parametrize("change", ["evidence", "binding", "as_of"])
def test_relevant_changes_give_distinct_records(experimental, change):
    base = experimental.run(INVESTIGATE_EVENTS).interpretation()
    if change == "evidence":
        changed = experimental.run(INVESTIGATE_EVENTS[:1]).interpretation()
    elif change == "binding":
        binding = experimental.binding
        binding = replace(binding, identity_mappings=(*binding.identity_mappings, IdentityMapping(
            "map-extra", "process", "extra", VALIDATE, "reviewed_for_synthetic_test")))
        changed = experimental.with_binding(binding).run(INVESTIGATE_EVENTS).interpretation()
    else:
        changed = experimental.run(INVESTIGATE_EVENTS,
                                   as_of="2026-10-30T11:02:00Z").interpretation()
    assert changed["subject_id"] == base["subject_id"]
    assert changed["classification"] == base["classification"]
    assert changed["interpretation_id"] != base["interpretation_id"]


def test_proposal_resolves_to_its_exact_interpretation(reference, experimental):
    run = experimental.run(INVESTIGATE_EVENTS)
    other = reference.run(INVESTIGATE_EVENTS).interpretation()
    (proposal,) = run.proposals
    assert other["subject_id"] == proposal["support"]["subject_id"]
    assert other["interpretation_id"] != proposal["support"]["interpretation_id"]
    with pytest.raises(ProposalError):
        generate_proposal(run.assessment(), other, experimental.feedback)


# --- Eligibility: provenance and context -------------------------------------

def test_interpretation_from_another_context_is_stale(experimental, reference):
    run = experimental.run(INVESTIGATE_EVENTS)
    assessment = assess_eligibility(run.interpretation(), run.records, reference.binding,
                                    reference.feedback, reference.scope, reference.skeleton,
                                    reference.context)
    assert assessment["outcome"] == "stale_context"
    assert not assessment["proposal_authorised"]


def test_altered_interpretation_has_inconsistent_provenance(experimental):
    run = experimental.run(INVESTIGATE_EVENTS)
    altered = {**run.interpretation(), "supporting_evidence_ids": [evidence_id("invocation-001")]}
    assessment = assess_eligibility(altered, run.records, experimental.binding,
                                    experimental.feedback, experimental.scope,
                                    experimental.skeleton, experimental.context)
    assert assessment["outcome"] == "inconsistent_provenance"


def test_unsupported_relationship_in_policy_withholds(experimental):
    policy = replace(experimental.feedback.proposal_policy, supported_relationships=())
    feedback = replace(experimental.feedback, proposal_policy=policy)
    run = experimental.run(INVESTIGATE_EVENTS)
    assessment = assess_eligibility(run.interpretation(), run.records, experimental.binding,
                                    feedback, experimental.scope, experimental.skeleton,
                                    experimental.context)
    # The configuration differs from the interpretation's, so it is also stale;
    # the unsupported pattern is still recorded.
    criterion = next(c for c in assessment["criteria"]
                     if c["criterion"] == "supported_candidate_relationship")
    assert criterion["satisfied"] is False
    assert assessment["outcome"] != "eligible"


def test_newly_disputed_evidence_is_seen_at_a_later_assessment(experimental):
    late = event("invocation-001", process="validate", execution="investigate-execution-001",
                 ingestion_time="2026-10-30T11:30:00Z")
    run = experimental.run([INVESTIGATE_EVENTS[0], late])
    assert run.assessment()["outcome"] == "eligible"   # the conflict is not yet known
    later = assess_eligibility(run.interpretation(), run.records, experimental.binding,
                               experimental.feedback, experimental.scope, experimental.skeleton,
                               experimental.context, as_of="2026-10-30T11:31:00Z")
    assert later["outcome"] == "insufficient_undisputed_evidence"


# --- Generation and deduplication -------------------------------------------

def test_multiple_observations_give_one_modification(experimental):
    run = experimental.run([*INVESTIGATE_EVENTS, INVESTIGATE_EVENTS[0]])
    (proposal,) = run.proposals
    assert proposal["support"]["supporting_evidence_ids"] == [
        evidence_id("invocation-001"), evidence_id("invocation-002")]
    assert proposal["support"]["distinct_process_executions"] == [
        "investigate-execution-001", "investigate-execution-002"]


def test_registry_distinguishes_duplicate_and_revision(experimental):
    full, partial = experimental.run(INVESTIGATE_EVENTS), experimental.run(INVESTIGATE_EVENTS[:1])
    (a,), (b,) = full.proposals, partial.proposals
    assert a["candidate_key"] == b["candidate_key"]
    assert a["proposal_id"] != b["proposal_id"]
    registry = ProposalRegistry()
    assert [registry.add(a), registry.add(copy.deepcopy(a)), registry.add(b)] == [
        "created", "duplicate", "revision"]
    assert len(registry) == 1
    assert registry.superseded == [{"candidate_key": a["candidate_key"],
                                    "proposal_id": a["proposal_id"],
                                    "superseded_by": b["proposal_id"]}]


def test_ineligible_assessment_cannot_produce_a_proposal(reference):
    run = reference.run(INVESTIGATE_EVENTS)
    with pytest.raises(ProposalError, match="does not authorise"):
        generate_proposal(run.assessment(), run.interpretation(), reference.feedback)


def test_every_interpretation_gets_an_inspectable_assessment(experimental):
    run = experimental.run([*INVESTIGATE_EVENTS, event("invocation-003", process="validate")])
    assert {a["subject_id"] for a in run.assessments} == {i["subject_id"]
                                                          for i in run.interpretations}
    for a in run.assessments:
        assert a["assessment_id"].startswith("eligibility:")
        assert a["outcome"] == "eligible" or a["reasons"]


def test_proposal_is_a_pending_candidate(experimental):
    (proposal,) = experimental.run(INVESTIGATE_EVENTS).proposals
    assert proposal["proposal_id"].startswith("proposal:")
    assert (proposal["feedback_type"], proposal["operation"]) == ("corrective", "add_relationship")
    assert proposal["validation"] == {"status": "pending", "checks": []}
    assert proposal["review"] == {"status": "pending", "semantic_review_required": True,
                                  "practitioner_approval": "pending"}
    assert proposal["originating_ea_model"]["sha256"] == sha256_of(EXPERIMENTAL_MODEL)
    assert "not an established architectural fact" in proposal["rationale"]
    assert any("Practitioner review" in limitation for limitation in proposal["limitations"])
    assert set(proposal["configuration_provenance"]) == {
        "purpose_profile", "feedback_configuration", "observation_binding", "selected_scope",
        "dto_skeleton", "interpreter"}
    assert proposal["semantic_rule"]["fingerprint"] and proposal["proposal_policy"]["fingerprint"]
    assert not any("confidence" in k or "score" in k for k in json.dumps(proposal).split('"'))


def test_generation_modifies_nothing(experimental):
    scope, skeleton = copy.deepcopy(experimental.scope), copy.deepcopy(experimental.skeleton)
    model_sha = sha256_of(EXPERIMENTAL_MODEL)
    experimental.run(INVESTIGATE_EVENTS)
    assert experimental.scope == scope and experimental.skeleton == skeleton
    assert sha256_of(EXPERIMENTAL_MODEL) == model_sha
    assert INVESTIGATE not in {e["id"] for e in experimental.scope["elements"]}


@pytest.mark.parametrize("module", [feedback.eligibility, feedback.proposals])
def test_mechanism_has_no_scenario_specific_logic(module):
    source = inspect.getsource(module)
    for term in ("id-46", "Claims Administration", "Investigate", "claims-admin", "ground_truth",
                 "expected_outcomes", "exp-0", "removed_relationship"):
        assert term not in source, f"{module.__name__} mentions {term}"


# --- Policy configuration ----------------------------------------------------

def test_policy_refuses_counting_disputed_evidence(tmp_path):
    text = (POLICY_DIR / "corrective-relationship-addition.yml").read_text(encoding="utf-8")
    path = tmp_path / "policy.yml"
    path.write_text(text.replace("exclude_disputed: true", "exclude_disputed: false"),
                    encoding="utf-8")
    with pytest.raises(ValueError, match="exclude_disputed"):
        load_proposal_policy(path)


def test_policy_refuses_unimplemented_operations(tmp_path):
    text = (POLICY_DIR / "corrective-relationship-addition.yml").read_text(encoding="utf-8")
    path = tmp_path / "policy.yml"
    path.write_text(text.replace("operation: add_relationship", "operation: delete_relationship"),
                    encoding="utf-8")
    with pytest.raises(ValueError, match="operation"):
        load_proposal_policy(path)
