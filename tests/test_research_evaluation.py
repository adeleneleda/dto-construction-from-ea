"""Tests for the Checkpoint 5 research evaluation: semantic traceability, the
additional-anchor demonstration, assessment logic and the committed outputs."""

import json
from pathlib import Path

import pytest
import yaml

from evaluation.anchor_reuse import run_additional_anchor
from evaluation.assessment import (
    assess_requirements, claims_matrix, controlled_comparison, evaluate_scenarios,
)
from evaluation.report import LABEL
from evaluation.traceability import (
    NEGATIVE_CONTROLS, check_chain, check_reconstructability, load_artefacts,
    run_negative_controls,
)

ROOT = Path(__file__).resolve().parent.parent
EXP04 = ROOT / "output/experiments/exp-04-architectural-feedback-loop"
SPEC04 = ROOT / "experiments/exp-04-architectural-feedback-loop.yml"
EVALUATION = ROOT / "output/evaluation"
REFERENCE_SHA256 = "91b8ee8191805c986cd469fa719cfd1e16a940aff4ebab4b51f9213cc103fa5c"


@pytest.fixture(scope="module")
def artefacts(monkeypatch_module):
    return load_artefacts(EXP04, SPEC04)


@pytest.fixture(scope="module")
def monkeypatch_module():
    # The artefacts name repository-relative paths.
    mp = pytest.MonkeyPatch()
    mp.chdir(ROOT)
    yield mp
    mp.undo()


# --- Traceability ---------------------------------------------------------------

def test_every_chain_check_passes(artefacts):
    checks = check_chain(artefacts, "id-46934")
    assert [c["id"] for c in checks if not c["passed"]] == []
    assert {c["level"] for c in checks} == {"presence", "resolution", "consistency"}
    assert {c["direction"] for c in checks} == {"backward", "forward"}


def test_decisions_are_reconstructed_from_their_inputs(artefacts):
    checks = check_reconstructability(artefacts)
    assert [c["id"] for c in checks if not c["passed"]] == []
    assert len(checks) == 10


@pytest.fixture(scope="module")
def controls(artefacts):
    return run_negative_controls(artefacts, REFERENCE_SHA256, "id-46934")


@pytest.mark.parametrize("name", sorted(NEGATIVE_CONTROLS))
def test_negative_control_is_detected_at_its_level(controls, name):
    assert controls[name]["detected"], controls[name]


@pytest.mark.parametrize("name", ["wrong-interpretation", "evidence-of-another-subject",
                                  "mismatched-model-fingerprint",
                                  "review-of-other-proposal-version"])
def test_forged_references_pass_identifier_checks_and_fail_semantic_ones(controls, name):
    c = controls[name]
    assert c["identifier_checks_all_pass"] and c["resolution_checks_all_pass"]
    assert c["fingerprint_checks_all_pass"]
    assert c["detected_by"] == ["consistency/semantic"]


def test_evidence_about_another_subject_is_detected_by_identity_resolution(controls):
    assert any(".subjects" in check for check in
               controls["evidence-of-another-subject"]["failed_checks"])


def test_artefacts_are_not_modified_by_negative_controls(artefacts, controls):
    assert check_chain(artefacts, "id-46934") == check_chain(load_artefacts(EXP04, SPEC04),
                                                             "id-46934")


# --- Additional anchor ------------------------------------------------------------

def test_additional_anchor_reuses_mechanisms_unchanged(tmp_path, monkeypatch_module):
    result = run_additional_anchor(
        ROOT / "evaluation/additional-anchor.yml", tmp_path,
        ROOT / "output/experiments/exp-01-removed-serving-relationship/reference-selected-scope.json")
    assert [c["check"] for c in result["checks"] if not c["passed"]] == []
    assert result["observed"]["potentially_exposed_at_as_of"] == {
        "id-46635": "id-46971", "id-46641": "id-47009"}
    committed = json.loads((EVALUATION / "additional-anchor/additional-anchor-result.json")
                           .read_text())
    # The committed result is the Checkpoint 5 record. Its source-file fingerprints
    # describe the implementation evaluated then, and legitimately change when
    # those files change (e.g. the Checkpoint 6A construction extension); every
    # observed outcome must still be identical.
    def outcomes(r):
        return {**r, "reused_unchanged": {**r["reused_unchanged"], "mechanisms": None}}
    assert outcomes(result) == outcomes(committed)
    assert set(result["reused_unchanged"]["mechanisms"]) == \
        set(committed["reused_unchanged"]["mechanisms"])


# --- Assessment logic -------------------------------------------------------------

SPEC = {
    "scenarios": [{"id": "S1", "group": "G", "title": "t", "expected": "e",
                   "evidence": [{"supplementary": "x"}]}],
    "requirements": {"R": {"title": "R", "assessment": "demonstrated_within_evaluated_scope",
                           "rationale": "r", "criteria": [
                               {"id": "R.1", "question": "q", "criterion": "c",
                                "scenarios": ["S1"],
                                "assessment": "demonstrated_within_evaluated_scope",
                                "limitations": "l"},
                               {"id": "R.2", "question": "q", "criterion": "c", "scenarios": [],
                                "assessment": "not_evaluated", "limitations": "l"}]}},
    "claims": [{"claim": "a", "criteria": ["R.1"], "qualification": "q"},
               {"claim": "b", "criteria": ["R.1", "R.2"], "qualification": "q"}],
}


@pytest.mark.parametrize("supplementary, scenario, requirement", [
    ({"x": "passed"}, "passed", "demonstrated_within_evaluated_scope"),
    ({"x": "failed"}, "failed", "failed"),
    ({}, "failed", "failed"),                       # evidence that cannot be found fails
])
def test_failed_or_missing_evidence_downgrades_but_never_upgrades(supplementary, scenario,
                                                                  requirement):
    scenarios = evaluate_scenarios(SPEC, {}, {}, {}, supplementary)
    assert scenarios[0]["status"] == scenario
    requirements = assess_requirements(SPEC, scenarios)
    assert requirements["R"]["assessment"] == requirement
    assert requirements["R"]["criteria"][1]["assessment"] == "not_evaluated"


def test_claim_status_is_the_weakest_criterion():
    requirements = assess_requirements(SPEC, evaluate_scenarios(SPEC, {}, {}, {}, {"x": "passed"}))
    a, b = claims_matrix(SPEC, requirements)
    assert (a["status"], a["supported"]) == ("demonstrated_within_evaluated_scope", True)
    assert (b["status"], b["supported"]) == ("not_evaluated", False)


def test_missing_test_reference_fails_the_scenario():
    spec = {**SPEC, "scenarios": [{**SPEC["scenarios"][0],
                                   "evidence": [{"test": "tests/test_nothing.py::test_x"}]}]}
    (scenario,) = evaluate_scenarios(spec, {}, {"tests/test_other.py::test_y": "passed"}, {}, {})
    assert scenario["status"] == "failed"


# --- Controlled comparison ----------------------------------------------------------

def test_controlled_comparison(monkeypatch_module):
    spec04 = yaml.safe_load(SPEC04.read_text())
    comparison = controlled_comparison(EXP04, spec04)
    f = comparison["findings"]
    assert f["lost_without_correction"] == f["restored_by_correction"] == ["id-46627"]
    assert f["preserved"] == ["id-46643", "id-46659"]
    assert f["restored_finding_cites_applied_relationship"]
    assert f["restored_finding_does_not_cite_removed_relationship"]
    assert all(comparison["isolation"]["held_constant"].values())
    assert all(comparison["isolation"]["necessarily_changing"].values())


# --- Committed evaluation outputs ------------------------------------------------------

def test_machine_and_human_readable_assessments_agree():
    requirements = json.loads((EVALUATION / "requirements-assessment.json").read_text())
    markdown = (EVALUATION / "requirements-assessment.md").read_text()
    for rid, r in requirements.items():
        assert f"## {rid} — {r['title']}: {LABEL[r['assessment']]}" in markdown
        for c in r["criteria"]:
            assert f"| {c['id']} |" in markdown and LABEL[c["assessment"]] in markdown
    claims = json.loads((EVALUATION / "claims-evidence-matrix.json").read_text())
    matrix = (EVALUATION / "claims-evidence-matrix.md").read_text()
    for claim in claims:
        assert claim["claim"] in matrix


def test_committed_evaluation_has_no_failed_scenario():
    results = json.loads((EVALUATION / "scenario-results.json").read_text())
    assert [s["id"] for s in results["scenarios"] if s["status"] == "failed"] == []
    assessments = {rid: r["assessment"] for rid, r in json.loads(
        (EVALUATION / "requirements-assessment.json").read_text()).items()}
    assert assessments["REQ5"] == "partially_demonstrated"


def test_every_scenario_evidence_reference_was_found():
    results = json.loads((EVALUATION / "scenario-results.json").read_text())
    missing = [(s["id"], e["reference"]) for s in results["scenarios"] for e in s["evidence"]
               if e["status"] == "missing"]
    assert missing == []
