"""Tests for the Checkpoint 6C cross-purpose evaluation: the requirement assessment rule
(fresh, historical, skipped and failed evidence), the independent recomputation of
process performance from the raw fixture, and agreement between the committed JSON and
Markdown outputs. The full evaluation is run by run_cross_purpose_evaluation.py, not here.
"""

import json
from pathlib import Path

import pytest
import yaml

from evaluation.cross_purpose import SPEC, assess_requirements, claims_matrix, \
    independent_performance

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output/evaluation-cross-purpose"


def _spec(criteria):
    return {"requirements": {"REQX": {"title": "t", "cp5_assessment": "partially_demonstrated",
                                      "assessment": "demonstrated_within_evaluated_scope",
                                      "rationale": "r", "criteria": criteria}}}


def _criterion(evidence, assessment="demonstrated_within_evaluated_scope"):
    return {"id": "C", "question": "q", "criterion": "c", "assessment": assessment,
            "evidence": evidence, "limitations": "l"}


CHECKS = {"a.ok": {"passed": True}, "a.bad": {"passed": False}}
SCENARIOS = {"S1": {"status": "passed"}, "S2": {"status": "passed_with_skipped_evidence"},
             "S3": {"status": "failed"}}


@pytest.mark.parametrize("evidence, declared, expected", [
    ([{"check": "a.ok"}, {"cp5_scenario": "S1"}], "demonstrated_within_evaluated_scope",
     "demonstrated_within_evaluated_scope"),
    # Skipped evidence no longer keeps a declared passing assessment (Checkpoint 5 limitation).
    ([{"check": "a.ok"}, {"cp5_scenario": "S2"}], "demonstrated_within_evaluated_scope",
     "partially_demonstrated"),
    ([{"cp5_scenario": "S3"}], "demonstrated_within_evaluated_scope", "failed"),
    ([{"check": "a.bad"}], "partially_demonstrated", "failed"),
    ([{"check": "missing"}], "demonstrated_within_evaluated_scope", "failed"),
    ([{"checks_prefix": "nothing."}], "demonstrated_within_evaluated_scope", "failed"),
    # Historical evidence alone never demonstrates a criterion.
    ([{"historical": "README.md"}], "demonstrated_within_evaluated_scope", "failed"),
    ([{"historical": "README.md"}], "not_demonstrated", "not_demonstrated"),
    ([], "not_evaluated", "not_evaluated"),
])
def test_assessment_rule(evidence, declared, expected):
    result = assess_requirements(_spec([_criterion(evidence, declared)]), CHECKS, SCENARIOS, {})
    assert result["REQX"]["criteria"][0]["assessment"] == expected
    assert (result["REQX"]["assessment"] == "failed") == (expected == "failed")


def test_unsupported_claims_are_never_supported():
    spec = _spec([_criterion([{"check": "a.ok"}])])
    spec["claims"] = [{"claim": "x", "criteria": ["C"], "unsupported": "why"},
                      {"claim": "y", "criteria": ["C"], "qualification": "q"}]
    rows = claims_matrix(spec, assess_requirements(spec, CHECKS, SCENARIOS, {}))
    assert [(r["claim"], r["supported"]) for r in rows] == [("x", False), ("y", True)]


def test_independent_recomputation_from_raw_fixture():
    """Hand-checked: Investigate 2700, 3600, 5400 s and one start only; Validate 1200 and
    2400 s against its 1800 s threshold; Notify unobserved."""
    executions, summaries = independent_performance(
        "synthetic-logs/process-lifecycle-main.jsonl", "bindings/process-lifecycle.yml",
        "performance_policies/process-performance-thresholds.yml", "2026-10-30T18:00:00Z")
    assert len(executions) == 8
    assert summaries["id-46627"] == [3, 1, 3900.0, 3600, "default", 1, 3]
    assert summaries["id-46659"] == [2, 0, 1800.0, 1800, "process_specific", 1, 2]
    assert summaries["id-46643"] == [0, 0, None, 3600, "default", None, 0]


# --- Committed outputs ------------------------------------------------------------------

def _json(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def test_committed_evaluation_passed():
    summary = _json("scenario-results.json")["summary"]
    assert summary["cross_purpose_checks_failed"] == []
    assert summary["cp5_scenarios_failed"] == []
    assert summary["cp5_scenarios"] == 59


def test_requirement_markdown_agrees_with_json():
    requirements = _json("requirements-assessment.json")
    text = (OUT / "requirements-assessment.md").read_text()
    for rid, r in requirements.items():
        label = r["assessment"].replace("_", " ")
        assert f"## {rid} {r['title']}: {label}" in text
        for c in r["criteria"]:
            assert f"| {c['id']} |" in text


def test_claims_markdown_agrees_with_json():
    text = (OUT / "claims-evidence-matrix.md").read_text()
    for row in _json("claims-evidence-matrix.json"):
        assert row["claim"] in text


def test_every_criterion_reference_resolves():
    spec = yaml.safe_load((ROOT / SPEC).read_text())
    checks = {c["id"] for c in _json("scenario-results.json")["cross_purpose_checks"]}
    scenarios = {s["id"] for s in _json("scenario-results.json")
                 ["checkpoint_5_scenarios_current_version"]}
    for req in spec["requirements"].values():
        for c in req["criteria"]:
            for ref in c["evidence"]:
                if "check" in ref:
                    assert ref["check"] in checks, ref
                elif "checks_prefix" in ref:
                    assert any(i.startswith(ref["checks_prefix"]) for i in checks), ref
                elif "cp5_scenario" in ref:
                    assert ref["cp5_scenario"] in scenarios, ref
                elif "historical" in ref:
                    assert (ROOT / ref["historical"]).exists(), ref


def test_manifest_lists_existing_files_and_historical_records():
    manifest = _json("evaluation-manifest.json")
    for name in manifest["generated"]:
        assert (OUT / name).is_file(), name
    for path in manifest["historical_records_referenced"].values():
        assert (ROOT / path).is_dir(), path
