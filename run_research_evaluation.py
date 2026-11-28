"""Run the consolidated research evaluation (Checkpoint 5) of the EA-to-DTO construction and corrective feedback method.

1. Records the evaluation environment.
2. Reruns all four experiments twice into scratch directories and compares
   the runs with each other and with the committed outputs.
3. Runs the automated test suite and collects per-test results.
4. Runs the supplementary checks: semantic traceability (with negative
   controls), the additional-anchor reuse demonstration and, if Archi is
   installed, Archi command-line verification of the corrected model.
5. Evaluates the scenario catalogue and the requirement criteria in
   evaluation/research-evaluation.yml against those actual results.
6. Writes machine-readable results and generated Markdown summaries to
   output/evaluation/.

Usage:
    python run_research_evaluation.py
    python run_research_evaluation.py --output-dir output/evaluation
"""

import argparse
import json
from pathlib import Path

import yaml

from evaluation.anchor_reuse import run_additional_anchor
from evaluation.assessment import (
    PASSED,
    FAILED,
    SKIPPED,
    assess_requirements,
    catalogue,
    claims_matrix,
    controlled_comparison,
    evaluate_scenarios,
    experiment_checks,
)
from evaluation.report import claims_md, comparison_md, requirements_md, summary_md
from evaluation.reproducibility import (
    EXPERIMENTS,
    record_environment,
    repeatability_by_artefact,
    reproduce_experiments,
    run_test_suite,
    scratch_directory,
    verify_with_archi,
)
from evaluation.traceability import evaluate_traceability
from experiments.conditions import write_json
from fingerprint import sha256_of

SPEC = "evaluation/research-evaluation.yml"
ANCHOR_SPEC = "evaluation/additional-anchor.yml"
STATIC_DOCUMENTS = ("configurability-and-reuse.md", "threats-to-validity.md")
INPUTS = {
    "evaluation_specification": SPEC, "additional_anchor_specification": ANCHOR_SPEC,
    "reference_model": "ArchiSurance.archimate",
    "experimental_model": "output/experiments/exp-01-removed-serving-relationship/"
                          "experimental-ea-model.archimate",
    "corrected_model": "output/experiments/exp-04-architectural-feedback-loop/corrected/"
                       "corrected-ea-model.archimate",
    "purpose_profile": "purpose_profiles/service_exposure.yml",
    "feedback_configuration": "purpose_profiles/service_exposure.feedback.yml",
    "semantic_rule": "semantic_rules/service-invocation-to-serving.yml",
    "proposal_policy": "proposal_policies/corrective-relationship-addition.yml",
    "traversal_rules": "traversal-rules.yml",
    "traversal_rules_scoping_control": "experiments/traversal-rules-scoping-control.yml",
    "binding_health": "bindings/service-monitor.yml",
    "binding_health_customer_administration": "bindings/service-monitor-customer-administration.yml",
    "binding_invocation": "bindings/process-tracing.yml",
    "binding_invocation_negative_controls": "bindings/process-tracing-negative-controls.yml",
    **{f"spec_{n}": e["spec"] for n, e in EXPERIMENTS.items()},
    **{f"evidence_{p.stem}": str(p) for p in sorted(Path("synthetic-logs").glob("*.jsonl"))},
}


def write_text(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output-dir", default="output/evaluation",
                        help="where to write the results (default: output/evaluation)")
    args = parser.parse_args()
    out = Path(args.output_dir)
    spec = yaml.safe_load(Path(SPEC).read_text(encoding="utf-8"))
    spec04 = yaml.safe_load(Path(EXPERIMENTS["exp-04"]["spec"]).read_text(encoding="utf-8"))

    environment = record_environment(INPUTS)
    write_json(out / "evaluation-environment.json", environment)
    print(f"evaluating {environment['evaluated_implementation']['base_commit'][:12]} "
          f"(+{len(environment['evaluated_implementation']['working_tree_changes'])} working-tree "
          f"change(s)), Python {environment['python']['version']}")

    with scratch_directory() as scratch:
        reproduction, run_dirs = reproduce_experiments(scratch)
        for name, r in reproduction.items():
            e = r["executions"][0]
            print(f"{name}: {e['checks_met']}/{e['checks_total']} checks, runs identical "
                  f"{r['runs_identical']}, matches committed {r['matches_committed']}")
        tests = run_test_suite(scratch)
        print(f"tests: {tests['summary']}")

        checks = experiment_checks(run_dirs, {n: e["evaluation"] for n, e in EXPERIMENTS.items()})
        exp04_run = run_dirs["exp-04"]
        controls = json.loads((exp04_run / "negative-control-results.json").read_text())[
            "controls"]
        traceability = evaluate_traceability(exp04_run, EXPERIMENTS["exp-04"]["spec"])
        comparison = controlled_comparison(exp04_run, spec04)
        exp03_summary = json.loads((run_dirs["exp-03"] / "proposal-evaluation.json")
                                   .read_text())["summary"]
        change = json.loads((exp04_run / "feedback/architectural-change-record.json").read_text())
        archi = verify_with_archi(exp04_run / "corrected" / spec04["feedback"]["corrected_model"],
                                  change)

    anchor = run_additional_anchor(
        ANCHOR_SPEC, out / "additional-anchor",
        "output/experiments/exp-01-removed-serving-relationship/reference-selected-scope.json")
    print(f"additional anchor: {sum(c['passed'] for c in anchor['checks'])}/"
          f"{len(anchor['checks'])} expected outcomes")

    def status(ok):
        return PASSED if ok else FAILED

    reproducible = all(r["runs_identical"] and r["matches_committed"]
                       and all(e["exit_code"] == 0 for e in r["executions"])
                       for r in reproduction.values())
    chain = [c for c in traceability["checks"] if c["level"] != "reconstructability"]
    rebuilt = [c for c in traceability["checks"] if c["level"] == "reconstructability"]
    supplementary = {
        "traceability.chain": status(all(c["passed"] for c in chain)),
        "traceability.reconstructability": status(all(c["passed"] for c in rebuilt)),
        "traceability.negative_controls": status(traceability["negative_controls_all_detected"]),
        "additional_anchor": status(anchor["passed"]),
        "reproducibility.experiments": status(reproducible),
        "archi_cli": (SKIPPED if not archi.get("performed")
                      else status(archi.get("loaded") and archi.get("applied_relationship_matches"))),
    }
    scenarios = evaluate_scenarios(spec, checks, tests["results"], controls, supplementary)
    requirements = assess_requirements(spec, scenarios)
    claims = claims_matrix(spec, requirements)

    write_json(out / "scenario-catalogue.json", catalogue(spec))
    write_json(out / "scenario-results.json", {"supplementary_checks": supplementary,
                                               "scenarios": scenarios})
    write_json(out / "requirements-assessment.json", requirements)
    write_json(out / "claims-evidence-matrix.json", claims)
    write_json(out / "controlled-comparison.json", comparison)
    write_json(out / "traceability-evaluation.json", traceability)
    write_json(out / "reproducibility-evaluation.json", {
        "experiments": reproduction,
        "by_artefact_type": repeatability_by_artefact(reproduction),
        "sources_of_nondeterminism": sorted({f"{n}/{f}" for n, r in reproduction.items()
                                             for f in r["between_runs"]["byte_differences"]}),
        "test_suite": {k: v for k, v in tests.items() if k != "results"},
        "test_results": tests["results"],
        "archi_verification": archi,
        "not_evaluated": ["Reproduction on another operating system, Python version or machine.",
                          "Interactive verification in the Archi user interface."],
    })
    write_text(out / "requirements-assessment.md", requirements_md(requirements))
    write_text(out / "controlled-comparison.md", comparison_md(comparison))
    write_text(out / "claims-evidence-matrix.md", claims_md(claims))
    write_text(out / "research-evaluation-summary.md", summary_md(
        environment, reproduction, tests, scenarios, requirements, comparison, traceability,
        anchor, archi, claims, controls, exp03_summary))

    missing = [d for d in STATIC_DOCUMENTS if not (out / d).exists()]
    write_json(out / "evaluation-manifest.json", {
        "evaluation": spec["id"], "version": spec["version"],
        "specification": {"file": SPEC, "sha256": sha256_of(SPEC)},
        "command": "python run_research_evaluation.py",
        "generated": sorted(str(p.relative_to(out)) for p in out.rglob("*")
                            if p.is_file() and p.name not in STATIC_DOCUMENTS),
        "hand_written": {d: sha256_of(out / d) if d not in missing else None
                         for d in STATIC_DOCUMENTS},
        "experiment_outputs_referenced": {n: e["committed"] for n, e in EXPERIMENTS.items()},
        "note": "Experiment outputs are referenced, not copied: the evaluation reruns each "
                "experiment into scratch directories and compares the result with the committed "
                "outputs listed here.",
    })

    failed = [s["id"] for s in scenarios if s["status"] == FAILED]
    for rid, r in requirements.items():
        print(f"{rid} {r['title']}: {r['assessment']}")
    print(f"{len(scenarios) - len(failed)}/{len(scenarios)} scenarios passed; "
          f"traceability negative controls detected: "
          f"{traceability['negative_controls_all_detected']}; wrote {out}")
    if missing:
        print(f"warning: hand-written documents missing: {missing}")
    if failed:
        parser.exit(1, f"error: scenarios failed: {failed}\n")


if __name__ == "__main__":
    main()
