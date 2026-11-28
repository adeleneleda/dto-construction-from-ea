"""Run the cross-purpose research evaluation (WP2, Checkpoint 6C) of the EA-to-DTO construction and operationalisation method.

1. Records the evaluated implementation and the environment.
2. Reruns all six experiments twice into scratch directories and compares the
   runs with each other and with the committed (historical) outputs, with
   version-aware expectations for exp-05 and exp-06.
3. Runs the automated test suite.
4. Re-evaluates the 59 Checkpoint 5 scenarios against the current version.
5. Compares the two constructed purposes and their operationalisation paths.
6. Verifies process performance results independently from the raw fixture.
7. Runs the controlled performance policy variation.
8. Evaluates the operationalisation assessment in nine scenarios.
9. Evaluates semantic traceability of both chains, with negative controls.
10. Evaluates historical replay, the 6C safeguards and repeatability.
11. Assesses reuse and extensibility against Checkpoint 5.
12. Reassesses REQ1-REQ5 and writes output/evaluation-cross-purpose/.

Historical outputs (output/evaluation/, output/experiments/) are not modified.

Usage:
    python run_cross_purpose_evaluation.py
    python run_cross_purpose_evaluation.py --output-dir output/evaluation-cross-purpose
"""

import argparse
import json
import os
from pathlib import Path

import yaml

from evaluation import cross_purpose as cp
from evaluation.anchor_reuse import run_additional_anchor
from evaluation.assessment import FAILED, PASSED, SKIPPED, controlled_comparison, \
    evaluate_scenarios, experiment_checks
from evaluation.cross_purpose_report import (
    claims_md, comparison_md, requirements_md, reuse_md, summary_md,
)
from evaluation.baselines import MODES, SOURCE_ENV, default_store
from evaluation.reproducibility import describe_implementation, record_environment, \
    run_test_suite, scratch_directory, verify_with_archi
from experiments.conditions import write_json
from fingerprint import sha256_of

OUT = "output/evaluation-cross-purpose"
HAND_WRITTEN = ("threats-to-validity.md",)
INPUTS = {
    "evaluation_specification": cp.SPEC,
    "checkpoint_5_specification": cp.CP5_SPEC,
    "additional_anchor_specification": "evaluation/additional-anchor.yml",
    "model": "ArchiSurance.archimate",
    "purpose_profile_service_exposure": "purpose_profiles/service_exposure.yml",
    "purpose_profile_process_performance": "purpose_profiles/process_performance.yml",
    "feedback_configuration": "purpose_profiles/service_exposure.feedback.yml",
    "traversal_rules_service_exposure": "traversal-rules.yml",
    "traversal_rules_process_performance": "traversal-rules-process-performance.yml",
    "traversal_rules_scoping_control": "experiments/traversal-rules-scoping-control.yml",
    "binding_health": "bindings/service-monitor.yml",
    "binding_health_customer_administration": "bindings/service-monitor-customer-administration.yml",
    "binding_invocation": "bindings/process-tracing.yml",
    "binding_invocation_negative_controls": "bindings/process-tracing-negative-controls.yml",
    "binding_lifecycle": "bindings/process-lifecycle.yml",
    "binding_lifecycle_negative_controls": "bindings/process-lifecycle-negative-controls.yml",
    "binding_lifecycle_invalid_control": cp.INVALID_BINDING,
    "semantic_rule": "semantic_rules/service-invocation-to-serving.yml",
    "proposal_policy": "proposal_policies/corrective-relationship-addition.yml",
    "performance_policy": cp.POLICY,
    **{f"spec_{n}": e["spec"] for n, e in cp.EXPERIMENTS.items()},
    **{f"evidence_{p.stem}": str(p) for p in sorted(Path("synthetic-logs").glob("*.jsonl"))},
}
CP5_SUPPLEMENTARY_NOTE = ("Checkpoint 5 supplementary checks recomputed on the current version: "
                          "feedback traceability, additional anchor, reproducibility of exp-01 to "
                          "exp-04 and, if available, Archi command-line verification.")


def write_text(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")


def sections(spec, built, run_dirs, invocations):
    exp05, exp01 = run_dirs["exp-05"][0], run_dirs["exp-01"][0]
    return {
        "construction": cp.construction(spec, exp05, exp01),
        "operationalisation_paths": cp.operationalisation_paths(spec, built, exp01, invocations),
        "process_performance": cp.process_performance(spec, built),
        "policy_variation": cp.policy_variation(spec, built),
        "operationalisation_assessment": cp.operationalisation_assessment(spec, built),
        "process_performance_traceability": cp.pp_traceability(spec, built),
        "replay": cp.replay(spec, built),
        "safeguards": cp.safeguards(spec, built),
        "reuse": cp.reuse(spec, invocations),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output-dir", default=OUT, help=f"where to write (default: {OUT})")
    parser.add_argument("--baseline-source", choices=MODES, default=None,
                        help="where historical baselines come from: auto (git if the commits are "
                             "available, else research-baselines/), git or snapshot "
                             f"(default: {SOURCE_ENV} or auto). Passed on to the experiment "
                             "runners and the test suite.")
    args = parser.parse_args()
    if args.baseline_source:
        os.environ[SOURCE_ENV] = args.baseline_source
    out = Path(args.output_dir)
    spec = cp.load_yaml(cp.SPEC)
    spec5 = cp.load_yaml(cp.CP5_SPEC)
    spec04 = cp.load_yaml(cp.EXPERIMENTS["exp-04"]["spec"])

    environment = record_environment(INPUTS)
    # Select and verify every historical baseline before anything is executed: an
    # unavailable or inconsistent baseline stops the evaluation here.
    store = default_store()
    environment["historical_baselines"] = store.provenance(resolve_all=True)
    impl = environment["evaluated_implementation"]
    print(f"evaluating {describe_implementation(impl)}, Python {environment['python']['version']}; "
          "historical baselines: " + ", ".join(
              f"{n} {b['source']}" for n, b in environment["historical_baselines"]["baselines"].items()))

    with scratch_directory() as scratch:
        reproduction, run_dirs = cp.reproduce(scratch)
        for name, r in reproduction.items():
            e = r["executions"][0]
            print(f"{name}: {e['checks_met']}/{e['checks_total']} checks, exit {e['exit_code']}, "
                  f"runs identical {r['runs_identical']}")
        tests = run_test_suite(scratch)
        print(f"tests: {tests['summary']}")

        regression = cp.regression(spec, reproduction, run_dirs)
        built = cp.constructions(run_dirs["exp-05"][0])
        invocations = cp.probe_invocations()
        first = sections(spec, built, run_dirs, invocations)
        second = sections(spec, built, run_dirs, invocations)
        repeat_checks = cp.evaluation_repeatability(first, second)
        se_trace = cp.se_traceability(spec, run_dirs["exp-04"][0])
        reproducibility = cp.reproducibility(reproduction)

        exp04 = run_dirs["exp-04"][0]
        comparison = controlled_comparison(exp04, spec04)
        change = json.loads((exp04 / "feedback/architectural-change-record.json").read_text())
        archi = verify_with_archi(exp04 / "corrected" / spec04["feedback"]["corrected_model"], change)
        anchor = run_additional_anchor(
            "evaluation/additional-anchor.yml", Path(scratch) / "additional-anchor",
            "output/experiments/exp-01-removed-serving-relationship/reference-selected-scope.json")
        anchor_checks = cp.additional_anchor_regression(
            spec, Path(scratch) / "additional-anchor/additional-anchor-result.json")

        # Checkpoint 5 scenarios re-evaluated against the current version.
        cp5_runs = {n: run_dirs[n][0] for n in ("exp-01", "exp-02", "exp-03", "exp-04")}
        cp5_checks = experiment_checks(cp5_runs, {n: cp.EXPERIMENTS[n]["evaluation"]
                                                  for n in cp5_runs})
        controls = json.loads((exp04 / "negative-control-results.json").read_text())["controls"]
        ok = {c["id"]: c["passed"] for c in regression["checks"]}
        t = se_trace["evaluation"]

        def status(v):
            return PASSED if v else FAILED
        supplementary = {
            "traceability.chain": status(all(k["passed"] for k in t["checks"]
                                             if k["level"] != "reconstructability")),
            "traceability.reconstructability": status(all(k["passed"] for k in t["checks"]
                                                          if k["level"] == "reconstructability")),
            "traceability.negative_controls": status(t["negative_controls_all_detected"]),
            "additional_anchor": status(anchor["passed"]),
            "reproducibility.experiments": status(all(
                ok[f"regression.{n}.{k}"] for n in cp5_runs
                for k in ("exit_code", "matches_committed", "runs_identical"))),
            "archi_cli": (SKIPPED if not archi.get("performed")
                          else status(archi.get("loaded") and archi.get("applied_relationship_matches"))),
        }
        cp5_scenarios = evaluate_scenarios(spec5, cp5_checks, tests["results"], controls,
                                           supplementary)

    archi_check = {"id": "environment.archi_cli_verification",
                   "expected": "loaded, applied relationship present",
                   "observed": ("skipped: " + archi.get("reason", "")) if not archi.get("performed")
                   else {"loaded": archi.get("loaded"),
                         "applied_relationship_matches": archi.get("applied_relationship_matches")},
                   "passed": bool(archi.get("performed") and archi.get("loaded")
                                  and archi.get("applied_relationship_matches")),
                   "environment_dependent": True}
    all_checks = (regression["checks"] + se_trace["checks"] + repeat_checks
                  + reproducibility["checks"]
                  + [k for s in first.values() for k in s["checks"]]
                  + anchor_checks)
    checks = {k["id"]: k for k in all_checks}
    if len(checks) != len(all_checks):
        raise SystemExit("duplicate check ids")
    requirements = cp.assess_requirements(spec, checks, {s["id"]: s for s in cp5_scenarios},
                                          tests["results"])
    claims = cp.claims_matrix(spec, requirements)

    s = dict(first, _controlled_comparison=comparison)
    traceability = {"service_exposure_feedback": se_trace["evaluation"],
                    "process_performance": s["process_performance_traceability"],
                    "checks": se_trace["checks"] + s["process_performance_traceability"]["checks"],
                    "levels_distinguished": ["reference presence", "reference resolution",
                                             "semantic consistency", "reconstructability"]}
    environment["historical_baselines"] = store.provenance()   # now incl. diff and history
    write_json(out / "evaluation-environment.json", environment)
    write_json(out / "regression-results.json", regression | {
        "experiments": {n: {"executions": r["executions"], "runs_identical": r["runs_identical"],
                            "differences_from_committed_record": {
                                k: r["against_committed"][k] for k in
                                ("byte_differences", "semantic_differences", "only_in_first",
                                 "only_in_second")}}
                        for n, r in reproduction.items()},
        "exp05_note": "The committed exp-05 outputs are the Checkpoint 6A record (28/28, "
                      "process_performance not_implemented). Rerun now, 27/28 of those historical "
                      "checks pass; the one difference is the intentional dispatch change, "
                      "evaluated by the version-aware regression checks above. It is not an "
                      "unexplained regression and the historical record is not overwritten."})
    write_json(out / "scenario-catalogue.json", {
        "checkpoint_5_scenarios": [{"id": x["id"], "group": x["group"], "title": x["title"],
                                    "expected": x["expected"]} for x in spec5["scenarios"]],
        "cross_purpose_checks": [{"id": k["id"], "expected": k["expected"]} for k in all_checks],
        "note": "The Checkpoint 5 scenarios are reused unchanged and re-evaluated from fresh "
                "executions. Cross-purpose checks state their expected values from "
                "evaluation/cross-purpose-evaluation.yml. Many checks share synthetic inputs; "
                "they are not independent empirical observations."})
    write_json(out / "scenario-results.json", {
        "checkpoint_5_scenarios_current_version": cp5_scenarios,
        "checkpoint_5_supplementary_checks": supplementary,
        "checkpoint_5_supplementary_note": CP5_SUPPLEMENTARY_NOTE,
        "cross_purpose_checks": all_checks,
        "environment_dependent_checks": [archi_check],
        "summary": {"cp5_scenarios": len(cp5_scenarios),
                    "cp5_scenarios_passed": sum(x["status"] == PASSED for x in cp5_scenarios),
                    "cp5_scenarios_with_skipped_evidence": [
                        x["id"] for x in cp5_scenarios if x["status"] == "passed_with_skipped_evidence"],
                    "cp5_scenarios_failed": [x["id"] for x in cp5_scenarios if x["status"] == FAILED],
                    "cross_purpose_checks": len(all_checks),
                    "cross_purpose_checks_failed": [k["id"] for k in all_checks if not k["passed"]]}})
    write_json(out / "cross-purpose-comparison.json", {
        "construction": s["construction"], "operationalisation_paths": s["operationalisation_paths"]})
    write_json(out / "controlled-comparison.json", comparison)
    write_json(out / "process-performance-results.json", s["process_performance"])
    write_json(out / "policy-variation-results.json", s["policy_variation"])
    write_json(out / "operationalisation-assessment-results.json", s["operationalisation_assessment"])
    write_json(out / "semantic-traceability-evaluation.json", traceability)
    write_json(out / "safeguard-results.json", {"safeguards": s["safeguards"], "replay": s["replay"]})
    write_json(out / "reproducibility-evaluation.json", reproducibility | {
        "evaluation_sections_repeated": repeat_checks,
        "test_suite": {k: v for k, v in tests.items() if k != "results"},
        "test_results": tests["results"],
        "archi_verification": archi | {"environment_dependent": True,
                                       "note": "Distinct from the deterministic core outputs."},
        "additional_anchor": {"passed": anchor["passed"], "checks": anchor["checks"],
                              "comparison_with_checkpoint_5_record": anchor_checks},
        "not_evaluated": ["Reproduction on another operating system, Python version or machine.",
                          "Interactive verification in the Archi user interface."]})
    write_json(out / "reuse-assessment.json", s["reuse"])
    write_json(out / "requirements-assessment.json", requirements)
    write_json(out / "claims-evidence-matrix.json", claims)
    write_text(out / "cross-purpose-comparison.md", comparison_md(s))
    write_text(out / "reuse-assessment.md", reuse_md(s["reuse"], s["operationalisation_paths"]))
    write_text(out / "requirements-assessment.md", requirements_md(requirements))
    write_text(out / "claims-evidence-matrix.md", claims_md(claims))
    write_text(out / "research-evaluation-summary.md", summary_md(
        environment, regression, reproduction, tests, cp5_scenarios, s, se_trace, requirements,
        claims, archi, reproducibility))

    missing = [d for d in HAND_WRITTEN if not (out / d).exists()]
    write_json(out / "evaluation-manifest.json", {
        "evaluation": spec["id"], "version": spec["version"],
        "specification": {"file": cp.SPEC, "sha256": sha256_of(cp.SPEC)},
        "evaluated_implementation": impl,
        "command": "uv run python run_cross_purpose_evaluation.py",
        "generated": sorted(str(p.relative_to(out)) for p in out.rglob("*")
                            if p.is_file() and p.name not in HAND_WRITTEN),
        "hand_written": {d: sha256_of(out / d) if d not in missing else None for d in HAND_WRITTEN},
        "historical_records_referenced": {
            "checkpoint_5_evaluation": "output/evaluation",
            **{n: e["committed"] for n, e in cp.EXPERIMENTS.items()}},
        "note": "Historical records are referenced, not copied or modified: experiments are rerun "
                "into scratch directories and compared with them."})

    failed = [k["id"] for k in all_checks if not k["passed"]]
    for rid, r in requirements.items():
        print(f"{rid} {r['title']}: {r['assessment']} (Checkpoint 5: {r['cp5_assessment']})")
    print(f"{len(all_checks) - len(failed)}/{len(all_checks)} cross-purpose checks passed; "
          f"{sum(x['status'] == PASSED for x in cp5_scenarios)}/{len(cp5_scenarios)} Checkpoint 5 "
          f"scenarios passed; Archi: {archi_check['observed']}; wrote {out}")
    if missing:
        print(f"warning: hand-written documents missing: {missing}")
    if failed:
        parser.exit(1, f"error: checks failed: {failed}\n")


if __name__ == "__main__":
    main()
