"""Same-purpose reuse demonstration: the service_exposure purpose on a second ArchiSurance anchor (Checkpoint 5, REQ5).

Runs the unchanged Checkpoint 1 pipeline (experiments.conditions.run_condition:
scope selection, skeleton construction, ingestion, service health
interpretation) with a different anchor, binding and observations. Nothing in
the construction engine, purpose profile, traversal rules or interpreter is
changed or parameterised for the new anchor.
"""

from pathlib import Path

import yaml

from experiments.conditions import run_condition, write_json
from fingerprint import sha256_of

# Mechanisms and specifications reused unchanged, recorded by fingerprint.
REUSED = ("selection/traversal.py", "selection/rules.py", "selection/scope_file.py",
          "construction/constructor.py", "construction/profile.py", "runtime/validator.py",
          "runtime/evidence.py", "runtime/state.py", "interpreters/service_health.py",
          "experiments/conditions.py")


def _check(name, expected, observed):
    return {"check": name, "expected": expected, "observed": observed,
            "passed": expected == observed}


def run_additional_anchor(spec_path, out_dir, reference_scope_path):
    spec = yaml.safe_load(Path(spec_path).read_text(encoding="utf-8"))
    c = spec["construction"]
    if sha256_of(c["model"]) != c["model_sha256"]:
        raise ValueError(f"{c['model']} is not the model the demonstration was specified for")
    reference_before = sha256_of(reference_scope_path)
    settings = {k: c[k] for k in ("traversal_rules", "purpose_profile", "anchor", "binding",
                                  "events", "as_of")}
    now = run_condition(c["model"], settings, out_dir, "customer-administration")
    later = run_condition(c["model"], {**settings, "as_of": c["later_as_of"]}, out_dir,
                          "customer-administration-later")

    scope, skeleton = now["selected-scope"], now["dto-skeleton"]
    context = skeleton["architectural_context"]

    def state(outputs):
        (s,) = outputs["evidence"]["state_at_as_of"]
        return s["value"]

    def findings(outputs, status):
        return sorted(r["target_ea_id"] for r in outputs["interpretations"]["interpretations"]
                      if r["type"] == "potentially_exposed" and r["status"] == status)

    observed = {
        "selected_elements": sorted(e["id"] for e in scope["elements"]),
        "selected_relationships": sorted(r["id"] for r in scope["relationships"]),
        "directly_served_processes": [e["element_id"]
                                      for e in context["directly_served_processes"]],
        "realizing_components": [e["element_id"] for e in context["realizing_components"]],
        "operational_requirements": [[r["type"], r["ea_reference"]["concept_id"]]
                                     for r in skeleton["operational_requirements"]],
        "information_gaps": [g["kind"] for g in skeleton["information_gaps"]],
        "rejected_events": [r["raw_event"]["event_id"] for r in now["evidence"]["rejected"]],
        "health_state_at_as_of": state(now),
        "potentially_exposed_at_as_of": {
            r["target_ea_id"]: r["supporting_relationship_id"]
            for r in now["interpretations"]["interpretations"]
            if r["type"] == "potentially_exposed" and r["status"] == "current"},
        "health_state_at_later_as_of": state(later),
        "current_findings_at_later_as_of": findings(later, "current"),
        "historical_findings_at_later_as_of": findings(later, "historical"),
        "reference_scope_unchanged": sha256_of(reference_scope_path) == reference_before,
    }
    expected = spec["expected_outcomes"]
    checks = [_check(k, expected[k], observed[k]) for k in expected]
    result = {
        "demonstration": spec["id"],
        "kind": "same-purpose reuse on a second anchor of the same organisational model; not a "
                "second-purpose or second-organisation evaluation",
        "selection": spec["selection"],
        "reused_unchanged": {
            "mechanisms": {p: sha256_of(p) for p in REUSED},
            "specifications": {k: {"file": c[k], "sha256": sha256_of(c[k])}
                               for k in ("model", "traversal_rules", "purpose_profile")},
        },
        "changed_inputs": {
            "anchor": c["anchor"],
            "binding": {"file": c["binding"], "sha256": sha256_of(c["binding"])},
            "events": {"file": c["events"], "sha256": sha256_of(c["events"])},
        },
        "observed": observed,
        "checks": checks,
        "passed": all(x["passed"] for x in checks),
        "limitations": [
            "Same purpose profile, same organisational model and the same observation type: "
            "this shows anchor-level reuse, not cross-purpose or cross-organisation reuse.",
            "The anchor's scope was computed during anchor selection (tie-break), so the scope "
            "expectation was confirmed by hand derivation but is not blind.",
            "Selection criterion C5 had to be relaxed: no ApplicationService met all five "
            "criteria fixed in advance.",
            "Only health observations are integrated for this anchor; no invocation evidence or "
            "corrective feedback is evaluated for it.",
        ],
    }
    write_json(Path(out_dir) / "additional-anchor-result.json", result)
    return result
