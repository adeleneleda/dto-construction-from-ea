"""Run the process performance operationalisation experiment (Checkpoint 6B): lifecycle observations, ProcessExecutions and performance interpretations for the DTO constructed in exp-05.

The constructions are reproduced with the existing construction step
(experiments.conditions.construct_condition). Each scenario is run through
the shared orchestration (runtime.orchestration): binding validation,
registration, identity resolution, the purpose-specific representation at an
explicit as_of, and dispatch of the declared interpreter through the
registry. Scenario functions are given inputs only; evaluate() is the only
function that reads expected_outcomes.

Usage:
    python run_process_performance_experiment.py
    python run_process_performance_experiment.py \\
        experiments/exp-06-process-performance-operationalisation.yml \\
        --output-dir output/experiments/exp-06-process-performance-operationalisation
"""

import argparse
import hashlib
import json
import subprocess
import tempfile
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path

import yaml

from construction.constructor import construction_implementation
from experiments.conditions import construct_condition, write_json
from fingerprint import content_fingerprint, sha256_of
from ingest_events import read_events
from interpreters.performance_policy import PolicyValidationError, check_policy_applies, \
    load_policy, parse_policy
from interpreters.registry import COMPLETED
from runtime.evidence import parse_timestamp
from runtime.lifecycle import PROCESS_COMPLETED, PROCESS_STARTED, execution_id
from runtime.operationalisation import assess_operationalisation
from runtime.orchestration import interpret_at, load_construction, operationalise
from runtime.process_execution import COMPLETE, COMPLETED_AT, STARTED_AT, canonical_time

DEFAULT_SPEC = "experiments/exp-06-process-performance-operationalisation.yml"
PP, SE = "process-performance", "service-exposure"

# Mechanisms used by this experiment, classified against the 6A baseline commit.
MECHANISMS = {
    "generic (reused across purposes)": {
        "construction/constructor.py": "construction step; duplicate-applicability safeguard and "
                                       "implementation provenance added",
        "experiments/conditions.py": "shared construction entry point (construct_condition)",
        "runtime/evidence.py": "timestamp parsing, EventValidationError, EvidenceStore "
                               "(duplicates, conflicts, payload versions); one evidence kind added",
        "runtime/evidence_assessment.py": "temporal availability and evidence-identity disputes",
        "runtime/identity.py": "identity mappings and resolution (resolved/unresolved/ambiguous)",
        "runtime/validator.py": "same-model check and reviewed statuses",
        "runtime/invocation.py": "not-relevant error and rejection categories",
        "fingerprint.py": "file and content fingerprints",
        "interpreters/registry.py": "explicit interpreter registry and dispatch; runtime input "
                                    "requirements added",
        "runtime/orchestration.py": "shared operationalisation steps for both purposes",
        "runtime/operationalisation.py": "operationalisation assessment representation, with "
                                         "purpose-specific rules",
    },
    "purpose-specific: service exposure (unchanged)": {
        "ingest_events.py": "ServiceInstance ingestion",
        "runtime/binding.py": "service health binding",
        "runtime/service_instance.py": "ServiceInstance registry",
        "runtime/state.py": "bitemporal state history",
        "interpreters/service_health.py": "service health interpreter",
    },
    "purpose-specific: process performance (new)": {
        "runtime/lifecycle.py": "lifecycle contract, binding and boundary validation",
        "runtime/process_execution.py": "lifecycle correlation, ProcessExecution representation, "
                                        "derived attributes",
        "interpreters/performance_policy.py": "performance policy",
        "interpreters/process_performance.py": "process performance interpreter",
    },
}


def load_spec(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _baseline_status(path, commit):
    """Status relative to the baseline commit, from verified git history or the verified
    snapshot in research-baselines/ (evaluation/baselines.py). An undeclared path or an
    unavailable baseline raises instead of being reported as added."""
    from evaluation.baselines import default_store
    status = default_store().status(commit, path, Path(path).read_bytes())
    return "extended" if status == "modified" else status


def reuse_record(spec):
    commit = spec["baseline_commit"]
    return {"baseline_commit": commit,
            "note": "Status relative to the Checkpoint 6A commit: unchanged (same bytes), "
                    "extended (modified) or added (new file).",
            "groups": {group: {p: {"role": role, "status": _baseline_status(p, commit),
                                   "sha256": sha256_of(p)} for p, role in files.items()}
                       for group, files in MECHANISMS.items()}}


# --- Scenarios: inputs only ----------------------------------------------------------

def construct_all(spec, out_dir):
    outputs = {}
    for name, c in spec["constructions"].items():
        settings = {k: c[k] for k in ("purpose_profile", "traversal_rules", "anchor")}
        construct_condition(spec["model"]["file"], settings, out_dir, name)
        scope, skeleton, graph = load_construction(out_dir / f"{name}-selected-scope.json",
                                                   out_dir / f"{name}-dto-skeleton.json")
        outputs[name] = {"scope": scope, "skeleton": skeleton, "graph": graph}
    return outputs


def run_lifecycle(construction, scenario, as_of_times, policy, events=None):
    """{runtime, results: {label: (representation, run)}}."""
    events = read_events(scenario["events"]) if events is None else events
    runtime = operationalise(construction["scope"], construction["skeleton"], scenario["binding"],
                             events)
    results = {label: interpret_at(runtime, construction["skeleton"], construction["graph"],
                                   as_of, policy) for label, as_of in as_of_times.items()}
    return {"runtime": runtime, "results": results}


def records(run):
    return [asdict(r) for r in run["records"]]


def findings_of(run):
    return [r for r in records(run) if r["record_type"] == "execution_finding"]


def summaries_of(run):
    return {r["process_ea_id"]: r for r in records(run) if r["record_type"] == "process_summary"}


def lifecycle_view(executions):
    return [{"execution_id": e["id"], **e["execution_key"],
             "process_ea_id": e["ea_reference"]["concept_id"], "process_name": e["ea_name"],
             "lifecycle_status": e["lifecycle_assessment"]["status"],
             "reason": e["lifecycle_assessment"]["reason"],
             STARTED_AT: e["observed_attributes"][STARTED_AT]["value"],
             COMPLETED_AT: e["observed_attributes"][COMPLETED_AT]["value"],
             "execution_status": e["derived_attributes"]["execution_status"]["value"],
             "duration_seconds": e["derived_attributes"]["duration_seconds"]["value"],
             "evidence_ids": e["evidence_ids"],
             "evidence_identity_conflicts": [c["evidence_id"] for c in
                                             e["lifecycle_assessment"]
                                             ["evidence_identity_conflicts"]],
             "lifecycle_conflicts": [c["attribute"] for c in
                                     e["lifecycle_assessment"]["lifecycle_conflicts"]],
             "evidence_known_after_as_of": e["evidence_known_after_as_of"]}
            for e in executions]


def registration_counts(runtime):
    counts = {"created": 0, "duplicate": 0, "conflict": 0}
    for o in runtime.outcomes:
        counts[o["outcome"]] += 1
    return counts


def rejection_counts(runtime):
    counts = {}
    for r in runtime.rejected:
        counts[r["rejection"]] = counts.get(r["rejection"], 0) + 1
    return dict(sorted(counts.items()))


def accepted_report(runtime, events_file):
    return {"binding_id": runtime.binding.id, "events": Path(events_file).name,
            "events_sha256": sha256_of(events_file),
            "registration_counts": registration_counts(runtime),
            "accepted": [asdict(r) for r in runtime.store],
            "payload_versions": len(runtime.store.versions()),
            "registration": runtime.outcomes,
            "evidence_identity_conflicts": [
                {"id": c["incoming"].id, "stored_event": c["stored"].raw_event,
                 "incoming_event": c["incoming"].raw_event} for c in runtime.store.conflicts]}


def policy_controls(spec, construction, main_runtime, as_of):
    """Interpretation without a policy, with a policy lacking a default, and invalid policies."""
    skeleton, graph = construction["skeleton"], construction["graph"]
    _, no_policy = interpret_at(main_runtime, skeleton, graph, as_of, None)
    controls = spec["policy_controls"]
    partial = parse_policy(controls["no-default-validate-only"], "no-default-validate-only")
    check_policy_applies(partial, skeleton)
    _, partial_run = interpret_at(main_runtime, skeleton, graph, as_of, partial)
    invalid = {}
    for name, raw in controls["invalid"].items():
        try:
            check_policy_applies(parse_policy(raw, name), skeleton)
            invalid[name] = {"rejected": False, "error": None}
        except PolicyValidationError as e:
            invalid[name] = {"rejected": True, "error": str(e)}
    return {
        "no_policy": {"status": no_policy["status"], "summaries": list(summaries_of(no_policy)
                                                                     .values()),
                      "finding_types": sorted({f["type"] for f in findings_of(no_policy)})},
        "no-default-validate-only": {"policy_fingerprint": partial.fingerprint,
                                     "summaries": list(summaries_of(partial_run).values())},
        "invalid": invalid,
    }


def arrival_order_control(construction, scenario, as_of_times, policy):
    """The same final evidence in reverse arrival order: equivalent results at each as_of."""
    events = read_events(scenario["events"])
    forward = run_lifecycle(construction, scenario, as_of_times, policy, events)
    backward = run_lifecycle(construction, scenario, as_of_times, policy, list(reversed(events)))
    return {label: forward["results"][label][0]["process_executions"]
            == backward["results"][label][0]["process_executions"]
            and records(forward["results"][label][1]) == records(backward["results"][label][1])
            for label in as_of_times}


def operationalisation_assessments(spec, outputs, policy):
    pp, scenarios = outputs[PP], spec["scenarios"]
    result = {}

    def binding_ref(path):
        return {"file": Path(path).name, "sha256": sha256_of(path)}

    for label, scenario in (("process-performance-main", scenarios["main"]),
                            ("process-performance-start-only", scenarios["start-only"])):
        run = run_lifecycle(pp, scenario, {"t": scenario["as_of"]}, policy)
        rep, _ = run["results"]["t"]
        result[label] = assess_operationalisation(
            pp["skeleton"], run["runtime"], rep, scenario["as_of"],
            binding_reference={"binding_id": run["runtime"].binding.id,
                               "binding_fingerprint": run["runtime"].binding.fingerprint,
                               **binding_ref(scenario["binding"]),
                               "validation": "valid"})
    main = scenarios["main"]
    empty = run_lifecycle(pp, {**main}, {"t": main["as_of"]}, policy, events=[])
    result["process-performance-no-events"] = assess_operationalisation(
        pp["skeleton"], empty["runtime"], empty["results"]["t"][0], main["as_of"],
        binding_reference={"binding_id": empty["runtime"].binding.id, **binding_ref(main["binding"]),
                           "validation": "valid"})
    result["process-performance-no-binding"] = assess_operationalisation(
        pp["skeleton"], None, None, main["as_of"])
    se, scenario = outputs[SE], scenarios["service-exposure"]
    runtime = operationalise(se["scope"], se["skeleton"], scenario["binding"],
                             read_events(scenario["events"]))
    rep, _ = interpret_at(runtime, se["skeleton"], se["graph"], scenario["as_of"])
    result["service-exposure"] = assess_operationalisation(
        se["skeleton"], runtime, rep, scenario["as_of"],
        binding_reference={"binding_id": runtime.binding.id, **binding_ref(scenario["binding"]),
                           "validation": "valid"})
    return result


def service_exposure(spec, outputs):
    se, scenario = outputs[SE], spec["scenarios"]["service-exposure"]
    runtime = operationalise(se["scope"], se["skeleton"], scenario["binding"],
                             read_events(scenario["events"]))
    _, run = interpret_at(runtime, se["skeleton"], se["graph"], scenario["as_of"])
    return {"dispatch_status": run["status"], "interpreter": run["interpreter"],
            "interpreter_version": run["interpreter_version"], "as_of": scenario["as_of"],
            "rejected": len(runtime.rejected), "interpretations": records(run)}


# --- Traceability: semantic consistency of references --------------------------------

def trace(construction, runtime, executions, run, policy):
    scope, skeleton = construction["scope"], construction["skeleton"]
    elements = {e["id"]: e for e in scope["elements"]}
    rels = {r["id"]: r for r in scope["relationships"]}
    anchor = skeleton["anchor"]["ea_reference"]["concept_id"]
    context = {c["element_id"]: c["relationship_id"]
               for c in skeleton["architectural_context"]["constituent_processes"]}
    requirements = {r["ea_reference"]["concept_id"]: r for r in skeleton["operational_requirements"]}
    payloads = {}
    for r in runtime.store.versions():
        payloads.setdefault(r.id, []).append(r)
    by_id = {e["id"]: e for e in executions}
    finding_list, summaries = findings_of(run), summaries_of(run)
    b = runtime.binding
    failures, checked = [], 0

    def expect(condition, message):
        nonlocal checked
        checked += 1
        if not condition:
            failures.append(message)

    for f in finding_list:
        e, ea = by_id.get(f["execution_id"]), f["process_ea_id"]
        expect(e is not None and content_fingerprint(e) == f["execution_fingerprint"],
               f"{f['id']}: execution reference")
        element = elements.get(ea, {})
        expect(element.get("type") == "BusinessProcess" and element.get("name") ==
               f["process_name"], f"{f['id']}: architectural process")
        rel = rels.get(context.get(ea), {})
        expect(rel.get("type") == "CompositionRelationship" and rel.get("source_id") == anchor
               and rel.get("target_id") == ea, f"{f['id']}: selected architectural context")
        expect(requirements.get(ea, {}).get("type") == "ProcessExecution"
               and requirements[ea].get("applies_via") == f["operational_requirement"]["applies_via"],
               f"{f['id']}: ProcessExecution specification")
        key = f["execution_key"]
        mapping = [m for m in b.identity_mappings if m.target_ea_id == ea
                   and m.source_value == key["process_definition_key"]]
        expect(len(mapping) == 1 and mapping[0].id in e["identity_mapping_ids"],
               f"{f['id']}: binding mapping")
        times = {}
        for attribute, event_type in ((STARTED_AT, PROCESS_STARTED),
                                      (COMPLETED_AT, PROCESS_COMPLETED)):
            ids = f["supporting_evidence"][attribute]
            expect(bool(ids), f"{f['id']}: {attribute} evidence present")
            for i in ids:
                for p in payloads.get(i, []):
                    raw = p.raw_event
                    expect(raw["event_type"] == event_type and execution_id(
                        raw["source_id"], raw["process_definition_key"],
                        raw["process_execution_id"]) == f["execution_id"] and p.ea_id == ea
                           and canonical_time(parse_timestamp(raw["event_time"])) ==
                           e["observed_attributes"][attribute]["value"],
                           f"{f['id']}: {i} supports {attribute} of this execution")
                    times[attribute] = parse_timestamp(raw["event_time"])
        expect(len(times) == 2 and (times[COMPLETED_AT] - times[STARTED_AT]).total_seconds()
               == f["duration_seconds"], f"{f['id']}: duration from event times")
        seconds, source = policy.threshold_for(ea)
        expect(f["threshold"]["threshold_seconds"] == seconds and f["threshold"]["source"] == source
               and f["threshold"]["policy_fingerprint"] == policy.fingerprint
               and f["exceeds_threshold"] == (f["duration_seconds"] > seconds),
               f"{f['id']}: performance policy")
        expect(f["id"] in summaries[ea]["contributing_finding_ids"], f"{f['id']}: aggregated")

    for ea, s in summaries.items():
        mine = [e for e in executions if e["ea_reference"]["concept_id"] == ea]
        complete = [e["id"] for e in mine if e["lifecycle_assessment"]["status"] == COMPLETE]
        contributing = [f for f in finding_list if f["id"] in s["contributing_finding_ids"]]
        expect(sorted(f["execution_id"] for f in contributing) == sorted(complete)
               and sorted(s["duration"]["contributing_execution_ids"]) == sorted(complete),
               f"{s['id']}: contributions are exactly the complete executions")
        expect(sorted(x["execution_id"] for x in s["excluded_executions"]) ==
               sorted(e["id"] for e in mine if e["id"] not in complete),
               f"{s['id']}: excluded executions retained")
        if contributing:
            durations = [Fraction(f["duration_seconds"]) for f in contributing]
            expect(Fraction(s["duration"]["mean_seconds"]) == sum(durations) / len(durations),
                   f"{s['id']}: mean")
            expect(s["exceedance"]["denominator"] == len(contributing), f"{s['id']}: denominator")

    rep = next(f for f in finding_list if f["type"] == "prolonged_execution"
               and f["execution_key"]["process_definition_key"] == "investigate")
    e, ea = by_id[rep["execution_id"]], rep["process_ea_id"]
    chain = {
        "architectural_business_process": {k: elements[ea][k] for k in ("id", "type", "name")},
        "selected_architectural_context": {"context": "constituent_processes", "anchor": anchor,
                                           "relationship": {k: rels[context[ea]][k] for k in
                                                            ("id", "type", "source_id",
                                                             "target_id")}},
        "process_execution_specification": requirements[ea],
        "operational_binding": {"binding_id": b.id, "binding_fingerprint": b.fingerprint,
                                "mapping_ids": e["identity_mapping_ids"]},
        "accepted_lifecycle_observations": [asdict(p) for i in e["evidence_ids"]
                                            for p in payloads[i]],
        "resolved_execution_identity": {"execution_id": e["id"], **e["execution_key"]},
        "lifecycle_assessment": e["lifecycle_assessment"],
        "observed_operational_attributes": e["observed_attributes"],
        "derived_status_and_duration": e["derived_attributes"],
        "performance_policy": policy.reference(),
        "individual_performance_finding": rep,
        "aggregate_process_interpretation": summaries[ea],
    }
    return {"semantic_checks": {"checked": checked, "failed": failures,
                                "findings": len(finding_list), "summaries": len(summaries)},
            "representative_chain": chain}


# --- Evaluation: the only place expected outcomes are read ----------------------------

def _check(name, expected, observed):
    def plain(v):
        return sorted(v) if isinstance(v, set) else v
    return {"check": name, "expected": plain(expected), "observed": plain(observed),
            "passed": expected == observed}


def _summary_view(s, keys):
    view = {**{k: s["executions"][k] for k in ("known", "complete", "running_or_incomplete",
                                               "unresolved", "inconsistent", "disputed")
               if k in keys},
            "mean_seconds": s["duration"]["mean_seconds"],
            "exceed_count": s["exceedance"]["count"],
            "denominator": s["exceedance"]["denominator"],
            "proportion": s["exceedance"].get("proportion_fraction"),
            "coverage": s["evidence_coverage"]["status"]}
    return {k: v for k, v in view.items() if k in keys}


def evaluate(spec, r):
    x = spec["expected_outcomes"]
    checks = [
        _check("construction: process performance scope identical to exp-05",
               x["construction"]["process_performance_scope_identical_to_exp05"],
               r["construction_identity"]["pp_scope"]),
        _check("construction: process performance skeleton identical to exp-05",
               x["construction"]["process_performance_skeleton_identical_to_exp05"],
               r["construction_identity"]["pp_skeleton"]),
        _check("construction: service exposure skeleton identical to exp-05",
               x["construction"]["service_exposure_skeleton_identical_to_exp05"],
               r["construction_identity"]["se_skeleton"]),
        _check("construction: skeleton unchanged by operationalisation",
               x["construction"]["skeleton_unchanged_by_operationalisation"],
               r["construction_identity"]["skeleton_unchanged"]),
        _check("binding: status", x["binding"]["status"], r["binding"]["status"]),
        _check("binding: applicable processes", x["binding"]["applicable_processes"],
               r["binding"]["applicable_processes"]),
        _check("binding: applicable mappings", x["binding"]["mappings_applicable"],
               sum(m["applicable"] for m in r["binding"]["identity_mappings"])),
    ]
    m, main = x["main"], r["main"]
    checks += [
        _check("main: registration", m["registration"], main["registration"]),
        _check("main: rejected", m["rejected"], len(main["rejected"])),
        _check("main: executions", m["executions"], len(main["executions"])),
        _check("main: lifecycle", m["lifecycle"], main["lifecycle_counts"]),
        _check("main: execution-001 under different definitions are separate executions",
               m["executions_with_process_execution_id_execution-001"],
               sum(e["execution_key"]["process_execution_id"] == "execution-001"
                   for e in main["executions"])),
        _check("main: dispatch", COMPLETED, main["dispatch_status"]),
        _check("main: individual findings",
               sorted(map(list, m["findings"])),
               sorted([f["process_ea_id"], f["execution_key"]["process_execution_id"],
                       f["duration_seconds"], f["threshold"]["threshold_seconds"],
                       f["threshold"]["source"], f["exceeds_threshold"]]
                      for f in main["findings"])),
    ]
    for ea, expected in m["summaries"].items():
        checks.append(_check(f"main: summary {ea}", expected,
                             _summary_view(main["summaries"][ea], expected)))
    pay = next(e for e in main["executions"]
               if [e["execution_key"]["process_definition_key"],
                   e["execution_key"]["process_execution_id"]] ==
               m["corroborated_completion"]["execution"])
    checks.append(_check("main: corroborated completion counted once",
                         [m["corroborated_completion"]["evidence_ids"], True],
                         [pay["observed_attributes"][COMPLETED_AT]["evidence_ids"],
                          pay["observed_attributes"][COMPLETED_AT]["corroborated"]]))

    t, temporal = x["temporal"], r["temporal"]
    for label in spec["scenarios"]["temporal"]["as_of_times"]:
        checks.append(_check(f"temporal {label}: executions", t[label],
                             [[e["process_execution_id"], e["lifecycle_status"],
                               e["duration_seconds"]] for e in temporal[label]["lifecycle"]]))
        checks.append(_check(f"temporal {label}: investigate mean", t["means"][label],
                             temporal[label]["investigate_mean_seconds"]))
    checks += [
        _check("temporal: replay at C after all evidence equals C",
               t["replay_C_after_all_evidence_equals_C"], r["temporal_replay_equal"]),
        _check("temporal: arrival-order independent", t["arrival_order_independent"],
               all(r["arrival_order"].values())),
    ]

    n, neg = x["negative-controls"], r["negative"]
    checks += [
        _check("negative: registration", n["registration"], neg["registration"]),
        _check("negative: rejected", n["rejected"], neg["rejection_counts"]),
        _check("negative: rejected events", n["rejected_events"],
               {e["event_id"]: e["rejection"] for e in neg["rejected"]}),
        _check("negative: identity resolution", n["identity_resolution"],
               {e["event_id"]: e["identity_resolution"]["status"] for e in neg["rejected"]
                if "identity_resolution" in e}),
        _check("negative: lifecycle", n["lifecycle"],
               {e["process_execution_id"]: e["lifecycle_status"] for e in neg["lifecycle"]}),
        _check("negative: disputed evidence ids", n["disputed_evidence_ids"],
               neg["disputed_evidence_ids"]),
        _check("negative: durations", n["durations"],
               {e["process_execution_id"]: e["duration_seconds"] for e in neg["lifecycle"]
                if e["duration_seconds"] is not None}),
        _check("negative: investigate summary", n["investigate_summary"],
               _summary_view(neg["summaries"]["id-46627"], n["investigate_summary"])),
        _check("negative: validate summary", n["validate_summary"],
               _summary_view(neg["summaries"]["id-46659"], n["validate_summary"])),
        _check("negative: no disputed, unresolved or inconsistent execution in duration "
               "statistics", [], neg["non_complete_contributions"]),
    ]

    p, pol = x["policy"], r["policy"]
    no_policy = {s["process_ea_id"]: s for s in pol["no_policy"]["summaries"]}
    checks += [
        _check("policy: none - findings", [p["no_policy"]["findings_type"]],
               pol["no_policy"]["finding_types"]),
        _check("policy: none - exceedance unavailable", {p["no_policy"]["exceedance_status"]},
               {s["exceedance"]["status"] for s in no_policy.values()
                if s["duration"]["status"] == "available"}),
        _check("policy: none - mean still available", p["no_policy"]["investigate_mean_seconds"],
               no_policy["id-46627"]["duration"]["mean_seconds"]),
        _check("policy: no default", p["no-default-validate-only"],
               {s["process_ea_id"]: s["threshold"]["status"]
                for s in pol["no-default-validate-only"]["summaries"]
                if s["process_ea_id"] in p["no-default-validate-only"]}),
        _check("policy: invalid policies rejected", sorted(p["invalid_rejected"]),
               sorted(k for k, v in pol["invalid"].items() if v["rejected"])),
    ]

    o, ops = x["operationalisation"], r["operationalisation"]

    def gap_states(a):
        return {g["requirement"]["id"]: g["assessment"] for g in a["information_gap_assessments"]}

    for label in ("process-performance-main", "process-performance-start-only",
                  "service-exposure"):
        checks.append(_check(f"operationalisation {label}", o[label], gap_states(ops[label])))
    checks += [
        _check("operationalisation process-performance-no-events",
               {"configured_validated_no_evidence_observed"},
               set(gap_states(ops["process-performance-no-events"]).values())),
        _check("operationalisation process-performance-no-binding",
               {"unresolved_not_configured"},
               set(gap_states(ops["process-performance-no-binding"]).values())),
        _check("operationalisation: skeleton gap statuses remain",
               {o["skeleton_gap_statuses_remain"]},
               {s for a in ops.values() for s in a["skeleton_gap_statuses"].values()}),
        _check("operationalisation: skeleton unchanged", True,
               all(a["skeleton_unchanged"] for a in ops.values())),
        _check("service exposure: dispatch", x["service_exposure"]["dispatch_status"],
               r["service_exposure"]["dispatch_status"]),
        _check("service exposure: interpretations identical to exp-01 reference",
               x["service_exposure"]["interpretations_identical_to_exp01_reference"],
               r["service_exposure_identical"]),
        _check("traceability: semantic reference checks", [],
               r["trace"]["semantic_checks"]["failed"]),
        _check("deterministic", True, r["deterministic"]),
    ]
    return checks


# --- Run ---------------------------------------------------------------------------

def run_all(spec, out_dir):
    """Run every scenario, write the outputs, and return what evaluate() reads."""
    out_dir = Path(out_dir)
    outputs = construct_all(spec, out_dir)
    pp, sc = outputs[PP], spec["scenarios"]
    skeleton_fp = content_fingerprint(pp["skeleton"])
    policy = load_policy(spec["performance_policy"])
    check_policy_applies(policy, pp["skeleton"])

    def same_bytes(name, part, key):
        return (out_dir / f"{name}-{part}.json").read_bytes() == \
            Path(spec["constructions"][name][key]).read_bytes()

    main = run_lifecycle(pp, sc["main"], {"main": sc["main"]["as_of"]}, policy)
    rt = main["runtime"]
    rep, run = main["results"]["main"]
    executions = rep["process_executions"]
    binding = rt.validator.report()
    write_json(out_dir / "binding-validation.json", binding)
    write_json(out_dir / "accepted-evidence.json", accepted_report(rt, sc["main"]["events"]))
    write_json(out_dir / "rejected-evidence.json", {"binding_id": rt.binding.id,
                                                   "rejected": rt.rejected})
    write_json(out_dir / "evidence-assessments.json", rep["evidence_assessment"].to_dict()
               | {"note": "Evidence-identity assessment reused unchanged from "
                          "runtime.evidence_assessment; for process performance, a disputed "
                          "identity never supports a lifecycle transition on its own."})
    write_json(out_dir / "process-executions.json", {"as_of": sc["main"]["as_of"],
                                                    "construction_id": pp["skeleton"]
                                                    ["construction_id"],
                                                    "skeleton_fingerprint": skeleton_fp,
                                                    "process_executions": executions})
    write_json(out_dir / "lifecycle-assessments.json", {"as_of": sc["main"]["as_of"],
                                                       "lifecycle": lifecycle_view(executions)})
    interpretations = {"interpreter": run["interpreter"], "status": run["status"],
                       "interpreter_version": run["interpreter_version"],
                       "as_of": sc["main"]["as_of"], "performance_policy": policy.reference(),
                       "illustrative_thresholds": True,
                       "execution_findings": findings_of(run),
                       "process_summaries": list(summaries_of(run).values())}
    write_json(out_dir / "performance-interpretations.json", interpretations)

    # Temporal controls: one registration, several assessment times, and a replay.
    times = sc["temporal"]["as_of_times"]
    temporal_run = run_lifecycle(pp, sc["temporal"], times, policy)
    temporal = {}
    for label, as_of in times.items():
        trep, trun = temporal_run["results"][label]
        temporal[label] = {"as_of": as_of, "lifecycle": lifecycle_view(trep["process_executions"]),
                           "investigate_mean_seconds": summaries_of(trun)["id-46627"]["duration"]
                           ["mean_seconds"],
                           "investigate_summary": summaries_of(trun)["id-46627"]}
    label_c = "C-before-late-conflict"
    replay = interpret_at(temporal_run["runtime"], pp["skeleton"], pp["graph"], times[label_c],
                          policy)
    replay_equal = (replay[0]["process_executions"] ==
                    temporal_run["results"][label_c][0]["process_executions"]
                    and records(replay[1]) == records(temporal_run["results"][label_c][1]))
    arrival = {f"temporal:{k}": v for k, v in
               arrival_order_control(pp, sc["temporal"], times, policy).items()}
    arrival |= {f"main:{k}": v for k, v in
                arrival_order_control(pp, sc["main"], {"main": sc["main"]["as_of"]},
                                      policy).items()}
    write_json(out_dir / "temporal-control-results.json", {
        "events": Path(sc["temporal"]["events"]).name,
        "events_sha256": sha256_of(sc["temporal"]["events"]),
        "registration_counts": registration_counts(temporal_run["runtime"]),
        "assessments": temporal,
        "replay_of_C_after_all_evidence_registered_equals_C": replay_equal,
        "arrival_order_reversed_gives_equivalent_results": arrival,
        "limitation": "Knowledge time is the source-reported ingestion_time, not a time recorded "
                      "by the runtime. Assessment is replayed at explicit times; this is not "
                      "stream processing."})

    # Negative controls.
    neg_run = run_lifecycle(pp, sc["negative-controls"], {"n": sc["negative-controls"]["as_of"]},
                            policy)
    nrep, nrun = neg_run["results"]["n"]
    nsum = summaries_of(nrun)
    non_complete = {e["id"] for e in nrep["process_executions"]
                    if e["lifecycle_assessment"]["status"] != COMPLETE}
    negative = {
        "binding_id": neg_run["runtime"].binding.id, "as_of": sc["negative-controls"]["as_of"],
        "registration": registration_counts(neg_run["runtime"]),
        "rejection_counts": rejection_counts(neg_run["runtime"]),
        "rejected": neg_run["runtime"].rejected,
        "disputed_evidence_ids": nrep["evidence_assessment"].disputed_ids(),
        "lifecycle": lifecycle_view(nrep["process_executions"]),
        "execution_findings": findings_of(nrun),
        "summaries": nsum,
        "non_complete_contributions": sorted(
            i for s in nsum.values() for i in s["duration"]["contributing_execution_ids"]
            if i in non_complete),
    }
    policy_results = policy_controls(spec, pp, rt, sc["main"]["as_of"])
    write_json(out_dir / "negative-control-results.json",
               {"lifecycle_and_identity": negative, "performance_policy": policy_results})

    ops = operationalisation_assessments(spec, outputs, policy)
    write_json(out_dir / "operationalisation-assessment.json", ops)

    se = service_exposure(spec, outputs)
    exp01 = json.loads(Path(sc["service-exposure"]["exp01_interpretations"]).read_text())
    se_identical = se["interpretations"] == exp01["interpretations"]
    write_json(out_dir / "service-exposure-results.json",
               se | {"identical_to_exp01_reference_interpretations": se_identical})

    trace_result = trace(pp, rt, executions, run, policy)
    write_json(out_dir / "performance-trace.json", trace_result)

    lifecycle_counts = {}
    for e in executions:
        s = e["lifecycle_assessment"]["status"]
        lifecycle_counts[s] = lifecycle_counts.get(s, 0) + 1
    return {
        "construction_identity": {
            "pp_scope": same_bytes(PP, "selected-scope", "exp05_scope"),
            "pp_skeleton": same_bytes(PP, "dto-skeleton", "exp05_skeleton"),
            "se_skeleton": same_bytes(SE, "dto-skeleton", "exp05_skeleton"),
            "skeleton_unchanged": content_fingerprint(pp["skeleton"]) == skeleton_fp and
            (out_dir / f"{PP}-dto-skeleton.json").read_bytes() ==
            Path(spec["constructions"][PP]["exp05_skeleton"]).read_bytes()},
        "binding": binding,
        "main": {"registration": registration_counts(rt), "rejected": rt.rejected,
                 "executions": executions, "lifecycle_counts": lifecycle_counts,
                 "dispatch_status": run["status"], "findings": findings_of(run),
                 "summaries": summaries_of(run)},
        "temporal": temporal, "temporal_replay_equal": replay_equal, "arrival_order": arrival,
        "negative": negative, "policy": policy_results, "operationalisation": ops,
        "service_exposure": se, "service_exposure_identical": se_identical,
        "trace": trace_result, "policy_object": policy,
    }


OUTPUT_FILES = ("binding-validation.json", "accepted-evidence.json", "rejected-evidence.json",
                "evidence-assessments.json", "process-executions.json",
                "lifecycle-assessments.json", "performance-interpretations.json",
                "temporal-control-results.json", "negative-control-results.json",
                "operationalisation-assessment.json", "service-exposure-results.json",
                "performance-trace.json", f"{PP}-selected-scope.json", f"{PP}-dto-skeleton.json",
                f"{SE}-selected-scope.json", f"{SE}-dto-skeleton.json")


def build_manifest(spec, spec_path, policy):
    sc = spec["scenarios"]
    fixtures = sorted({s["events"] for s in sc.values()})
    bindings = sorted({s["binding"] for s in sc.values()})
    return {
        "experiment_id": spec["id"],
        "description": spec["description"].strip(),
        "specification": {"file": Path(spec_path).as_posix(), "sha256": sha256_of(spec_path)},
        "model": spec["model"],
        "constructions": {n: {**{k: c[k] for k in ("purpose_profile", "traversal_rules",
                                                   "anchor")},
                              "purpose_profile_sha256": sha256_of(c["purpose_profile"]),
                              "traversal_rules_sha256": sha256_of(c["traversal_rules"])}
                          for n, c in spec["constructions"].items()},
        "construction_implementation": construction_implementation(),
        "bindings": {b: {"sha256": sha256_of(b)} for b in bindings},
        "performance_policy": policy.reference() | {"status": policy.status,
                                                    "note": "Illustrative thresholds for the "
                                                            "synthetic experiment; not validated "
                                                            "service-level agreements."},
        "evidence_fixtures": {f: {"sha256": sha256_of(f), "synthetic": True} for f in fixtures},
        "interpretation_times": {k: s.get("as_of") or s.get("as_of_times")
                                 for k, s in sc.items()},
        "reuse": reuse_record(spec),
        "expected_outcomes": spec["expected_outcomes"],
    }


def summary_md(spec, r, checks):
    main = r["main"]
    lines = ["# Process performance operationalisation (exp-06)", "",
             "Generated from the experiment outputs. Synthetic observations; illustrative "
             "thresholds, not validated service-level agreements.", "",
             f"Main scenario at {spec['scenarios']['main']['as_of']}: "
             f"{len(main['executions'])} executions, lifecycle {main['lifecycle_counts']}, "
             f"registration {main['registration']}.", "",
             "| Process | Known | Complete | Running | Unresolved / inconsistent / disputed | "
             "Mean (s) | Threshold (s) | Exceeding | Coverage |", "|---|---|---|---|---|---|---|---|---|"]
    for s in main["summaries"].values():
        e = s["executions"]
        lines.append(
            f"| {s['process_name']} ({s['process_ea_id']}) | {e['known']} | {e['complete']} | "
            f"{e['running_or_incomplete']} | {e['unresolved']} / {e['inconsistent']} / "
            f"{e['disputed']} | {s['duration']['mean_seconds'] if s['duration']['mean_seconds'] is not None else s['duration']['status']} | "
            f"{s['threshold']['threshold_seconds']} ({s['threshold']['source']}) | "
            f"{s['exceedance'].get('proportion_fraction') or s['exceedance']['status']} | "
            f"{s['evidence_coverage']['status']} |")
    lines += ["", "| Execution | Duration (s) | Threshold (s) | Exceeds |", "|---|---|---|---|"]
    for f in main["findings"]:
        k = f["execution_key"]
        lines.append(f"| {k['process_definition_key']}/{k['process_execution_id']} | "
                     f"{f['duration_seconds']} | {f['threshold']['threshold_seconds']} | "
                     f"{f['exceeds_threshold']} |")
    lines += ["", "Operationalisation assessment (information gaps and operational requirements):", ""]
    for label, a in r["operationalisation"].items():
        lines.append(f"- {label}: {a['assessment_counts']}")
    passed = sum(c["passed"] for c in checks)
    lines += ["", f"Evaluation: {passed}/{len(checks)} expected outcomes met "
                  "(`performance-evaluation.json`).", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("spec", nargs="?", default=DEFAULT_SPEC)
    parser.add_argument("--output-dir",
                        help="where to write the results (default: output/experiments/<id>)")
    args = parser.parse_args()
    spec = load_spec(args.spec)
    out_dir = Path(args.output_dir or f"output/experiments/{spec['id']}")
    if sha256_of(spec["model"]["file"]) != spec["model"]["sha256"]:
        parser.exit(1, f"error: {spec['model']['file']} is not the specified model\n")

    inputs_only = {k: v for k, v in spec.items() if k != "expected_outcomes"}
    result = run_all(inputs_only, out_dir)
    with tempfile.TemporaryDirectory() as tmp:
        run_all(inputs_only, tmp)
        result["deterministic"] = all((Path(tmp) / n).read_bytes() == (out_dir / n).read_bytes()
                                      for n in OUTPUT_FILES)
    checks = evaluate(spec, result)
    write_json(out_dir / "experiment-manifest.json",
               build_manifest(spec, args.spec, result["policy_object"]))
    write_json(out_dir / "performance-evaluation.json", {
        "experiment_id": spec["id"], "passed": all(c["passed"] for c in checks),
        "checks": checks})
    (out_dir / "performance-summary.md").write_text(summary_md(spec, result, checks),
                                                    encoding="utf-8")
    failed = [c["check"] for c in checks if not c["passed"]]
    print(f"main: {len(result['main']['executions'])} execution(s), "
          f"{len(result['main']['findings'])} finding(s); trace checks "
          f"{result['trace']['semantic_checks']['checked']} "
          f"({len(result['trace']['semantic_checks']['failed'])} failed)")
    print(f"{len(checks) - len(failed)}/{len(checks)} expected outcome(s) met; wrote {out_dir}")
    if failed:
        parser.exit(1, "error: expected outcomes not met: " + "; ".join(failed) + "\n")


if __name__ == "__main__":
    main()
