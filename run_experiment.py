"""Run a controlled architectural discrepancy experiment: reference vs. experimental EA model.

Generates the experimental model (the original without one relationship),
runs the unchanged pipeline on both models, and writes the experiment
manifest, both conditions' outputs and their comparison.

Usage:
    python run_experiment.py
    python run_experiment.py experiments/exp-01-removed-serving-relationship.yml \\
        --output-dir output/experiments/exp-01-removed-serving-relationship
"""

import argparse
from pathlib import Path

import yaml

from experiments.conditions import compare_conditions, run_condition, write_json
from experiments.evaluation import evaluate
from experiments.model_variant import read_model_text, remove_relationship, write_model_text
from fingerprint import sha256_of

DEFAULT_SPEC = "experiments/exp-01-removed-serving-relationship.yml"
EXPERIMENTAL_MODEL = "experimental-ea-model.archimate"


def load_spec(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def generate_experimental_model(spec, out_dir):
    """Write the experimental model; return (path, removal report)."""
    original = spec["original_model"]
    actual = sha256_of(original["file"])
    if actual != original["sha256"]:
        raise ValueError(f"{original['file']} has sha256 {actual}, but the experiment "
                         f"was specified for {original['sha256']}")
    removed_id = spec["ground_truth"]["removed_relationship"]["id"]
    text, report = remove_relationship(read_model_text(original["file"]), removed_id)
    path = Path(out_dir) / EXPERIMENTAL_MODEL
    path.parent.mkdir(parents=True, exist_ok=True)
    write_model_text(path, text)
    return path, report


def build_manifest(spec, spec_path, experimental_model, report):
    settings = spec["construction"]
    return {
        "experiment_id": spec["id"],
        "description": spec["description"].strip(),
        "specification": {"file": Path(spec_path).as_posix(), "sha256": sha256_of(spec_path)},
        "original_model": {"file": spec["original_model"]["file"],
                           "sha256": sha256_of(spec["original_model"]["file"])},
        "experimental_model": {
            "file": experimental_model.name,
            "sha256": sha256_of(experimental_model),
            "derived_from_sha256": spec["original_model"]["sha256"],
            "generated_by": "run_experiment.py (experiments.model_variant.remove_relationship)",
        },
        "purpose_profile": {"id": settings["purpose_profile_id"],
                            "version": settings["purpose_profile_version"],
                            "file": settings["purpose_profile"],
                            "sha256": sha256_of(settings["purpose_profile"])},
        "architectural_anchor": settings["anchor"],
        "construction": {
            "traversal_rules": settings["traversal_rules"],
            "traversal_rules_sha256": sha256_of(settings["traversal_rules"]),
            "binding": settings["binding"],
            "events": settings["events"],
            "events_sha256": sha256_of(settings["events"]),
            "as_of": settings["as_of"],
        },
        # Evaluation metadata only: never an input to discrepancy detection.
        "ground_truth": {**spec["ground_truth"],
                         "rationale": spec["ground_truth"]["rationale"].strip(),
                         "applied_removal": report},
        "expected_outcomes": spec["expected_outcomes"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", nargs="?", default=DEFAULT_SPEC,
                        help=f"experiment specification YAML (default: {DEFAULT_SPEC})")
    parser.add_argument("--output-dir",
                        help="where to write the results (default: output/experiments/<id>)")
    args = parser.parse_args()

    spec = load_spec(args.spec)
    out_dir = Path(args.output_dir or f"output/experiments/{spec['id']}")
    settings = spec["construction"]

    try:
        experimental_model, report = generate_experimental_model(spec, out_dir)
    except ValueError as e:
        parser.exit(1, f"error: {e}\n")
    rel = report["relationship"]
    print(f"Wrote {experimental_model}: {spec['original_model']['file']} without {rel['id']} "
          f"({rel['source']['name']} --[{rel['type']}]--> {rel['target']['name']}), "
          f"{len(report['view_references'])} view reference(s) removed")

    manifest = build_manifest(spec, args.spec, experimental_model, report)
    write_json(out_dir / "experiment-manifest.json", manifest)

    reference = run_condition(spec["original_model"]["file"], settings, out_dir, "reference")
    experimental = run_condition(experimental_model, settings, out_dir, "experimental")
    comparison = compare_conditions(spec["original_model"]["file"], experimental_model,
                                    reference, experimental)
    checks = evaluate(spec, experimental_model, reference, experimental, comparison)
    write_json(out_dir / "baseline-comparison.json", {
        "experiment_id": spec["id"],
        "as_of": settings["as_of"],
        "comparison": comparison,
        "evaluation": {"passed": all(c["passed"] for c in checks), "checks": checks},
    })

    for name, condition in (("reference", reference), ("experimental", experimental)):
        found = sorted(r["target_ea_id"] for r in condition["interpretations"]["interpretations"])
        print(f"{name}: {len(condition['selected-scope']['elements'])} element(s), "
              f"{len(condition['selected-scope']['relationships'])} relationship(s) selected; "
              f"potentially exposed: {', '.join(found) or 'none'}")
    lost = comparison["exposure_findings"]["no_longer_established"]
    print("no longer established: " + (", ".join(f["target_ea_id"] for f in lost) or "none"))
    failed = [c["check"] for c in checks if not c["passed"]]
    print(f"{len(checks) - len(failed)}/{len(checks)} expected outcome(s) met; wrote {out_dir}")
    if failed:
        parser.exit(1, "error: expected outcomes not met: " + "; ".join(failed) + "\n")


if __name__ == "__main__":
    main()
