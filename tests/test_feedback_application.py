"""Tests for application-time revalidation and non-destructive application (Checkpoint 4).

An accepted proposal is applied only after it has been revalidated against
the model being modified, with the evidence known at application time.
Every refusal leaves the originating model unchanged and publishes nothing.
"""

import copy
import inspect
from dataclasses import replace

import pytest

import archimate.model_update
import feedback.application
from application_support import APPLIED_AT, Feedback
from archimate.archi_file import load_model
from feedback.application import (
    ALREADY_APPLIED, APPLIED, INVALID_PROPOSAL, MODEL_INTEGRITY_FAILURE, STALE_PROPOSAL,
    UNSUPPORTED_OPERATION, relationship_id_for,
)
from feedback.config import load_semantic_rule
from feedback.proposals import proposal_record_id
from fingerprint import sha256_of
from proposal_support import (
    EXPERIMENTAL_MODEL, INVESTIGATE, INVESTIGATE_EVENTS, ORIGINAL, ROOT, SERVICE, build, event, evidence_id,
    reference_dto,
)

RULES = ROOT / "traversal-rules.yml"
EXPERIMENTAL_SHA256 = "85d6d8e8e72fe47c35852b9ae0fe6022b0887aa798e155145ab726bb8d95fbf1"
ORIGINAL_SHA256 = "91b8ee8191805c986cd469fa719cfd1e16a940aff4ebab4b51f9213cc103fa5c"
# A second payload for invocation-001, known after the review and before the application.
POST_REVIEW_CONFLICT = event("invocation-001", process="validate",
                             execution="investigate-execution-001",
                             ingestion_time="2026-10-30T12:02:00Z")


@pytest.fixture(scope="module")
def fb():
    return Feedback()


@pytest.fixture(scope="module")
def applied(fb, tmp_path_factory):
    out = tmp_path_factory.mktemp("applied") / "corrected-ea-model.archimate"
    result, change, validation = fb.apply(out)
    return {"path": out, "result": result, "change": change, "validation": validation}


def serving(path, source=SERVICE, target=INVESTIGATE):
    _, _, rels = load_model(path)
    return [r["id"] for r in rels if (r["type"], r["source"], r["target"]) ==
            ("ServingRelationship", source, target)]


def refused(result, output, outcome):
    assert result["outcome"] == outcome, result["rationale"]
    assert not result["applied"] and result["change_id"] is None
    assert result["originating_model"]["unchanged"]
    assert not output.exists()
    assert result["rationale"]


# --- Successful application --------------------------------------------------

def test_accepted_valid_proposal_is_applied(applied):
    result = applied["result"]
    assert result["outcome"] == APPLIED and result["applied"]
    assert applied["validation"]["status"] == "valid_within_supported_constraints"
    assert applied["validation"]["validated_as_of"] == APPLIED_AT
    assert result["review_assessment"]["outcome"] == "review_accepted"


def test_new_model_has_exactly_one_supported_relationship(applied, fb):
    rel_id = relationship_id_for(fb.proposal)
    assert serving(applied["path"]) == [rel_id]
    _, nodes, _ = load_model(applied["path"])
    assert nodes[rel_id]["properties"]["dto-feedback:proposal_id"] == fb.proposal["proposal_id"]


def test_relationship_id_is_new_and_not_the_removed_one(applied, fb):
    rel_id = relationship_id_for(fb.proposal)
    assert rel_id != "id-46934" and rel_id.startswith("id-") and len(rel_id) == 35
    _, original, _ = load_model(EXPERIMENTAL_MODEL)
    assert rel_id not in original


def test_model_identity_preserved_and_content_unchanged(applied):
    model, nodes, _ = load_model(applied["path"])
    original_model, original, _ = load_model(EXPERIMENTAL_MODEL)
    assert model == original_model
    assert len(nodes) == len(original) + 1
    assert all(nodes[i] == original[i] for i in original)
    assert sha256_of(applied["path"]) != EXPERIMENTAL_SHA256


def test_originating_and_original_models_unchanged(applied):
    assert sha256_of(EXPERIMENTAL_MODEL) == EXPERIMENTAL_SHA256
    assert sha256_of(ORIGINAL) == ORIGINAL_SHA256


def test_change_record(applied, fb):
    change, result = applied["change"], applied["result"]
    assert change["change_id"].startswith("architecture-change:")
    assert change["proposal_id"] == fb.proposal["proposal_id"]
    assert change["review_decision_id"] == fb.review["review_decision_id"]
    assert change["application_validation_id"] == applied["validation"]["validation_id"]
    assert change["originating_model"]["sha256"] == EXPERIMENTAL_SHA256
    assert change["updated_model"]["sha256"] == sha256_of(applied["path"])
    assert change["updated_model"]["predecessor_sha256"] == EXPERIMENTAL_SHA256
    assert change["updated_model"]["model_id"] == change["originating_model"]["model_id"]
    assert change["applied_relationship"]["relationship_id"] == relationship_id_for(fb.proposal)
    assert change["views_changed"] == []
    assert change["integrity_verification"]["loader"]["exactly_one_equivalent_relationship"]
    assert result["change_id"] == change["change_id"]


def test_equivalent_inputs_give_identical_outputs(fb, applied, tmp_path):
    out = tmp_path / applied["path"].name       # the file name is part of the change record
    result, change, _ = fb.apply(out)
    assert out.read_bytes() == applied["path"].read_bytes()
    assert change["change_id"] == applied["change"]["change_id"]
    assert result["application_id"] == applied["result"]["application_id"]


def test_never_writes_the_originating_model(fb, tmp_path):
    result, _, _ = fb.apply(EXPERIMENTAL_MODEL)
    assert result["outcome"] == "application_failed"
    assert sha256_of(EXPERIMENTAL_MODEL) == EXPERIMENTAL_SHA256


# --- Review ------------------------------------------------------------------

@pytest.mark.parametrize("review, outcome", [
    (None, "review_required"),
    ("rejected", "review_rejected"),
])
def test_unaccepted_proposals_are_not_applied(fb, tmp_path, review, outcome):
    if review == "rejected":
        review = fb.decide(decision="rejected")
    result, _, _ = fb.apply(tmp_path / "m.archimate", review=review)
    refused(result, tmp_path / "m.archimate", outcome)


def test_altered_proposal_with_recomputed_id_is_refused(fb, tmp_path):
    proposal = {**copy.deepcopy(fb.proposal), "rationale": "Altered after review."}
    proposal["proposal_id"] = proposal_record_id(proposal)
    result, _, validation = fb.apply(tmp_path / "m.archimate", proposal=proposal)
    # Valid in itself, but not what was reviewed.
    assert validation["status"] == "valid_within_supported_constraints"
    refused(result, tmp_path / "m.archimate", "review_mismatch")


# --- Application-time revalidation --------------------------------------------

def test_late_conflict_historically_valid_but_stale_at_application(fb, tmp_path):
    store, _, _ = fb.dto.register([*INVESTIGATE_EVENTS, POST_REVIEW_CONFLICT])
    records = store.versions()
    historical = fb.validate(fb.proposal, "2026-10-30T12:00:00Z", records=records)
    assert historical["status"] == "valid_within_supported_constraints"
    result, _, validation = fb.apply(tmp_path / "m.archimate",
                                     context=fb.context(records=records))
    refused(result, tmp_path / "m.archimate", STALE_PROPOSAL)
    assert "evidence_undisputed" in validation["failed_checks"]
    # The accepted proposal keeps its supporting evidence: it is not silently revised.
    assert fb.proposal["support"]["supporting_evidence_ids"] == [
        evidence_id("invocation-001"), evidence_id("invocation-002")]


def test_missing_evidence_at_application(fb, tmp_path):
    records = [r for r in fb.run.records if r.id != evidence_id("invocation-002")]
    result, _, validation = fb.apply(tmp_path / "m.archimate",
                                     context=fb.context(records=records))
    refused(result, tmp_path / "m.archimate", STALE_PROPOSAL)
    assert "evidence_resolvable" in validation["failed_checks"]


def test_changed_semantic_rule_or_policy(fb, tmp_path):
    rule = load_semantic_rule(ROOT / "experiments/fixtures/service-invocation-to-serving-modified.yml")
    for feedback, check in (
            (replace(fb.dto.feedback, semantic_rule=rule), "semantic_rule_fingerprint"),
            (replace(fb.dto.feedback, proposal_policy=replace(
                fb.dto.feedback.proposal_policy, version="1.1")), "proposal_policy_fingerprint")):
        result, _, validation = fb.apply(tmp_path / "m.archimate",
                                         context=fb.context(feedback=feedback))
        refused(result, tmp_path / "m.archimate", STALE_PROPOSAL)
        assert check in validation["failed_checks"]


def test_relationship_already_documented(fb, tmp_path):
    dto = reference_dto()
    result, _, validation = fb.apply(tmp_path / "m.archimate", context=fb.context(dto=dto))
    refused(result, tmp_path / "m.archimate", STALE_PROPOSAL)
    assert {"model_fingerprint", "no_equivalent_direct_relationship"} <= set(
        validation["failed_checks"])
    assert serving(ORIGINAL) == ["id-46934"]


def test_inconsistent_application_context(fb, tmp_path):
    result, _, validation = fb.apply(tmp_path / "m.archimate",
                                     context=fb.context(model_path=ORIGINAL))
    refused(result, tmp_path / "m.archimate", MODEL_INTEGRITY_FAILURE)
    assert validation is None


@pytest.mark.parametrize("fields, outcome", [
    ({"operation": "delete_relationship"}, UNSUPPORTED_OPERATION),
    ({"operation": "add_element"}, UNSUPPORTED_OPERATION),
    ({"feedback_type": "prescriptive"}, UNSUPPORTED_OPERATION),
    ({"schema_version": "2.0"}, INVALID_PROPOSAL),
])
def test_unsupported_requests_are_refused_even_if_reviewed(fb, tmp_path, fields, outcome):
    proposal = {**copy.deepcopy(fb.proposal), **fields}
    proposal["proposal_id"] = proposal_record_id(proposal)
    result, _, _ = fb.apply(tmp_path / "m.archimate", proposal=proposal)
    refused(result, tmp_path / "m.archimate", outcome)


@pytest.mark.parametrize("relationship, check", [
    ({"target_ea_id": "id-99999"}, "target_endpoint_exists"),
    ({"target_ea_id": "id-46667", "target_type": "BusinessFunction"}, "target_type"),
    ({"source_ea_id": INVESTIGATE, "source_type": "BusinessProcess",
      "target_ea_id": SERVICE, "target_type": "ApplicationService"}, "relationship_direction"),
])
def test_wrong_endpoints_are_refused(fb, tmp_path, relationship, check):
    proposal = copy.deepcopy(fb.proposal)
    proposal["relationship"].update(relationship)
    proposal["proposal_id"] = proposal_record_id(proposal)
    result, _, validation = fb.apply(tmp_path / "m.archimate", proposal=proposal)
    refused(result, tmp_path / "m.archimate", INVALID_PROPOSAL)
    assert check in validation["failed_checks"]


# --- Repeated application and integrity failures -----------------------------

def test_repeated_application_adds_nothing(fb, applied, tmp_path):
    dto = build(applied["path"], RULES, tmp_path, "corrected")
    for change_records in ([applied["change"]], []):
        result, _, _ = fb.apply(tmp_path / "again.archimate",
                                context=fb.context(dto=dto, change_records=change_records))
        refused(result, tmp_path / "again.archimate", ALREADY_APPLIED)
        assert result["already_applied_by"]["relationship_id"] == relationship_id_for(fb.proposal)
    assert len(serving(applied["path"])) == 1


def test_serialisation_failure_publishes_nothing(fb, tmp_path):
    out = tmp_path / "m.archimate"
    result, change, _ = fb.apply(out, serialise=lambda text: text[: len(text) // 2])
    refused(result, out, MODEL_INTEGRITY_FAILURE)
    assert change is None
    assert list(tmp_path.iterdir()) == []


def test_semantic_corruption_is_detected(fb, tmp_path):
    out = tmp_path / "m.archimate"
    result, _, _ = fb.apply(out, serialise=lambda t: t.replace('name="Validate"', 'name="X"', 1))
    refused(result, out, MODEL_INTEGRITY_FAILURE)


# --- Independence from ground truth -------------------------------------------

def test_application_does_not_use_ground_truth_or_the_reference_model():
    for module in (feedback.application, archimate.model_update):
        source = inspect.getsource(module)
        for term in ("id-46934", "ArchiSurance", "ground_truth", "expected_outcomes", "exp-0",
                     "Investigate", "Claims Administration"):
            assert term not in source, (module.__name__, term)


def test_application_works_without_the_reference_model(fb, tmp_path, monkeypatch):
    """Copy the experimental model elsewhere, then apply from an empty working directory."""
    model = tmp_path / "experimental.archimate"
    model.write_bytes(EXPERIMENTAL_MODEL.read_bytes())
    monkeypatch.chdir(tmp_path)
    context = fb.context(model_path=model)
    result, _, _ = fb.apply(tmp_path / "out" / "m.archimate", context=context)
    assert result["outcome"] == APPLIED


# --- Output-path protection (Checkpoint 5) -------------------------------------

def test_existing_unrelated_output_is_not_overwritten(fb, tmp_path):
    out = tmp_path / "m.archimate"
    out.write_text("unrelated content", encoding="utf-8")
    result, change, _ = fb.apply(out)
    assert result["outcome"] == "application_failed" and change is None
    assert "not overwritten" in result["rationale"]
    assert out.read_text(encoding="utf-8") == "unrelated content"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["m.archimate"]


def test_identical_existing_output_is_reused(fb, applied, tmp_path):
    out = tmp_path / applied["path"].name
    out.write_bytes(applied["path"].read_bytes())
    result, change, _ = fb.apply(out)
    assert result["outcome"] == APPLIED
    assert change["change_id"] == applied["change"]["change_id"]
    assert out.read_bytes() == applied["path"].read_bytes()
    assert sorted(p.name for p in tmp_path.iterdir()) == [out.name]


def test_explicit_replacement(fb, applied, tmp_path):
    out = tmp_path / applied["path"].name
    out.write_text("stale generated output", encoding="utf-8")
    result, _, _ = fb.apply(out, replace_existing=True)
    assert result["outcome"] == APPLIED
    assert out.read_bytes() == applied["path"].read_bytes()


def test_temporary_file_does_not_collide_with_an_existing_file(fb, tmp_path):
    out = tmp_path / "m.archimate"
    neighbour = tmp_path / "m.archimate.tmp"
    neighbour.write_text("keep me", encoding="utf-8")
    result, _, _ = fb.apply(out)
    assert result["outcome"] == APPLIED
    assert neighbour.read_text(encoding="utf-8") == "keep me"
