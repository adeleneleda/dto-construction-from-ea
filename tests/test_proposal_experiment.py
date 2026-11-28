"""Tests for the corrective proposal experiment (exp-03, Checkpoint 3).

The experiment is rerun into a temporary directory from a specification
without ground truth or expected outcomes. Expected values are written out
here, independently of the specification and the generated results.
"""

import json
from pathlib import Path

import pytest

from experiments.proposal_conditions import evaluate_proposals
from fingerprint import sha256_of
from run_feedback_experiment import load_spec
from run_proposal_experiment import check_models, run, write_outputs

ROOT = Path(__file__).resolve().parent.parent
SPEC_FILE = ROOT / "experiments/exp-03-corrective-proposals.yml"
COMMITTED = ROOT / "output/experiments/exp-03-corrective-proposals"
EXP01 = ROOT / "output/experiments/exp-01-removed-serving-relationship"
ORIGINAL_SHA256 = "91b8ee8191805c986cd469fa719cfd1e16a940aff4ebab4b51f9213cc103fa5c"
EXPERIMENTAL_SHA256 = "85d6d8e8e72fe47c35852b9ae0fe6022b0887aa798e155145ab726bb8d95fbf1"

SERVICE, INVESTIGATE, VALIDATE, NOTIFY = "id-46909", "id-46627", "id-46659", "id-46643"
SUBJECT = f"dependency_conformance:{SERVICE}:{INVESTIGATE}"


def absolute(spec):
    def fix(section, keys):
        return {**section, **{k: str(ROOT / section[k]) for k in keys if k in section}}
    return {
        **spec,
        "shared": fix(spec["shared"], ("purpose_profile", "binding", "events", "feedback",
                                       "invocation_binding", "invocation_events")),
        "conditions": {n: fix(c, ("model", "traversal_rules"))
                       for n, c in spec["conditions"].items()},
        "scenarios": {n: fix(s, ("invocation_binding", "invocation_events"))
                      for n, s in spec["scenarios"].items()},
        "revalidation": {n: fix(r, ("semantic_rule", "invocation_binding", "additional_events"))
                         for n, r in spec["revalidation"].items()},
    }


@pytest.fixture(scope="module")
def spec():
    return absolute(load_spec(SPEC_FILE))


@pytest.fixture(scope="module")
def experiment(spec, tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("exp-03")
    check_models(spec)
    inputs_only = {k: v for k, v in spec.items() if k not in ("ground_truth", "expected_outcomes")}
    conditions, scenarios, revalidations = run(inputs_only, out_dir)
    checks = evaluate_proposals(spec, conditions, scenarios, revalidations)
    write_outputs(spec, out_dir, scenarios, revalidations, checks)
    return {"dir": out_dir, "conditions": conditions, "scenarios": scenarios,
            "revalidations": revalidations, "checks": checks}


def investigate(experiment, scenario):
    s = experiment["scenarios"][scenario]
    interpretation = next(i for i in s["interpretations"] if i["subject_id"] == SUBJECT)
    assessment = next(a for a in s["eligibility"] if a["subject_id"] == SUBJECT)
    return interpretation["classification"], assessment["outcome"], s["proposals"]


# --- The central comparison --------------------------------------------------

@pytest.mark.parametrize("scenario, classification, outcome, proposals", [
    ("A-documented-dependency", "documented_dependency", "not_applicable", 0),
    ("B-architectural-omission", "potential_missing_relationship", "eligible", 1),
    ("C-scoping-omission", "outside_selected_scope", "not_applicable", 0),
    ("D-conflict-only", "potential_missing_relationship", "insufficient_undisputed_evidence", 0),
    ("D-conflict-only-reversed", "potential_missing_relationship",
     "insufficient_undisputed_evidence", 0),
    ("E-conflict-and-undisputed", "potential_missing_relationship", "eligible", 1),
    ("E-conflict-and-insufficient", "potential_missing_relationship",
     "insufficient_undisputed_evidence", 0),
    ("F1-alternative-realizing-component", "potential_missing_relationship",
     "semantic_investigation_required", 0),
    ("F2-alternative-composite-parent", "potential_missing_relationship",
     "semantic_investigation_required", 0),
    ("G-negative-controls", "insufficient_evidence", "insufficient_undisputed_evidence", 0),
    ("H-duplicates-only", "potential_missing_relationship", "eligible", 1),
    ("H-duplicates-and-distinct", "potential_missing_relationship", "eligible", 1),
])
def test_investigate_across_scenarios(experiment, scenario, classification, outcome, proposals):
    observed = investigate(experiment, scenario)
    assert observed[:2] == (classification, outcome)
    assert len(observed[2]) == proposals


def test_architectural_omission_proposal(experiment):
    (proposal,) = experiment["scenarios"]["B-architectural-omission"]["proposals"]
    assert (proposal["relationship"]["type"], proposal["relationship"]["source_ea_id"],
            proposal["relationship"]["target_ea_id"]) == ("ServingRelationship", SERVICE,
                                                          INVESTIGATE)
    assert proposal["originating_ea_model"]["sha256"] == EXPERIMENTAL_SHA256
    assert proposal["support"]["supporting_evidence_ids"] == [
        "synthetic-process-tracing:invocation-001", "synthetic-process-tracing:invocation-002"]
    assert proposal["validation"]["status"] == "valid_within_supported_constraints"
    assert proposal["review"]["status"] == "pending"


def test_no_eligible_proposal_from_conflicts_in_either_order(experiment):
    forward = experiment["scenarios"]["D-conflict-only"]
    backward = experiment["scenarios"]["D-conflict-only-reversed"]
    assert forward["evidence-assessment"]["disputed_evidence_ids"] == [
        "synthetic-process-tracing:invocation-101"]
    for part in ("evidence-assessment", "interpretations", "eligibility", "proposals"):
        assert forward[part] == backward[part], part
    # The store kept a different first payload in each order; nothing depended on it.
    assert forward["invocation-evidence"]["accepted"] != backward["invocation-evidence"]["accepted"]


def test_mixed_evidence_uses_only_the_undisputed_observation(experiment):
    (proposal,) = experiment["scenarios"]["E-conflict-and-undisputed"]["proposals"]
    assert proposal["support"]["supporting_evidence_ids"] == [
        "synthetic-process-tracing:invocation-102"]
    assert {e["evidence_id"] for e in proposal["support"]["excluded_evidence"]} == {
        "synthetic-process-tracing:invocation-101"}


def test_duplicates_give_one_proposal(experiment):
    b = experiment["scenarios"]["B-architectural-omission"]["proposals"]
    h = experiment["scenarios"]["H-duplicates-and-distinct"]["proposals"]
    assert [p["proposal_id"] for p in b] == [p["proposal_id"] for p in h]
    for s in experiment["scenarios"].values():
        assert [o["outcome"] for o in s["repeated_generation"]] == ["duplicate"] * len(
            s["proposals"])


def test_proposals_for_the_same_modification_are_distinguishable(experiment):
    proposals = [experiment["scenarios"][n]["proposals"][0] for n in (
        "B-architectural-omission", "E-conflict-and-undisputed", "H-duplicates-only")]
    assert len({p["candidate_key"] for p in proposals}) == 1
    assert len({p["proposal_id"] for p in proposals}) == 3


def test_negative_controls_reject_and_withhold(experiment):
    g = experiment["scenarios"]["G-negative-controls"]
    assert {r["event_id"]: r["rejection"] for r in g["invocation-evidence"]["rejected"]} == {
        "nc-missing-service": "invalid", "nc-naive-timestamp": "invalid",
        "nc-wrong-source": "invalid", "nc-wrong-type": "invalid",
        "nc-other-service": "not_relevant", "nc-unmapped-service": "not_relevant"}
    assert {a["subject_id"].removeprefix(f"dependency_conformance:{SERVICE}:"): a["outcome"]
            for a in g["eligibility"]} == {
        VALIDATE: "not_applicable",
        INVESTIGATE: "insufficient_undisputed_evidence",
        "unresolved:assess-fraud-risk": "unresolved_identity",
        "unresolved:legacy-intake": "unresolved_identity",
        "ambiguous:claim-review": "unresolved_identity",
        "id-46667": "unsupported_relationship_pattern"}
    assert g["proposals"] == []


@pytest.mark.parametrize("name, status", [
    ("I0-unchanged", "valid_within_supported_constraints"),
    ("I1-different-ea-model", "stale"),
    ("I2-modified-semantic-rule", "stale"),
    ("I3-modified-observation-binding", "stale"),
    ("I4-inconsistent-interpretation-provenance", "invalid"),
    ("I5-missing-supporting-evidence", "stale"),
    ("I6-newly-disputed-evidence", "stale"),
    ("I6-newly-disputed-evidence-historical", "valid_within_supported_constraints"),
    ("I7-newly-disputed-sole-evidence", "stale"),
    ("I8-relationship-differs-from-interpretation", "invalid"),
])
def test_revalidation(experiment, name, status):
    revalidation = experiment["revalidations"][name]
    assert revalidation["result"]["status"] == status
    assert all(revalidation["integrity"].values())


# --- Checkpoints 1 and 2 are preserved ------------------------------------------

def test_models_are_unchanged(experiment):
    assert sha256_of(ROOT / "ArchiSurance.archimate") == ORIGINAL_SHA256
    assert sha256_of(EXP01 / "experimental-ea-model.archimate") == EXPERIMENTAL_SHA256


def test_nothing_is_modified_by_proposal_generation(experiment):
    for name, s in experiment["scenarios"].items():
        assert all(item["unchanged"] for item in s["integrity"].values()), name
    for name, c in experiment["conditions"].items():
        assert all(item["unchanged"] for item in c["integrity"].values()), name


def test_checkpoint_1_results_unchanged(experiment):
    def exposed(name):
        return sorted(r["target_ea_id"] for r in experiment["conditions"][name]["interpretations"]
                      ["interpretations"]
                      if r["type"] == "potentially_exposed" and r["status"] == "current")
    assert exposed("reference") == [INVESTIGATE, NOTIFY, VALIDATE]
    assert exposed("experimental") == [NOTIFY, VALIDATE]
    standard = ["missing_identity_binding", "missing_observation_source",
                "unverified_event_semantics"]
    for name in ("reference", "experimental"):
        assert [g["kind"] for g in experiment["conditions"][name]["dto-skeleton"]
                ["information_gaps"]] == standard
    assert INVESTIGATE not in {e["id"] for e in
                               experiment["conditions"]["experimental"]["selected-scope"]
                               ["elements"]}


@pytest.mark.parametrize("condition", ["reference", "experimental"])
def test_scope_and_skeleton_match_checkpoint_1(experiment, condition):
    for name in ("selected-scope", "dto-skeleton"):
        committed = json.loads((EXP01 / f"{condition}-{name}.json").read_text(encoding="utf-8"))
        ours = experiment["conditions"][condition][name]
        assert {k: v for k, v in ours.items() if k != "source"} == \
            {k: v for k, v in committed.items() if k != "source"}, name


# --- Independence, evaluation, reproducibility --------------------------------

def test_mechanism_outputs_contain_no_ground_truth(experiment):
    for s in experiment["scenarios"].values():
        text = json.dumps({k: v for k, v in s.items() if k != "_state"})
        assert "ground_truth" not in text and "removed_relationship" not in text


def test_all_expected_outcomes_in_the_specification_are_met(experiment):
    assert [c["check"] for c in experiment["checks"] if not c["passed"]] == []


@pytest.mark.parametrize("name", [
    "dependency-interpretations.json",
    "interpretation-provenance.json",
    "alternative-pattern-assessments.json",
    "proposal-eligibility.json",
    "architectural-change-proposals.json",
    "negative-control-results.json",
])
def test_committed_outputs_are_reproducible(experiment, name):
    regenerated = json.loads((experiment["dir"] / name).read_text(encoding="utf-8"))
    committed = json.loads((COMMITTED / name).read_text(encoding="utf-8"))
    assert regenerated == committed


def test_committed_validation_results_are_reproducible(experiment):
    name = "proposal-validation-results.json"
    regenerated = json.loads((experiment["dir"] / name).read_text(encoding="utf-8"))
    committed = json.loads((COMMITTED / name).read_text(encoding="utf-8"))
    assert regenerated["at_generation"] == committed["at_generation"]
    assert {n: r["result"] for n, r in regenerated["revalidation"].items()} == \
        {n: r["result"] for n, r in committed["revalidation"].items()}
