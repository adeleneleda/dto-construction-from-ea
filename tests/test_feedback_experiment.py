"""Tests for the dependency conformance experiment (exp-02, Checkpoint 2).

The same synthetic invocation observations are interpreted in three
conditions. Expected values are written out here, independently of the
experiment specification and the generated results.
"""

import json
from pathlib import Path

import pytest

from experiments.feedback_conditions import compare_dependency_conditions, evaluate_feedback
from fingerprint import sha256_of
from run_feedback_experiment import check_models, load_spec, run

ROOT = Path(__file__).resolve().parent.parent
SPEC_FILE = ROOT / "experiments/exp-02-dependency-conformance.yml"
EXP01 = ROOT / "output/experiments/exp-01-removed-serving-relationship"
COMMITTED = ROOT / "output/experiments/exp-02-dependency-conformance"
ORIGINAL_SHA256 = "91b8ee8191805c986cd469fa719cfd1e16a940aff4ebab4b51f9213cc103fa5c"
EXPERIMENTAL_SHA256 = "85d6d8e8e72fe47c35852b9ae0fe6022b0887aa798e155145ab726bb8d95fbf1"

SERVICE, INVESTIGATE, VALIDATE, NOTIFY = "id-46909", "id-46627", "id-46659", "id-46643"
INVESTIGATE_EVIDENCE = ["synthetic-process-tracing:invocation-001",
                        "synthetic-process-tracing:invocation-002"]


def absolute(spec):
    """The spec with its file paths resolved against the repository root."""
    def fix(section, keys):
        return {**section, **{k: str(ROOT / section[k]) for k in keys if k in section}}
    return {
        **spec,
        "shared": fix(spec["shared"], ("purpose_profile", "binding", "events", "feedback",
                                       "invocation_binding", "invocation_events")),
        "conditions": {n: fix(c, ("model", "traversal_rules"))
                       for n, c in spec["conditions"].items()},
        "negative_controls": fix(spec["negative_controls"],
                                 ("invocation_binding", "invocation_events")),
    }


def without_evaluation_metadata(spec):
    return {k: v for k, v in spec.items() if k not in ("ground_truth", "expected_outcomes")}


@pytest.fixture(scope="module")
def spec():
    return absolute(load_spec(SPEC_FILE))


@pytest.fixture(scope="module")
def experiment(spec, tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("exp-02")
    check_models(spec)
    conditions, negative = run(without_evaluation_metadata(spec), out_dir)
    return {"dir": out_dir, "conditions": conditions, "negative": negative,
            "comparison": compare_dependency_conditions(conditions)}


def interpretations(experiment, condition):
    return {(r["architectural_subjects"]["service_ea_id"],
             r["architectural_subjects"]["process_ea_id"]): r
            for r in experiment["conditions"][condition]["dependency-interpretations"]
            ["interpretations"]}


def scope_ids(experiment, condition, key):
    return sorted(i["id"] for i in experiment["conditions"][condition]["selected-scope"][key])


# --- The central comparison ------------------------------------------------

@pytest.mark.parametrize("condition, classification, in_subset, in_ea", [
    ("reference", "documented_dependency", True, True),
    ("experimental", "potential_missing_relationship", False, False),
    ("scoping-control", "outside_selected_scope", False, True),
])
def test_same_observation_different_interpretation(experiment, condition, classification,
                                                   in_subset, in_ea):
    record = interpretations(experiment, condition)[(SERVICE, INVESTIGATE)]
    resolution = record["identity_resolution"]
    assert [r["status"] for r in resolution["service"]] == ["resolved"]
    assert [r["status"] for r in resolution["process"]] == ["resolved"]
    assert record["classification"] == classification
    assessment = record["relationship_assessment"]
    assert assessment["present_in_selected_scope"] is in_subset
    assert assessment["present_in_originating_ea"] is in_ea
    assert record["supporting_evidence_ids"] == INVESTIGATE_EVIDENCE


def test_conditions_receive_the_same_observations(experiment):
    assert experiment["comparison"]["same_accepted_observations"]
    for outputs in experiment["conditions"].values():
        assert outputs["invocation-evidence"]["rejected"] == []


def test_comparison_reports_the_three_outcomes(experiment):
    (row,) = [s for s in experiment["comparison"]["subjects"]
              if s["process_ea_id"] == INVESTIGATE]
    assert {n: r["classification"] for n, r in row["by_condition"].items()} == {
        "reference": "documented_dependency",
        "experimental": "potential_missing_relationship",
        "scoping-control": "outside_selected_scope"}
    assert row["classification_differs"]


def test_validate_is_only_affected_by_scoping(experiment):
    classifications = {c: interpretations(experiment, c)[(SERVICE, VALIDATE)]["classification"]
                       for c in experiment["conditions"]}
    assert classifications == {"reference": "documented_dependency",
                               "experimental": "documented_dependency",
                               "scoping-control": "outside_selected_scope"}


def test_scoping_control_keeps_the_complete_model(experiment):
    assert scope_ids(experiment, "scoping-control", "elements") == [
        "id-46630", "id-46667", SERVICE, "id-46918"]
    assert scope_ids(experiment, "scoping-control", "relationships") == [
        "id-46973", "id-46984", "id-46995"]
    source = experiment["conditions"]["scoping-control"]["selected-scope"]["source"]
    assert source["sha256"] == ORIGINAL_SHA256


# --- Existing behaviour is preserved ----------------------------------------

def test_models_are_unchanged(experiment):
    assert sha256_of(ROOT / "ArchiSurance.archimate") == ORIGINAL_SHA256
    assert sha256_of(EXP01 / "experimental-ea-model.archimate") == EXPERIMENTAL_SHA256


def test_detection_changes_no_architectural_or_dto_artefact(experiment):
    for name, items in experiment["comparison"]["integrity"].items():
        assert items == {"ea_model": True, "selected-scope": True, "dto-skeleton": True,
                         "evidence": True, "interpretations": True}, name


@pytest.mark.parametrize("condition", ["reference", "experimental"])
def test_scope_and_skeleton_match_checkpoint_1(experiment, condition):
    outputs = experiment["conditions"][condition]
    for name in ("selected-scope", "dto-skeleton"):
        committed = json.loads((EXP01 / f"{condition}-{name}.json").read_text(encoding="utf-8"))
        ours = {k: v for k, v in outputs[name].items() if k != "source"}
        theirs = {k: v for k, v in committed.items() if k != "source"}
        assert ours == theirs, name


def test_investigate_does_not_enter_the_experimental_scope(experiment):
    assert INVESTIGATE not in scope_ids(experiment, "experimental", "elements")
    assert "id-46934" not in scope_ids(experiment, "experimental", "relationships")


def test_invocations_create_no_operational_entities(experiment):
    for outputs in experiment["conditions"].values():
        assert [s["source_identity"] for s in outputs["evidence"]["service_instances"]] == [
            "claims-admin-prod"]
        assert {a["attribute"] for a in outputs["evidence"]["state_assertions"]} == {
            "health_status"}
        assert "service_instances" not in outputs["invocation-evidence"]
        assert "state_assertions" not in outputs["invocation-evidence"]


def test_service_exposure_findings_unchanged(experiment):
    exposure = experiment["comparison"]["service_exposure"]
    assert exposure["reference"] == [INVESTIGATE, NOTIFY, VALIDATE]
    assert exposure["experimental"] == [NOTIFY, VALIDATE]
    # The discrepancy does not make Investigate potentially exposed.
    records = experiment["conditions"]["experimental"]["interpretations"]["interpretations"]
    assert all(r["target_ea_id"] != INVESTIGATE for r in records)


def test_information_gaps_unchanged(experiment):
    gaps = experiment["comparison"]["information_gaps"]
    standard = ["missing_identity_binding", "missing_observation_source",
                "unverified_event_semantics"]
    assert gaps["reference"] == gaps["experimental"] == standard
    assert gaps["scoping-control"] == [*standard, "missing_ea_context"]


# --- Negative controls ------------------------------------------------------

def test_negative_controls_establish_no_missing_relationship(experiment):
    records = experiment["negative"]["dependency-interpretations"]["interpretations"]
    assert {r["id"].removeprefix("dependency_conformance:"): r["classification"]
            for r in records} == {
        f"{SERVICE}:{VALIDATE}": "documented_dependency",
        f"{SERVICE}:{INVESTIGATE}": "insufficient_evidence",
        f"{SERVICE}:unresolved:assess-fraud-risk": "unresolved_identity",
        f"{SERVICE}:unresolved:legacy-intake": "unresolved_identity",
        f"{SERVICE}:ambiguous:claim-review": "ambiguous_identity",
        f"{SERVICE}:id-46667": "unsupported_relationship_pattern",
    }


def test_negative_controls_distinguish_rejected_from_accepted(experiment):
    observations = experiment["negative"]["invocation-evidence"]
    assert {r["event_id"]: r["rejection"] for r in observations["rejected"]} == {
        "nc-missing-service": "invalid", "nc-naive-timestamp": "invalid",
        "nc-wrong-source": "invalid", "nc-wrong-type": "invalid",
        "nc-other-service": "not_relevant", "nc-unmapped-service": "not_relevant"}
    outcomes = [(o["evidence_id"].split(":")[1], o["outcome"])
                for o in observations["registration"]]
    assert outcomes[:3] == [("nc-validate", "created"), ("nc-validate", "duplicate"),
                            ("nc-validate", "conflict")]
    (validate,) = [r for r in experiment["negative"]["dependency-interpretations"]
                   ["interpretations"] if r["id"].endswith(VALIDATE)]
    assert validate["supporting_evidence_ids"] == ["synthetic-process-tracing:nc-validate"]


# --- Independence from the ground truth, evaluation, reproducibility --------

def test_detector_runs_without_evaluation_metadata(experiment):
    # The fixture ran every condition from a spec without ground_truth and
    # expected_outcomes; the evaluation then uses them on the outputs only.
    assert all("ground_truth" not in json.dumps(o["dependency-interpretations"])
               for o in experiment["conditions"].values())


def test_all_expected_outcomes_in_the_specification_are_met(experiment, spec):
    checks = evaluate_feedback(spec, experiment["conditions"], experiment["negative"])
    assert [c["check"] for c in checks if not c["passed"]] == []


@pytest.mark.parametrize("name", [
    "reference-dependency-interpretations.json",
    "experimental-dependency-interpretations.json",
    "scoping-control-dependency-interpretations.json",
    "negative-controls-dependency-interpretations.json",
    "reference-invocation-evidence.json",
])
def test_committed_outputs_are_reproducible(experiment, name):
    regenerated = json.loads((experiment["dir"] / name).read_text(encoding="utf-8"))
    committed = json.loads((COMMITTED / name).read_text(encoding="utf-8"))
    assert regenerated == committed


def test_changed_model_is_refused(spec):
    changed = {**spec, "conditions": {**spec["conditions"], "experimental": {
        **spec["conditions"]["experimental"], "model_sha256": "0" * 64}}}
    with pytest.raises(ValueError, match="was specified for"):
        check_models(changed)
