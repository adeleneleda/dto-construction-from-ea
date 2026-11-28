"""Tests for the corrective architectural feedback loop experiment (exp-04, Checkpoint 4).

The experiment is rerun into a temporary directory. Expected values are
written out here, independently of the specification and generated results.
"""

import json
from pathlib import Path

import pytest

from archimate.archi_file import load_model
from feedback.application import relationship_id_for
from fingerprint import sha256_of
from run_feedback_experiment import check_models, load_spec
from run_feedback_loop_experiment import execute

ROOT = Path(__file__).resolve().parent.parent
SPEC_FILE = ROOT / "experiments/exp-04-architectural-feedback-loop.yml"
COMMITTED = ROOT / "output/experiments/exp-04-architectural-feedback-loop"
EXP01 = ROOT / "output/experiments/exp-01-removed-serving-relationship"
EXP03 = ROOT / "output/experiments/exp-03-corrective-proposals"
ORIGINAL_SHA256 = "91b8ee8191805c986cd469fa719cfd1e16a940aff4ebab4b51f9213cc103fa5c"
EXPERIMENTAL_SHA256 = "85d6d8e8e72fe47c35852b9ae0fe6022b0887aa798e155145ab726bb8d95fbf1"

SERVICE, INVESTIGATE, VALIDATE, NOTIFY = "id-46909", "id-46627", "id-46659", "id-46643"
INVOCATIONS = ["synthetic-process-tracing:invocation-001", "synthetic-process-tracing:invocation-002"]


def absolute(spec):
    def fix(section, keys):
        return {**section, **{k: str(ROOT / section[k]) for k in keys if k in section}}
    return {
        **spec,
        "shared": fix(spec["shared"], ("traversal_rules", "purpose_profile", "binding", "events",
                                       "feedback", "invocation_binding", "invocation_events")),
        "conditions": {n: fix(c, ("model",)) for n, c in spec["conditions"].items()},
        "negative_controls": {n: fix(c, ("review_for_other_proposal", "semantic_rule",
                                         "invocation_binding", "additional_events"))
                              for n, c in spec["negative_controls"].items()},
    }


@pytest.fixture(scope="module")
def experiment(tmp_path_factory):
    spec = absolute(load_spec(SPEC_FILE))
    check_models(spec)
    out_dir = tmp_path_factory.mktemp("exp-04")
    return {"dir": out_dir, **execute(spec, out_dir)}


def load(experiment, name):
    return json.loads((experiment["dir"] / name).read_text(encoding="utf-8"))


def applied_id(experiment):
    return experiment["main"]["change"]["applied_relationship"]["relationship_id"]


# --- The feedback loop -------------------------------------------------------

def test_every_expected_outcome_in_the_specification_is_met(experiment):
    assert [c["check"] for c in experiment["checks"] if not c["passed"]] == []


def test_proposal_is_the_checkpoint_3_proposal(experiment):
    proposal = experiment["main"]["proposal"]
    committed = json.loads((EXP03 / "architectural-change-proposals.json").read_text())
    (b,) = committed["scenarios"]["B-architectural-omission"]["proposals"]
    assert proposal["proposal_id"] == b["proposal_id"]
    assert proposal["support"]["supporting_evidence_ids"] == INVOCATIONS


def test_review_is_explicit_simulated_and_exact(experiment):
    review = load(experiment, "feedback/review-decision.json")
    assert review["review_type"] == "simulated" and review["decision"] == "accepted"
    assert review["proposal_id"] == experiment["main"]["proposal"]["proposal_id"]
    assert review["supporting_validation_id"] == \
        load(experiment, "feedback/initial-validation.json")["validation_id"]


def test_timeline(experiment):
    main = experiment["main"]
    assert main["initial_validation"]["validated_as_of"] == "2026-10-30T11:01:00Z"
    assert main["review"]["reviewed_at"] == "2026-10-30T12:00:00Z"
    assert main["application_validation"]["validated_as_of"] == "2026-10-30T12:05:00Z"
    assert main["result"]["outcome"] == "applied"


@pytest.mark.parametrize("condition, elements, relationships, exposed, dependency, proposals", [
    ("reference", 8, 9, [INVESTIGATE, NOTIFY, VALIDATE], "documented_dependency", 0),
    ("experimental", 7, 7, [NOTIFY, VALIDATE], "potential_missing_relationship", 1),
    ("corrected", 8, 9, [INVESTIGATE, NOTIFY, VALIDATE], "documented_dependency", 0),
])
def test_three_conditions(experiment, condition, elements, relationships, exposed, dependency,
                          proposals):
    s = experiment["summaries"][condition]
    assert (s["selected_elements"], s["selected_relationships"]) == (elements, relationships)
    assert s["potentially_exposed"] == sorted(exposed)
    assert s["focal_dependency"] == dependency
    assert s["corrective_proposals"] == proposals
    assert s["health_state"] == "degraded"


def test_investigate_reenters_scope_through_the_applied_relationship(experiment):
    scope = load(experiment, "corrected/corrected-selected-scope.json")
    rels = {r["id"]: r for r in scope["relationships"]}
    new = rels[applied_id(experiment)]
    assert (new["type"], new["source_id"], new["target_id"]) == (
        "ServingRelationship", SERVICE, INVESTIGATE)
    assert new["selected_by"] == ["TR2"]
    assert rels["id-46626"]["selected_by"] == ["TR3"]     # Handle Claim -> Investigate
    assert new["properties"]["dto-feedback:proposal_id"] == \
        experiment["main"]["proposal"]["proposal_id"]
    assert scope["source"]["sha256"] == experiment["main"]["change"]["updated_model"]["sha256"]


def test_reconstructed_skeleton(experiment):
    skeleton = load(experiment, "corrected/corrected-dto-skeleton.json")
    served = skeleton["architectural_context"]["directly_served_processes"]
    assert [e["element_id"] for e in served] == [INVESTIGATE, NOTIFY, VALIDATE]
    assert {"element_id": INVESTIGATE, "relationship_id": applied_id(experiment)} in served
    assert skeleton["source"]["model_sha256"] == \
        experiment["main"]["change"]["updated_model"]["sha256"]
    reference = json.loads((EXP01 / "reference-dto-skeleton.json").read_text())
    for key in ("operational_requirements", "attribute_schemas", "behavior", "information_gaps",
                "purpose_profile", "anchor"):
        assert skeleton[key] == reference[key], key


def test_findings_restored_with_the_new_relationship(experiment):
    health = load(experiment, "corrected/corrected-interpretations.json")
    support = {r["target_ea_id"]: r["supporting_relationship_id"]
               for r in health["interpretations"] if r["type"] == "potentially_exposed"}
    experimental = json.loads((EXP01 / "experimental-interpretations.json").read_text())
    before = {r["target_ea_id"]: r["supporting_relationship_id"]
              for r in experimental["interpretations"]}
    assert support[INVESTIGATE] == applied_id(experiment)
    assert {t: support[t] for t in (NOTIFY, VALIDATE)} == before
    assert all(r["actual_disruption"] == "unknown" for r in health["interpretations"])


def test_dependency_documented_and_history_retained(experiment):
    corrected = load(experiment, "corrected/corrected-dependency-interpretations.json")
    record = next(r for r in corrected["interpretations"]
                  if r["architectural_subjects"]["process_ea_id"] == INVESTIGATE)
    assert record["classification"] == "documented_dependency"
    assert record["relationship_assessment"]["selected_scope_relationship_ids"] == \
        [applied_id(experiment)]
    historical = load(experiment, "experimental/experimental-dependency-interpretations.json")
    old = next(r for r in historical["interpretations"]
               if r["architectural_subjects"]["process_ea_id"] == INVESTIGATE)
    assert old["classification"] == "potential_missing_relationship"
    assert old["interpretation_id"] != record["interpretation_id"]
    assert old["subject_id"] == record["subject_id"]


def test_no_new_proposal_after_application(experiment):
    eligibility = load(experiment, "corrected/corrected-proposal-eligibility.json")["assessments"]
    assert {a["outcome"] for a in eligibility} == {"not_applicable"}
    assert load(experiment, "corrected/corrected-architectural-change-proposals.json")[
        "proposals"] == []


def test_bindings_reused_and_revalidated(experiment):
    bindings = load(experiment, "corrected/corrected-binding-validation.json")
    assert bindings["all_valid"]
    assert {b["binding_id"]: b["treatment"] for b in bindings["bindings"]} == {
        "service-monitor-v1": "reused_unchanged_revalidated",
        "process-tracing-v1": "reused_unchanged_revalidated"}
    assert bindings["construction"]["model_sha256"] != \
        bindings["predecessor_construction"]["model_sha256"]


def test_same_evidence_replayed(experiment):
    exp = experiment["conditions"]["experimental"]["outputs"]
    cor = experiment["conditions"]["corrected"]["outputs"]
    assert exp["evidence"]["evidence"] == cor["evidence"]["evidence"]
    assert exp["invocation-evidence"]["accepted"] == cor["invocation-evidence"]["accepted"]
    assert exp["interpretations"]["as_of"] == cor["interpretations"]["as_of"] == \
        "2026-10-30T11:01:00Z"


# --- Models ------------------------------------------------------------------

def test_three_model_versions(experiment):
    models = experiment["models"]["models"]
    assert models["reference"]["sha256"] == ORIGINAL_SHA256
    assert models["experimental"]["sha256"] == EXPERIMENTAL_SHA256
    assert len({m["sha256"] for m in models.values()}) == 3
    assert len({m["model_id"] for m in models.values()}) == 1
    assert sha256_of(ROOT / "ArchiSurance.archimate") == ORIGINAL_SHA256
    assert sha256_of(EXP01 / "experimental-ea-model.archimate") == EXPERIMENTAL_SHA256


def test_semantic_restoration_not_byte_restoration(experiment):
    reference_to_corrected = experiment["models"]["reference_to_corrected"]
    assert reference_to_corrected["relationship_triples_equal"]
    assert reference_to_corrected["concepts"]["only_in_first"] == ["id-46934"]
    assert reference_to_corrected["concepts"]["only_in_second"] == [applied_id(experiment)]
    # The removed diagram connection is not restored: only the model changed.
    assert reference_to_corrected["views_differing"] == ["id-37780"]
    assert experiment["models"]["experimental_to_corrected"]["views_unchanged"]
    assert experiment["models"]["experimental_to_corrected"]["text"]["lines_removed"] == 0


def test_applied_relationship_id(experiment):
    rel_id = applied_id(experiment)
    assert rel_id == relationship_id_for(experiment["main"]["proposal"])
    _, nodes, _ = load_model(experiment["main"]["corrected_model"])
    assert nodes[rel_id]["type"] == "ServingRelationship"


# --- Trace and controls ------------------------------------------------------

def test_trace_resolves_end_to_end(experiment):
    trace = load(experiment, "feedback-loop-trace.json")
    assert trace["all_resolved"]
    steps = [s["step"] for s in trace["backward_from_applied_relationship"]]
    assert steps[0] == "updated EA model" and steps[-1] == "accepted invocation observation"
    observed = [s["evidence_id"] for s in trace["backward_from_applied_relationship"]
                if s["step"] == "accepted invocation observation"]
    assert observed == INVOCATIONS
    finding = next(s for s in trace["forward_to_updated_interpretations"]
                   if s["step"] == "restored exposure finding")
    assert finding["supported_by_applied_relationship"]


def test_negative_controls_are_refused_without_side_effects(experiment):
    controls = experiment["controls"]
    assert len(controls) == 29
    assert {n for n, c in controls.items() if c["outcome"] == "applied"} == set()
    for name, c in controls.items():
        assert not c["model_published"] and c["originating_model_unchanged"], name
        assert c["application_result"]["rationale"], name


def test_late_conflict_and_revised_proposal(experiment):
    late = experiment["controls"]["late-conflict"]
    assert late["historical_validation"]["status"] == "valid_within_supported_constraints"
    assert late["outcome"] == "stale_proposal"
    revised = late["revised_proposal"]
    assert revised["proposal"]["support"]["supporting_evidence_ids"] == [INVOCATIONS[1]]
    assert revised["same_candidate_key"] and not revised["same_proposal_id"]
    assert revised["application_attempts"]["with_original_review"]["outcome"] == "review_mismatch"
    assert revised["application_attempts"]["without_review"]["outcome"] == "review_required"
    assert revised["proposal"]["review"]["status"] == "pending"


def test_mechanism_outputs_contain_no_ground_truth(experiment):
    for directory in ("feedback", "corrected"):
        for path in (experiment["dir"] / directory).glob("*.json"):
            assert "id-46934" not in path.read_text(), path.name


# --- Reproducibility and regression ------------------------------------------

def test_conditions_match_checkpoint_1(experiment):
    for condition in ("reference", "experimental"):
        for name in ("selected-scope", "dto-skeleton", "evidence", "interpretations"):
            assert (experiment["dir"] / condition / f"{condition}-{name}.json").read_bytes() == \
                (EXP01 / f"{condition}-{name}.json").read_bytes()


COMPARED = sorted(str(p.relative_to(COMMITTED)) for p in COMMITTED.rglob("*")
                  if p.is_file() and p.name not in ("experiment-manifest.json",
                                                    "corrected-archi-verification.json"))


@pytest.mark.parametrize("name", COMPARED)
def test_committed_outputs_are_reproducible(experiment, name):
    assert (experiment["dir"] / name).read_bytes() == (COMMITTED / name).read_bytes()
