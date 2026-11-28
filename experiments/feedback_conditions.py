"""Run dependency conformance (Checkpoint 2) for experimental conditions, compare and evaluate them.

run_feedback_condition() runs the Checkpoint 1 pipeline unchanged
(experiments.conditions.run_condition), then registers the invocation
observations and interprets them. It is given the condition's inputs only:
model, traversal rules and the shared settings, never the experiment's
ground truth or expected outcomes.

compare_dependency_conditions() looks only at the conditions' outputs.
evaluate_feedback() is the only function that reads the expected outcomes.
"""

import json
from dataclasses import asdict
from pathlib import Path

from detect_discrepancies import evidence_report
from experiments.conditions import run_condition, write_json
from feedback.config import load_feedback_config
from fingerprint import sha256_of
from ingest_events import read_events
from interpreters.dependency_conformance import (
    interpret_dependencies,
    interpretation_report,
    load_resolution_context,
)
from runtime.evidence import EvidenceStore
from runtime.invocation import InvocationValidator, load_observation_binding, register_all


def _fingerprints(paths):
    return {name: sha256_of(path) for name, path in paths.items()}


def detect(model_path, scope, skeleton, feedback_path, binding_path, events_path, as_of):
    """Register invocation observations and interpret them against one DTO.
    Returns (observations, interpretations, binding) as JSON-ready dicts."""
    feedback = load_feedback_config(feedback_path)
    binding = load_observation_binding(binding_path)
    validator = InvocationValidator(binding, feedback, scope, skeleton)
    context = load_resolution_context(model_path, scope, skeleton)
    store = EvidenceStore()
    rejected, outcomes = register_all(read_events(events_path), validator, store)
    interpretations = interpret_dependencies(store.versions(), binding, feedback, scope, skeleton,
                                             context, as_of)
    name = Path(events_path).name
    return (evidence_report(binding, name, store, rejected, outcomes),
            interpretation_report(interpretations, feedback, skeleton, context, as_of, name),
            binding)


def run_feedback_condition(model_path, settings, out_dir, prefix):
    """Checkpoint 1 pipeline plus dependency conformance on one condition.

    settings: shared settings merged with the condition's traversal_rules.
    Writes <prefix>-{selected-scope,dto-skeleton,evidence,interpretations,
    invocation-evidence,dependency-interpretations}.json and returns them,
    with an integrity record of the files detection must not change."""
    outputs = run_condition(model_path, settings, out_dir, prefix)
    out_dir = Path(out_dir)
    protected = {"ea_model": model_path,
                 **{name: out_dir / f"{prefix}-{name}.json"
                    for name in ("selected-scope", "dto-skeleton", "evidence", "interpretations")}}
    before = _fingerprints(protected)

    scope = json.loads(protected["selected-scope"].read_text(encoding="utf-8"))
    skeleton = json.loads(protected["dto-skeleton"].read_text(encoding="utf-8"))
    observations, interpretations, binding = detect(
        model_path, scope, skeleton, settings["feedback"], settings["invocation_binding"],
        settings["invocation_events"], settings["as_of"])
    write_json(out_dir / f"{prefix}-invocation-evidence.json", observations)
    write_json(out_dir / f"{prefix}-dependency-interpretations.json", interpretations)

    after = _fingerprints(protected)
    outputs.update({
        "invocation-evidence": observations,
        "dependency-interpretations": interpretations,
        "binding": binding,
        "integrity": {name: {"sha256_before": before[name], "sha256_after": after[name],
                             "unchanged": before[name] == after[name]} for name in protected},
    })
    return outputs


def run_negative_controls(model_path, condition, settings, controls, out_dir):
    """Negative-control observations against an already constructed condition."""
    observations, interpretations, binding = detect(
        model_path, condition["selected-scope"], condition["dto-skeleton"], settings["feedback"],
        controls["invocation_binding"], controls["invocation_events"], settings["as_of"])
    write_json(Path(out_dir) / "negative-controls-invocation-evidence.json", observations)
    write_json(Path(out_dir) / "negative-controls-dependency-interpretations.json", interpretations)
    return {"invocation-evidence": observations, "dependency-interpretations": interpretations,
            "binding": binding}


def binding_summary(binding):
    """An observation binding as JSON, for the experiment's record of identity mappings."""
    return asdict(binding)


# --- Comparison: outputs only ----------------------------------------------

def _subject(record):
    subjects = record["architectural_subjects"]
    return subjects.get("service_ea_id"), subjects.get("process_ea_id")


def _row(record, scope):
    assessment = record["relationship_assessment"] or {}
    resolution = record["identity_resolution"]
    return {
        "interpretation_id": record["id"],
        "classification": record["classification"],
        "invocation_observed": bool(record["supporting_evidence_ids"]
                                    or record["insufficient_evidence"]),
        "service_identity_resolved": all(r["status"] == "resolved" for r in resolution["service"]),
        "process_identity_resolved": all(r["status"] == "resolved" for r in resolution["process"]),
        "process_in_selected_scope": record["scope_membership"]["process_in_selected_scope"],
        "relationship_in_selected_subset": assessment.get("present_in_selected_scope"),
        "relationship_in_complete_ea": assessment.get("present_in_originating_ea"),
        "relationship_ids": assessment.get("originating_ea_relationship_ids"),
        "supporting_evidence_ids": record["supporting_evidence_ids"],
        "originating_ea_sha256": record["originating_ea_model"]["sha256"],
        "selected_scope_size": {"elements": len(scope["elements"]),
                                "relationships": len(scope["relationships"])},
    }


def compare_dependency_conditions(conditions):
    """conditions: name -> run_feedback_condition() outputs. For each subject,
    what every condition concluded, and what else the conditions show."""
    by_subject = {}
    for name, outputs in conditions.items():
        for record in outputs["dependency-interpretations"]["interpretations"]:
            by_subject.setdefault(_subject(record), {})[name] = _row(record,
                                                                      outputs["selected-scope"])

    def exposed(outputs):
        return sorted(r["target_ea_id"] for r in outputs["interpretations"]["interpretations"]
                      if r["type"] == "potentially_exposed" and r["status"] == "current")

    def evidence_ids(outputs):
        return sorted(r["id"] for r in outputs["invocation-evidence"]["accepted"])

    names = list(conditions)
    return {
        "conditions": names,
        "same_accepted_observations": len({tuple(evidence_ids(o))
                                           for o in conditions.values()}) == 1,
        "subjects": [
            {"service_ea_id": service, "process_ea_id": process,
             "by_condition": {n: rows.get(n) for n in names},
             "classification_differs": len({(rows.get(n) or {}).get("classification")
                                            for n in names}) > 1}
            for (service, process), rows in sorted(by_subject.items(),
                                                   key=lambda kv: tuple(x or "" for x in kv[0]))],
        # Checkpoint 1 outputs, alongside: detection did not change them.
        "service_exposure": {n: exposed(o) for n, o in conditions.items()},
        "information_gaps": {n: [g["kind"] for g in o["dto-skeleton"]["information_gaps"]]
                             for n, o in conditions.items()},
        "integrity": {n: {name: item["unchanged"] for name, item in o["integrity"].items()}
                      for n, o in conditions.items()},
    }


# --- Evaluation: the only place expected outcomes are read ----------------

def _check(name, expected, observed):
    return {"check": name, "expected": expected, "observed": observed,
            "passed": expected == observed}


def evaluate_feedback(spec, conditions, negative):
    """[{check, expected, observed, passed}] for each expected outcome."""
    expected = spec["expected_outcomes"]
    checks = []

    for name, items in expected["dependency_interpretations"].items():
        records = {_subject(r): r
                   for r in conditions[name]["dependency-interpretations"]["interpretations"]}
        for item in items:
            subject = (item["service_ea_id"], item["process_ea_id"])
            record = records.get(subject)
            assessment = (record or {}).get("relationship_assessment") or {}
            observed = None if record is None else {
                "classification": record["classification"],
                "process_in_selected_scope":
                    record["scope_membership"]["process_in_selected_scope"],
                "present_in_selected_scope": assessment.get("present_in_selected_scope"),
                "present_in_originating_ea": assessment.get("present_in_originating_ea"),
                "relationship_ids": assessment.get("originating_ea_relationship_ids"),
                "supporting_evidence_ids": record["supporting_evidence_ids"],
            }
            want = {k: v for k, v in item.items() if k not in ("service_ea_id", "process_ea_id")}
            checks.append(_check(f"{name}: {subject[0]} -> {subject[1]}", want, observed))
        checks.append(_check(f"{name}: no other subjects",
                             sorted((i["service_ea_id"], i["process_ea_id"]) for i in items),
                             sorted(records)))

    for name, scope in expected["selected_scope"].items():
        selected = conditions[name]["selected-scope"]
        checks.append(_check(f"{name}: selected scope", scope, {
            "elements": sorted(e["id"] for e in selected["elements"]),
            "relationships": sorted(r["id"] for r in selected["relationships"])}))

    comparison = compare_dependency_conditions(conditions)
    for name, ids in expected["potentially_exposed"].items():
        checks.append(_check(f"{name}: potentially exposed",
                             ids, comparison["service_exposure"][name]))
    for name, kinds in expected["information_gaps"].items():
        checks.append(_check(f"{name}: information gaps",
                             kinds, comparison["information_gaps"][name]))
    for name, items in comparison["integrity"].items():
        checks.append(_check(f"{name}: unchanged by discrepancy detection",
                             {k: True for k in items}, items))

    controls = expected["negative_controls"]
    observations = negative["invocation-evidence"]
    checks.append(_check("negative controls: rejected", controls["rejected"],
                         {r["event_id"]: r["rejection"] for r in observations["rejected"]}))
    checks.append(_check("negative controls: registration", controls["registration"],
                         [[o["evidence_id"], o["outcome"]] for o in observations["registration"]]))
    records = negative["dependency-interpretations"]["interpretations"]
    checks.append(_check("negative controls: classifications", controls["classifications"],
                         {r["id"]: r["classification"] for r in records}))
    checks.append(_check("negative controls: no potential_missing_relationship", [],
                         [r["id"] for r in records
                          if r["classification"] == "potential_missing_relationship"]))
    return checks
