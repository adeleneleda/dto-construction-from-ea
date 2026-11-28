"""Cross-purpose research evaluation (WP2, Checkpoint 6C).

Every result here comes from executing the current implementation: the six
experiment runners (twice), the test suite, the construction, orchestration,
interpreters and assessment, and source comparisons with the historical
baseline commits (verified git history or verified snapshots; see
evaluation/baselines.py). Expected
outcomes are read from evaluation/cross-purpose-evaluation.yml, written by
hand before the first run; nothing is derived from an output and then
compared with itself. Independent checks (e.g. durations) are recomputed
from raw fixtures without the runtime.

Each section returns {"checks": [...], ...data}. A check is
{"id", "expected", "observed", "passed"}. Check ids are referenced by the
requirement criteria in the specification.

The Checkpoint 5 machinery is reused: experiment reproduction helpers,
directory comparison, test execution, semantic traceability of the feedback
chain with its negative controls, the additional-anchor demonstration,
scenario evaluation and Archi verification.
"""

import copy
import importlib.util
import json
import re
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import yaml

from evaluation.assessment import FAILED, PASSED, SKIPPED
from evaluation.baselines import default_store
from evaluation.reproducibility import ROOT, compare_directories, _files
from fingerprint import content_fingerprint, sha256_of

SPEC = "evaluation/cross-purpose-evaluation.yml"
CP5_SPEC = "evaluation/research-evaluation.yml"

EXPERIMENTS = {
    "exp-01": {"runner": "run_experiment.py",
               "spec": "experiments/exp-01-removed-serving-relationship.yml",
               "committed": "output/experiments/exp-01-removed-serving-relationship",
               "evaluation": "baseline-comparison.json"},
    "exp-02": {"runner": "run_feedback_experiment.py",
               "spec": "experiments/exp-02-dependency-conformance.yml",
               "committed": "output/experiments/exp-02-dependency-conformance",
               "evaluation": "discrepancy-evaluation.json"},
    "exp-03": {"runner": "run_proposal_experiment.py",
               "spec": "experiments/exp-03-corrective-proposals.yml",
               "committed": "output/experiments/exp-03-corrective-proposals",
               "evaluation": "proposal-evaluation.json"},
    "exp-04": {"runner": "run_feedback_loop_experiment.py",
               "spec": "experiments/exp-04-architectural-feedback-loop.yml",
               "committed": "output/experiments/exp-04-architectural-feedback-loop",
               "evaluation": "feedback-loop-evaluation.json"},
    "exp-05": {"runner": "run_process_construction_experiment.py",
               "spec": "experiments/exp-05-process-performance-construction.yml",
               "committed": "output/experiments/exp-05-process-performance-construction",
               "evaluation": "construction-evaluation.json"},
    "exp-06": {"runner": "run_process_performance_experiment.py",
               "spec": "experiments/exp-06-process-performance-operationalisation.yml",
               "committed": "output/experiments/exp-06-process-performance-operationalisation",
               "evaluation": "performance-evaluation.json"},
}

SE, PP = "service-exposure", "process-performance"
INVESTIGATE, VALIDATE, NOTIFY = "id-46627", "id-46659", "id-46643"
MAIN_EVENTS = "synthetic-logs/process-lifecycle-main.jsonl"
TEMPORAL_EVENTS = "synthetic-logs/process-lifecycle-temporal.jsonl"
NEG_EVENTS = "synthetic-logs/process-lifecycle-negative-controls.jsonl"
LIFECYCLE_BINDING = "bindings/process-lifecycle.yml"
NEG_BINDING = "bindings/process-lifecycle-negative-controls.yml"
INVALID_BINDING = "experiments/fixtures/process-lifecycle-invalid-binding.yml"
HEALTH_BINDING = "bindings/service-monitor.yml"
HEALTH_EVENTS = "synthetic-logs/test-01-single-degradation.jsonl"
HEALTH_AS_OF = "2026-10-30T11:01:00Z"
POLICY = "performance_policies/process-performance-thresholds.yml"


def load_yaml(path):
    return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _plain(v):
    return sorted(v) if isinstance(v, (set, frozenset)) else v


class Checks:
    def __init__(self):
        self.items = []

    def add(self, cid, expected, observed, **extra):
        expected, observed = _plain(expected), _plain(observed)
        self.items.append({"id": cid, "expected": expected, "observed": observed,
                           "passed": expected == observed, **extra})
        return expected == observed


def _run(command, **kwargs):
    return subprocess.run(command, capture_output=True, text=True, cwd=ROOT, **kwargs)


def _historical_source(commit, path):
    """Bytes of path at a historical baseline commit, from verified git history or the
    verified snapshot (evaluation/baselines.py). Raises if neither is available."""
    return default_store().read(commit, path)


def _flatten(value, prefix=""):
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            out |= _flatten(v, f"{prefix}.{k}" if prefix else str(k))
        return out
    return {prefix: value}


# --- Construction and runtime helpers ---------------------------------------------------

def constructions(exp05_dir):
    """{purpose: {"scope", "skeleton", "graph"}} from a fresh exp-05 run."""
    from runtime.orchestration import load_construction
    out = {}
    for name in (SE, PP):
        scope, skeleton, graph = load_construction(Path(exp05_dir) / f"{name}-selected-scope.json",
                                                   Path(exp05_dir) / f"{name}-dto-skeleton.json")
        out[name] = {"scope": scope, "skeleton": skeleton, "graph": graph}
    return out


def read_events(path):
    from ingest_events import read_events as read
    return read(path)


def operationalise_pp(c, events, binding=LIFECYCLE_BINDING):
    from runtime.orchestration import operationalise
    return operationalise(c["scope"], c["skeleton"], binding, events)


def interpret(c, runtime, as_of, policy):
    from runtime.orchestration import interpret_at
    return interpret_at(runtime, c["skeleton"], c["graph"], as_of, policy)


def records(run):
    return [asdict(r) for r in run["records"]]


def findings_of(run):
    return [r for r in records(run) if r["record_type"] == "execution_finding"]


def summaries_of(run):
    return {r["process_ea_id"]: r for r in records(run) if r["record_type"] == "process_summary"}


def known_at(event):
    return max(datetime.fromisoformat(event["ingestion_time"].replace("Z", "+00:00")),
               datetime.fromisoformat(event["event_time"].replace("Z", "+00:00")))


def _dt(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


# --- 7. Regression ------------------------------------------------------------------------

def run_experiment(name, out_dir):
    e = EXPERIMENTS[name]
    process = _run([sys.executable, e["runner"], e["spec"], "--output-dir", str(out_dir)],
                   timeout=1800)
    summary = next((line for line in process.stdout.splitlines()
                    if "expected outcome(s) met" in line), None)
    met = re.match(r"(\d+)/(\d+)", summary or "")
    return {"command": f"python {e['runner']} {e['spec']} --output-dir <scratch>",
            "exit_code": process.returncode,
            "checks_met": int(met.group(1)) if met else None,
            "checks_total": int(met.group(2)) if met else None,
            "stderr_tail": process.stderr.strip().splitlines()[-3:]}


def reproduce(scratch, runs=2):
    """Run every experiment `runs` times; compare runs and the committed outputs."""
    results, run_dirs = {}, {}
    for name, e in EXPERIMENTS.items():
        dirs = [Path(scratch) / f"{name}-run{i + 1}" for i in range(runs)]
        executions = [run_experiment(name, d) for d in dirs]
        between = compare_directories(dirs[0], dirs[1])
        against = compare_directories(ROOT / e["committed"], dirs[0])
        results[name] = {"executions": executions, "between_runs": between,
                         "against_committed": against,
                         "runs_identical": not (between["byte_differences"]
                                                or between["only_in_first"]
                                                or between["only_in_second"])}
        run_dirs[name] = dirs
    return results, run_dirs


def _committed_checks(name):
    data = load_json(ROOT / EXPERIMENTS[name]["committed"] / EXPERIMENTS[name]["evaluation"])
    return data.get("checks") or data["evaluation"]["checks"]


def regression(spec, reproduction, run_dirs):
    x, c = spec["regression"], Checks()
    for name in ("exp-01", "exp-02", "exp-03", "exp-04"):
        r, e = reproduction[name], x[name]
        first = r["executions"][0]
        c.add(f"regression.{name}.exit_code", e["exit_code"], first["exit_code"])
        c.add(f"regression.{name}.expected_outcomes", [e["checks"], e["checks"]],
              [first["checks_met"], first["checks_total"]])
        optional = set(e.get("optional_committed_outputs", []))
        a = r["against_committed"]
        c.add(f"regression.{name}.matches_committed", e["matches_committed"],
              not (a["byte_differences"] or a["only_in_second"]
                   or set(a["only_in_first"]) - optional))
        c.add(f"regression.{name}.runs_identical", True, r["runs_identical"])

    # exp-05: historical record preserved; version-aware current expectation.
    e, r = x["exp-05"], reproduction["exp-05"]
    hist = _committed_checks("exp-05")
    c.add("regression.exp-05.historical_record_preserved",
          [e["historical"]["checks_met"], e["historical"]["checks_total"]],
          [sum(ch["passed"] for ch in hist), len(hist)],
          note="committed Checkpoint 6A record, not regenerated")
    first, run1 = r["executions"][0], run_dirs["exp-05"][0]
    cur = e["current"]
    c.add("regression.exp-05.current_exit_code", cur["exit_code"], first["exit_code"])
    c.add("regression.exp-05.current_outcomes", [cur["checks_met"], cur["checks_total"]],
          [first["checks_met"], first["checks_total"]])
    new = load_json(run1 / "construction-evaluation.json")["checks"]
    unmet = [ch for ch in new if not ch["passed"]]
    c.add("regression.exp-05.only_intentional_difference", cur["unmet_checks"],
          [ch["check"] for ch in unmet])
    c.add("regression.exp-05.intentional_difference_values", cur["unmet_expected_observed"],
          [unmet[0]["expected"], unmet[0]["observed"]] if len(unmet) == 1 else None)
    a = r["against_committed"]
    identical = sorted(set(_files(ROOT / EXPERIMENTS["exp-05"]["committed"]))
                       - set(a["byte_differences"]) - set(a["only_in_first"]))
    c.add("regression.exp-05.byte_identical_construction_outputs",
          sorted(cur["byte_identical_outputs"]), identical)
    c.add("regression.exp-05.differing_outputs", sorted(cur["differing_outputs"]),
          sorted(a["byte_differences"]))
    cmp_new = load_json(run1 / "cross-purpose-construction-comparison.json")
    cmp_old = load_json(ROOT / EXPERIMENTS["exp-05"]["committed"]
                        / "cross-purpose-construction-comparison.json")
    d = cmp_new["dispatch"][PP]
    c.add("regression.exp-05.declared_interpreter_rejects_missing_runtime_input",
          [cur["dispatch_status"], cur["dispatch_interpreter"], cur["dispatch_records"]],
          [d["status"], d["interpreter"], d["records"]])
    from interpreters.registry import REGISTRY
    c.add("regression.exp-05.interpreter_now_implemented", cur["registry_entry_implemented"],
          REGISTRY[cur["dispatch_interpreter"]].run is not None)
    changed = sorted(p for p in cmp_old["reuse"]["mechanisms"]
                     if cmp_old["reuse"]["mechanisms"][p] != cmp_new["reuse"]["mechanisms"][p])
    c.add("regression.exp-05.mechanism_fingerprints_changed_since_6a_record",
          sorted(cur["mechanisms_changed_since_6a_record"]), changed)
    c.add("regression.exp-05.recorded_fingerprints_match_sources", [],
          [p for p, m in cmp_new["reuse"]["mechanisms"].items()
           if m.get("sha256") and m["sha256"] != sha256_of(ROOT / p)])
    c.add("regression.exp-05.runs_identical", True, r["runs_identical"])

    # exp-06.
    e, r = x["exp-06"], reproduction["exp-06"]
    first, run1 = r["executions"][0], run_dirs["exp-06"][0]
    c.add("regression.exp-06.exit_code", e["exit_code"], first["exit_code"])
    c.add("regression.exp-06.expected_outcomes", [e["checks"], e["checks"]],
          [first["checks_met"], first["checks_total"]])
    a = r["against_committed"]
    c.add("regression.exp-06.differing_outputs", sorted(e["differing_outputs"]),
          sorted(a["byte_differences"] + a["only_in_first"] + a["only_in_second"]))
    old_m = load_json(ROOT / EXPERIMENTS["exp-06"]["committed"] / "experiment-manifest.json")
    new_m = load_json(run1 / "experiment-manifest.json")
    fo, fn = _flatten(old_m), _flatten(new_m)
    differing = sorted(k for k in set(fo) | set(fn) if fo.get(k) != fn.get(k))
    allowed = set(e["manifest_fields_allowed_to_differ"]) | {
        f"reuse.groups.{g}.{p}.sha256" for g, files in new_m["reuse"]["groups"].items()
        for p in files if p in e["sources_changed_in_6c"]}
    c.add("regression.exp-06.manifest_differences_are_legitimate", [],
          [k for k in differing if k not in allowed], differing_fields=differing)
    c.add("regression.exp-06.recorded_fingerprints_match_sources", [],
          [p for g in new_m["reuse"]["groups"].values() for p, v in g.items()
           if v["sha256"] != sha256_of(ROOT / p)])
    c.add("regression.exp-06.committed_manifest_generated_before_6b_commit",
          [e["committed_manifest_git_commit"], True],
          [old_m["construction_implementation"]["git_commit"],
           old_m["construction_implementation"]["construction_sources_modified_since_commit"]])
    c.add("regression.exp-06.runs_identical", True, r["runs_identical"])

    lines = [json.loads(line) for line in (ROOT / MAIN_EVENTS).read_text().splitlines()
             if line.strip()]
    keys = {(ev["source_id"], ev["process_definition_key"], ev["process_execution_id"])
            for ev in lines}
    c.add("regression.exp-06.execution_count_from_raw_fixture",
          [e["lines_in_main_fixture"], e["distinct_event_payloads"],
           e["execution_count_from_raw_fixture"]],
          [len(lines), len({json.dumps(ev, sort_keys=True) for ev in lines}), len(keys)])
    spec_text = (ROOT / EXPERIMENTS["exp-06"]["spec"]).read_text()
    c.add("regression.exp-06.count_correction_disclosed",
          [e["correction_note_present_in_spec"], e["original_specified_execution_count"]],
          ["Corrected from 9 after the first run" in spec_text,
           int(re.search(r"Corrected from (\d+)", spec_text).group(1))])
    history = default_store().history(EXPERIMENTS["exp-06"]["spec"])
    return {"checks": c.items,
            "exp06_count_correction": {
                "raw_fixture_executions": sorted("/".join(k) for k in keys),
                "spec_commits": history,
                "note": "The original expectation of 9 executions was corrected to 8 before the "
                        "6B commit; the correction and its reason are recorded in the "
                        "specification. The original value was never committed, so the first "
                        "execution's failure is documented only by that note."}}


def additional_anchor_regression(spec, rerun_result):
    """The Checkpoint 5 additional-anchor record against a fresh rerun: identical except the
    recorded fingerprints of mechanisms extended since, which must match the sources."""
    x, c = spec["regression"]["additional_anchor"], Checks()
    old = _flatten(load_json(ROOT / "output/evaluation/additional-anchor/additional-anchor-result.json"))
    new = _flatten(load_json(rerun_result))
    differing = sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))
    prefix = "reused_unchanged.mechanisms."
    c.add("regression.additional_anchor.only_extended_mechanism_fingerprints_differ",
          sorted(prefix + f for f in x["fingerprints_allowed_to_differ"]), differing)
    c.add("regression.additional_anchor.recorded_fingerprints_match_sources", [],
          [k for k in new if k.startswith(prefix) and new[k] != sha256_of(ROOT / k[len(prefix):])])
    return c.items


# --- 8. Cross-purpose construction ---------------------------------------------------------

def construction(spec, exp05_dir, exp01_dir):
    x, c = spec["construction"], Checks()
    exp05 = load_yaml(EXPERIMENTS["exp-05"]["spec"])
    built = constructions(exp05_dir)
    rows = {}
    for name in (SE, PP):
        e, b = x[name], built[name]
        scope, skeleton = b["scope"], b["skeleton"]
        settings = exp05["constructions"][name]
        profile, rules = load_yaml(settings["purpose_profile"]), load_yaml(settings["traversal_rules"])
        anchor = skeleton["anchor"]["ea_reference"]["concept_id"]
        anchor_el = next(el for el in scope["elements"] if el["id"] == anchor)
        attributes = {a["name"]: a.get("kind", "unspecified")
                      for s in skeleton["attribute_schemas"] for a in s["attributes"]}
        types = sorted({r["type"] for r in skeleton["operational_requirements"]})
        corresponds = [t["corresponds_to"] for t in profile["operational_types"]]
        row = {
            "organisational_concern": settings["organisational_concern"],
            "profile": [skeleton["purpose_profile"]["id"], skeleton["purpose_profile"]["version"]],
            "anchor": {"id": anchor, "type": anchor_el["type"], "name": anchor_el["name"]},
            "scope": {"elements": len(scope["elements"]),
                      "relationships": len(scope["relationships"])},
            "relationship_types": sorted({r["type"] for r in scope["relationships"]}),
            "traversal_rules": [r["id"] for r in rules["rules"]],
            "contexts": sorted(skeleton["architectural_context"]),
            "operational_type": types[0] if len(types) == 1 else types,
            "applicability": corresponds[0] if len(corresponds) == 1 else corresponds,
            "requirement_targets": sorted(r["ea_reference"]["concept_id"]
                                          for r in skeleton["operational_requirements"]),
            "attributes": attributes,
            "information_gaps": len(skeleton["information_gaps"]),
            "interpreter": skeleton["behavior"]["interpreter"],
        }
        rows[name] = row | {"gap_kinds": [g["kind"] for g in skeleton["information_gaps"]],
                            "analytical_interpretation": skeleton["behavior"]["interpretation"],
                            "behavior_limitations": skeleton["behavior"].get("limitations", [])}
        for key in e:
            c.add(f"construction.{name}.{key}", e[key], row[key])
        c.add(f"construction.{name}.provenance", True,
              skeleton["source"]["model_sha256"] == spec["model"]["sha256"]
              and scope["source"]["sha256"] == spec["model"]["sha256"]
              and skeleton["purpose_profile"]["sha256"] == sha256_of(ROOT / settings["purpose_profile"])
              and skeleton["source"]["traversal_rules_sha256"] == sha256_of(ROOT / settings["traversal_rules"])
              and scope["selection"]["rule_set_sha256"] == sha256_of(ROOT / settings["traversal_rules"]))
        c.add(f"construction.{name}.profile_anchor_type_matches", profile["anchor"]["ea_type"],
              anchor_el["type"])

    # Shared elements: different representational responsibilities.
    exposure_targets = {r["target_ea_id"] for r in load_json(
        Path(exp01_dir) / "reference-interpretations.json")["interpretations"]
        if r["type"] == "potentially_exposed"}
    shared = {}
    for ea, e in x["shared_elements"].items():
        observed = {"name": None}
        for name, key in ((SE, "service_exposure"), (PP, "process_performance")):
            sk = built[name]["skeleton"]
            context = next(((ctx, item["relationship_id"])
                            for ctx, items in sk["architectural_context"].items()
                            for item in items if item["element_id"] == ea), (None, None))
            req = next((r["type"] for r in sk["operational_requirements"]
                        if r["ea_reference"]["concept_id"] == ea), False)
            entry = {"context": context[0], "relationship": context[1],
                     "operational_requirement": req}
            if name == SE:
                entry["exposure_target_in_exp01_reference"] = ea in exposure_targets
            observed[key] = entry
            observed["name"] = next(el["name"] for el in built[name]["scope"]["elements"]
                                    if el["id"] == ea)
        shared[ea] = observed
        c.add(f"construction.shared_element.{ea}", e, observed)
    both = all(any(el["id"] == "id-46608" for el in built[n]["scope"]["elements"])
               for n in (SE, PP))
    c.add("construction.handle_claim_in_both_scopes", x["id-46608_in_both_scopes"], both)
    c.add("construction.model_unchanged", x["model_unchanged"],
          sha256_of(ROOT / spec["model"]["file"]) == spec["model"]["sha256"])
    return {"checks": c.items, "rows": rows, "shared_elements": shared,
            "note": "Purpose and anchor change together; the comparison shows systematic "
                    "construction under two distinct purpose configurations, not the "
                    "isolated effect of purpose."}


# --- 9. Operationalisation paths --------------------------------------------------------

RESPONSIBILITIES = [
    # responsibility, service exposure implementation, process performance implementation, shared files
    ("Loading and validating construction artefacts", "runtime.orchestration.load_construction",
     "runtime.orchestration.load_construction", ["runtime/orchestration.py", "runtime/validator.py"]),
    ("Binding configuration and validation", "runtime.binding + runtime.validator.BindingValidator",
     "runtime.lifecycle.LifecycleValidator (reuses check_same_model, REVIEWED_STATUSES)",
     ["runtime/validator.py"]),
    ("Operational identity resolution", "single bound identity (runtime.validator.BindingValidator)",
     "runtime.identity.resolve_identity via LifecycleValidator", []),
    ("Observation validation", "BindingValidator.validate_event", "LifecycleValidator.validate_event", []),
    ("Evidence registration", "runtime.evidence.EvidenceStore", "runtime.evidence.EvidenceStore",
     ["runtime/evidence.py"]),
    ("Duplicate and conflict assessment", "EvidenceStore; runtime.state contradictions",
     "EvidenceStore; runtime.evidence_assessment.assess_evidence", ["runtime/evidence.py"]),
    ("Temporal availability", "runtime.state (bitemporal known_since)",
     "runtime.evidence_assessment.is_known", []),
    ("Runtime representation construction", "ServiceInstanceRegistry + StateHistory",
     "runtime.process_execution.establish_executions", []),
    ("Interpreter selection", "interpreters.registry.dispatch", "interpreters.registry.dispatch",
     ["interpreters/registry.py"]),
    ("Traceable interpretation generation", "interpreters.service_health",
     "interpreters.process_performance + performance_policy", []),
    ("Operationalisation assessment", "runtime.operationalisation (ServiceInstanceAssessor)",
     "runtime.operationalisation (ProcessExecutionAssessor)", ["runtime/operationalisation.py"]),
]


def probe_invocations():
    out = {}
    for purpose in (SE, PP):
        p = _run([sys.executable, "-m", "evaluation.invocation_probe", purpose], timeout=600)
        if p.returncode != 0:
            raise RuntimeError(f"invocation probe {purpose} failed: {p.stderr}")
        out[purpose] = json.loads(p.stdout)
    return out


def operationalisation_paths(spec, built, exp01_dir, invocations):
    from interpreters.performance_policy import load_policy
    from runtime.operationalisation import ASSESSORS
    from runtime.orchestration import UnsupportedRuntimeError, operationalise, runtime_class
    x, c = spec["operationalisation_paths"], Checks()
    policy = load_policy(ROOT / POLICY)
    se, pp = built[SE], built[PP]
    se_rt = operationalise(se["scope"], se["skeleton"], HEALTH_BINDING, read_events(HEALTH_EVENTS))
    _, se_run = interpret(se, se_rt, HEALTH_AS_OF, None)
    exp01 = load_json(Path(exp01_dir) / "reference-interpretations.json")["interpretations"]
    c.add("operationalisation_paths.service_exposure_reproduces_exp01_reference",
          x["service_exposure_reproduces_exp01_reference_interpretations"],
          records(se_run) == exp01)
    pp_rt = operationalise_pp(pp, read_events(MAIN_EVENTS))
    _, pp_run = interpret(pp, pp_rt, spec["process_performance"]["as_of"], policy)
    for name, rt, run, sk in ((SE, se_rt, se_run, se["skeleton"]), (PP, pp_rt, pp_run, pp["skeleton"])):
        c.add(f"operationalisation_paths.{name}.dispatch", x["dispatch"][name],
              {"interpreter": run["interpreter"], "status": run["status"]})
        types = sorted({r["type"] for r in sk["operational_requirements"]})
        c.add(f"operationalisation_paths.{name}.purpose_specific_classes",
              x["purpose_specific_classes"][name],
              {"validator": type(rt.validator).__name__, "runtime": type(rt).__name__,
               "assessor": ASSESSORS[types[0]].__name__})
    c.add("operationalisation_paths.shared_evidence_store_class",
          [x["shared_classes"]["store"]] * 2,
          [type(se_rt.store).__name__, type(pp_rt.store).__name__])
    c.add("operationalisation_paths.same_store_implementation", True,
          type(se_rt.store) is type(pp_rt.store))
    mixed = copy.deepcopy(pp["skeleton"])
    mixed["operational_requirements"].append(copy.deepcopy(se["skeleton"]["operational_requirements"][0]))
    try:
        runtime_class(mixed)
        refused = False
    except UnsupportedRuntimeError:
        refused = True
    c.add("operationalisation_paths.multiple_entity_types_refused", x["multiple_entity_types_refused"],
          refused)
    not_using = sorted(f for f in x["feedback_runners_not_using_shared_orchestration"]
                       if "runtime.orchestration" not in (ROOT / f).read_text())
    c.add("operationalisation_paths.feedback_pipeline_keeps_previous_path",
          sorted(x["feedback_runners_not_using_shared_orchestration"]), not_using)
    shared_files = sorted(set(invocations[SE]) & set(invocations[PP]))
    table = []
    for responsibility, se_impl, pp_impl, files in RESPONSIBILITIES:
        observed_shared = [f for f in files if f in shared_files]
        table.append({"responsibility": responsibility, "service_exposure": se_impl,
                      "process_performance": pp_impl,
                      "shared_implementation_files": observed_shared,
                      "classification": ("shared implementation" if observed_shared
                                         else "conceptually equivalent, purpose-specific "
                                              "implementation")})
        c.add(f"operationalisation_paths.responsibility.{responsibility}", sorted(files),
              sorted(observed_shared))
    return {"checks": c.items, "responsibilities": table,
            "files_executed": invocations, "files_executed_by_both": shared_files,
            "limitation": "One operational entity type per skeleton (multiple instances of it "
                          "are supported). The corrective feedback pipeline (exp-02 to exp-04) "
                          "keeps its previous execution path."}


# --- 10. Process performance results ------------------------------------------------------

def independent_performance(events_path, binding_path, policy_path, as_of):
    """Durations, means and exceedances recomputed from the raw fixture and the raw
    policy and binding YAML, without the runtime, the store or the interpreter."""
    lines = [json.loads(line) for line in (ROOT / events_path).read_text().splitlines()
             if line.strip()]
    unique = {json.dumps(e, sort_keys=True): e for e in lines}.values()
    binding, policy = load_yaml(binding_path), load_yaml(policy_path)
    mapping = {m["source_value"]: m["target_ea_id"] for m in binding["identity_mappings"]}
    limit = _dt(as_of)
    execs = {}
    for e in unique:
        if known_at(e) > limit or e["source_id"] != binding["source"]["id"]:
            continue
        key = (e["process_definition_key"], e["process_execution_id"])
        x = execs.setdefault(key, {"ea": mapping[e["process_definition_key"]],
                                   "starts": set(), "completions": set()})
        x["starts" if e["event_type"] == "process_started" else "completions"].add(e["event_time"])
    thresholds = {t["ea_id"]: (t["threshold_seconds"], "process_specific")
                  for t in policy.get("process_thresholds") or ()}
    out = []
    for (key, exe), x in sorted(execs.items()):
        duration, lifecycle = None, "other"
        if len(x["starts"]) == 1 and len(x["completions"]) == 1:
            d = (_dt(next(iter(x["completions"]))) - _dt(next(iter(x["starts"])))).total_seconds()
            if d >= 0:
                duration, lifecycle = d, "complete"
        elif len(x["starts"]) == 1 and not x["completions"]:
            lifecycle = "incomplete"
        out.append([key, exe, x["ea"], duration, lifecycle])
    summaries = {}
    for ea in sorted(set(mapping.values())):
        durations = [r[3] for r in out if r[2] == ea and r[3] is not None]
        seconds, source = thresholds.get(ea, (policy.get("default_threshold_seconds"), "default"))
        over = [d for d in durations if d > seconds]
        summaries[ea] = [len(durations), sum(r[2] == ea and r[4] == "incomplete" for r in out),
                         float(sum(Fraction(d) for d in durations) / len(durations))
                         if durations else None,
                         seconds, source, len(over) if durations else None, len(durations)]
    return out, summaries


def process_performance(spec, built):
    from interpreters.performance_policy import load_policy
    x, c = spec["process_performance"], Checks()
    policy = load_policy(ROOT / POLICY)
    pp = built[PP]
    rt = operationalise_pp(pp, read_events(MAIN_EVENTS))
    rep, run = interpret(pp, rt, x["as_of"], policy)
    execs, raw_summaries = independent_performance(MAIN_EVENTS, LIFECYCLE_BINDING, POLICY, x["as_of"])
    c.add("process_performance.independent.executions", sorted(x["executions"]), sorted(execs))
    c.add("process_performance.independent.summaries", x["summaries"], raw_summaries)
    runtime_execs = sorted([e["execution_key"]["process_definition_key"],
                            e["execution_key"]["process_execution_id"],
                            e["ea_reference"]["concept_id"],
                            e["derived_attributes"]["duration_seconds"]["value"],
                            e["lifecycle_assessment"]["status"]] for e in rep["process_executions"])
    c.add("process_performance.runtime.executions", sorted(x["executions"]), runtime_execs)
    s = summaries_of(run)
    runtime_summaries = {ea: [v["executions"]["complete"], v["executions"]["running_or_incomplete"],
                              v["duration"]["mean_seconds"], v["threshold"]["threshold_seconds"],
                              v["threshold"]["source"], v["exceedance"]["count"],
                              v["exceedance"]["denominator"]] for ea, v in s.items()}
    c.add("process_performance.runtime.summaries", x["summaries"], runtime_summaries)
    f = {(r["execution_key"]["process_definition_key"], r["execution_key"]["process_execution_id"]): r
         for r in findings_of(run)}
    at = f[tuple(x["at_threshold_not_exceeding"])]
    c.add("process_performance.equality_at_threshold_is_not_exceedance", [3600, 3600, False],
          [at["duration_seconds"], at["threshold"]["threshold_seconds"], at["exceeds_threshold"]])
    nd = s[x["no_data_process"]["id"]]
    c.add("process_performance.no_data_handling",
          [x["no_data_process"]["coverage"], x["no_data_process"]["duration"], None, 0],
          [nd["evidence_coverage"]["status"], nd["duration"]["status"], nd["duration"]["mean_seconds"],
           nd["exceedance"]["denominator"]])
    inc = s[INVESTIGATE]
    c.add("process_performance.incomplete_excluded_from_statistics",
          [["incomplete"], False],
          [[e["lifecycle_status"] for e in inc["excluded_executions"]],
           any(e["execution_id"] in inc["duration"]["contributing_execution_ids"]
               for e in inc["excluded_executions"])])
    return {"checks": c.items, "as_of": x["as_of"], "policy": policy.reference(),
            "independent_executions": execs, "independent_summaries": raw_summaries,
            "runtime_summaries": runtime_summaries,
            "terminology": "'running' is reported as an incomplete observed lifecycle: a start is "
                           "observed and no completion is known at as_of. It does not establish "
                           "that the execution is still physically active. 'no_observed_executions' "
                           "is an absence of evidence, not evidence that no execution occurred."}


# --- 11. Policy variation -------------------------------------------------------------------

def _analytical_summary(s):
    s = {k: v for k, v in s.items() if k not in ("id", "contributing_finding_ids")}
    s["threshold"] = {k: v for k, v in s["threshold"].items() if not k.startswith("policy_")}
    return s


def policy_variation(spec, built):
    from interpreters.performance_policy import parse_policy
    x, c = spec["policy_variation"], Checks()
    pp = built[PP]
    as_of = spec["process_performance"]["as_of"]
    base = load_yaml(x["base_policy"])
    rt = operationalise_pp(pp, read_events(MAIN_EVENTS))
    results = {}
    for label, cond in x["conditions"].items():
        raw = copy.deepcopy(base)
        raw["id"] = f"{base['id']}-variation-{label}"
        raw["process_thresholds"] = [t for t in raw.get("process_thresholds") or ()
                                     if t["ea_id"] != x["varied_process"]] + [
            {"ea_id": x["varied_process"], "threshold_seconds": cond["investigate_threshold"]}]
        policy = parse_policy(raw, f"policy variation {label}")
        rep, run = interpret(pp, rt, as_of, policy)
        results[label] = {"policy": policy, "raw": raw, "executions": rep["process_executions"],
                          "findings": findings_of(run), "summaries": summaries_of(run)}
    first = next(iter(results.values()))
    out = {}
    for label, r in results.items():
        cond = x["conditions"][label]
        inv = r["summaries"][x["varied_process"]]
        inv_findings = [f for f in r["findings"] if f["process_ea_id"] == x["varied_process"]]
        out[label] = {"policy_id": r["policy"].id, "policy_fingerprint": r["policy"].fingerprint,
                      "investigate_threshold_seconds": cond["investigate_threshold"],
                      "investigate_durations": sorted(f["duration_seconds"] for f in inv_findings),
                      "exceeding": inv["exceedance"]["count"],
                      "denominator": inv["exceedance"]["denominator"],
                      "proportion": inv["exceedance"].get("proportion_fraction"),
                      "mean_seconds": inv["duration"]["mean_seconds"],
                      "exceeding_execution_ids": inv["exceedance"]["exceeding_execution_ids"],
                      "other_processes": {ea: s["exceedance"].get("proportion_fraction")
                                          for ea, s in r["summaries"].items()
                                          if ea != x["varied_process"]}}
        c.add(f"policy_variation.{label}.exceedances", [cond["exceeding"], cond["denominator"]],
              [inv["exceedance"]["count"], inv["exceedance"]["denominator"]])
        c.add(f"policy_variation.{label}.mean_unchanged", x["investigate_mean_seconds"],
              inv["duration"]["mean_seconds"])
        c.add(f"policy_variation.{label}.durations_unchanged", sorted(x["investigate_durations"]),
              out[label]["investigate_durations"])
        c.add(f"policy_variation.{label}.executions_identical", True,
              r["executions"] == first["executions"])
        c.add(f"policy_variation.{label}.supporting_evidence_unchanged", True,
              [f["supporting_evidence"] for f in r["findings"]]
              == [f["supporting_evidence"] for f in first["findings"]])
        c.add(f"policy_variation.{label}.other_processes_unchanged", x["other_processes_unchanged"],
              out[label]["other_processes"])
        c.add(f"policy_variation.{label}.other_summaries_analytically_identical", True,
              all(_analytical_summary(s) == _analytical_summary(first["summaries"][ea])
                  for ea, s in r["summaries"].items() if ea != x["varied_process"]))
        c.add(f"policy_variation.{label}.policy_provenance_recorded", r["policy"].fingerprint,
              inv["threshold"]["policy_fingerprint"])
    c.add("policy_variation.policy_fingerprints_distinct", len(results),
          len({r["policy"].fingerprint for r in results.values()}))
    return {"checks": c.items, "as_of": as_of, "base_policy": x["base_policy"],
            "base_policy_sha256": sha256_of(ROOT / x["base_policy"]),
            "varied_process": x["varied_process"], "conditions": out,
            "held_constant": ["EA model", "purpose profile", "anchor", "traversal rules",
                              "DTO skeleton", "lifecycle binding", "lifecycle observations",
                              "ProcessExecution representations", "assessment time",
                              "default threshold and the Validate threshold"],
            "note": "The variation uses a process-specific override for Investigate, so the "
                    "default threshold and the other processes are unaffected. Under B the "
                    "threshold value equals the base default, but its source becomes "
                    "process_specific. Thresholds are illustrative, not organisational standards."}


# --- 12. Operationalisation assessment -----------------------------------------------------

def _assess(skeleton, runtime, representation, as_of, binding_path=None, error=None):
    from runtime.operationalisation import assess_operationalisation
    reference = None
    if binding_path:
        reference = {"file": Path(binding_path).name, "sha256": sha256_of(ROOT / binding_path),
                     "validation": "invalid" if error else "valid"}
    return assess_operationalisation(skeleton, runtime, representation, as_of,
                                     binding_error=error, binding_reference=reference)


def _assessment_view(a):
    gaps = {g["requirement"]["id"]: g["assessment"] for g in a["information_gap_assessments"]}
    coverage = {r["requirement"]["operational_requirement"]["ea_reference"]["concept_id"]:
                r["assessment"] for r in a["operational_requirement_coverage"]}
    return gaps, coverage


def requirement_counts(a):
    from runtime.operationalisation import EVIDENCE_INSUFFICIENT, EVIDENCE_OBSERVED, NO_EVIDENCE, \
        UNRESOLVED_ASSESSMENTS
    every = a["information_gap_assessments"] + a["operational_requirement_coverage"]
    return {"original_construction_gaps": len(a["information_gap_assessments"]),
            "additional_operational_coverage_criteria": len(a["operational_requirement_coverage"]),
            "total_assessed_records": len(every),
            "records_with_validated_binding": sum(r["binding"]["validated"] for r in every),
            "records_with_relevant_observed_evidence": sum(r["assessment"] == EVIDENCE_OBSERVED
                                                           for r in every),
            "records_with_insufficient_evidence": sum(r["assessment"] == EVIDENCE_INSUFFICIENT
                                                      for r in every),
            "records_configured_without_evidence": sum(r["assessment"] == NO_EVIDENCE for r in every),
            "records_unresolved": sum(r["assessment"] in UNRESOLVED_ASSESSMENTS for r in every)}


def operationalisation_assessment(spec, built):
    from interpreters.performance_policy import load_policy
    from runtime.orchestration import operationalise
    from runtime.validator import BindingValidationError
    x, c = spec["operationalisation_assessment"], Checks()
    policy = load_policy(ROOT / POLICY)
    pp, se = built[PP], built[SE]
    skeleton = pp["skeleton"]
    main_as_of = spec["process_performance"]["as_of"]
    neg = [e for e in read_events(NEG_EVENTS)
           if e["event_id"] in {f"nc-00{i}" for i in range(1, 9)}]
    lifecycle_scenarios = {
        "valid-binding-no-observations": ([], main_as_of),
        "start-only": (read_events(MAIN_EVENTS), "2026-10-30T08:35:00Z"),
        "correlated-lifecycle": (read_events(MAIN_EVENTS), main_as_of),
        "completion-without-start": (read_events(TEMPORAL_EVENTS), "2026-10-31T10:45:00Z"),
        "conflicting-lifecycle": (neg, "2026-11-01T18:00:00Z"),
    }
    results = {}
    for label, (events, as_of) in lifecycle_scenarios.items():
        rt = operationalise_pp(pp, events)
        rep, run = interpret(pp, rt, as_of, policy)
        results[label] = {"as_of": as_of, "events": len(events),
                          "assessment": _assess(skeleton, rt, rep, as_of, LIFECYCLE_BINDING),
                          "interpretation": {"status": run["status"],
                                             "investigate": summaries_of(run)[INVESTIGATE]}}
    try:
        operationalise(pp["scope"], skeleton, ROOT / INVALID_BINDING, read_events(MAIN_EVENTS))
        error, performed = None, True
    except BindingValidationError as e:
        error, performed = str(e), False
    results["invalid-binding"] = {"as_of": main_as_of,
                                  "assessment": _assess(skeleton, None, None, main_as_of,
                                                        INVALID_BINDING, error),
                                  "interpretation": "performed" if performed else "not_performed",
                                  "binding_error": error}
    results["no-binding"] = {"as_of": main_as_of,
                             "assessment": _assess(skeleton, None, None, main_as_of),
                             "interpretation": "not_performed"}
    results["mapped-process-without-observations"] = {
        "as_of": main_as_of, "assessment": results["correlated-lifecycle"]["assessment"],
        "note": "Notify Additional Stakeholders within the main scenario."}
    se_rt = operationalise(se["scope"], se["skeleton"], HEALTH_BINDING, read_events(HEALTH_EVENTS))
    se_rep, se_run = interpret(se, se_rt, HEALTH_AS_OF, None)
    results["service-health-monitoring"] = {
        "as_of": HEALTH_AS_OF,
        "assessment": _assess(se["skeleton"], se_rt, se_rep, HEALTH_AS_OF, HEALTH_BINDING),
        "interpretation": {"status": se_run["status"]}}

    for label, e in x["scenarios"].items():
        r = results[label]
        gaps, coverage = _assessment_view(r["assessment"])
        for part, observed in (("gaps", gaps), ("coverage", coverage)):
            expected = e[part]
            if isinstance(expected, str):
                state = expected.removeprefix("all_")
                c.add(f"operationalisation_assessment.{label}.{part}", {state},
                      set(observed.values()))
            else:
                c.add(f"operationalisation_assessment.{label}.{part}", expected,
                      {k: observed.get(k) for k in expected})
        if "interpretation" in e:
            want, got = e["interpretation"], r["interpretation"]
            if isinstance(want, str):
                c.add(f"operationalisation_assessment.{label}.interpretation", want, got)
            else:
                obs = {"status": got["status"]}
                if "investigate" in want:
                    inv = got["investigate"]
                    obs["investigate"] = [inv["executions"]["known"], inv["duration"]["mean_seconds"]]
                if "investigate_disputed" in want:
                    obs["investigate_disputed"] = got["investigate"]["executions"]["disputed"]
                c.add(f"operationalisation_assessment.{label}.interpretation", want, obs)
        if "derived_values_established" in e:
            cov = {row["requirement"]["operational_requirement"]["ea_reference"]["concept_id"]:
                   {k: v["values_established"] for k, v in
                    row["evidence"]["derived_attributes"].items()}
                   for row in r["assessment"]["operational_requirement_coverage"]}
            c.add(f"operationalisation_assessment.{label}.derived_values",
                  e["derived_values_established"], {k: cov[k] for k in e["derived_values_established"]})
        if "binding_error_contains" in e:
            c.add(f"operationalisation_assessment.{label}.binding_error", True,
                  e["binding_error_contains"] in (r["binding_error"] or ""))
        if "mapping_valid" in e:
            g = next(g for g in r["assessment"]["information_gap_assessments"]
                     if g["requirement"]["id"] == "GAP04")
            c.add(f"operationalisation_assessment.{label}.mapping_valid", e["mapping_valid"],
                  g["binding"]["configured"] and g["binding"]["validated"])
    counts = {label: requirement_counts(results[label]["assessment"])
              for label in ("correlated-lifecycle", "start-only")}
    for label, expected in x["requirement_counts"].items():
        c.add(f"operationalisation_assessment.requirement_counts.{label}", expected,
              {k: counts[label][k] for k in expected})
    targets_ok = all(
        g["requirement"] == {k: sk_gap[k] for k in g["requirement"]}
        for r in results.values()
        for g, sk_gap in zip(r["assessment"]["information_gap_assessments"],
                             (built[SE] if r["assessment"]["operational_type"] == "ServiceInstance"
                              else pp)["skeleton"]["information_gaps"]))
    c.add("operationalisation_assessment.records_reference_skeleton_gaps", True, targets_ok)
    c.add("operationalisation_assessment.skeleton_unchanged", x["skeleton_unchanged_in_every_scenario"],
          all(r["assessment"]["skeleton_unchanged"] for r in results.values())
          and content_fingerprint(skeleton) == content_fingerprint(
              load_json(ROOT / EXPERIMENTS["exp-05"]["committed"] / "process-performance-dto-skeleton.json")))
    return {"checks": c.items, "requirement_counts": counts,
            "scenarios": {k: {kk: vv for kk, vv in v.items() if kk != "interpretation"}
                          | {"interpretation_summary": _interp_summary(v.get("interpretation"))}
                          for k, v in results.items()},
            "count_explanation": (
                "The skeleton records 9 construction information gaps. The assessment adds one "
                "coverage record per ProcessExecution requirement (5), so 14 records are assessed. "
                "Checkpoint 6B's '12 backed by evidence' are 8 gaps plus 4 coverage records; the "
                "coverage records are additional assessment criteria, not resolved construction "
                "gaps, and no gap is closed in the skeleton.")}


def _interp_summary(i):
    if not isinstance(i, dict):
        return i
    out = {"status": i["status"]}
    if "investigate" in i:
        inv = i["investigate"]
        out["investigate"] = {"executions": inv["executions"], "duration": inv["duration"]["status"],
                              "mean_seconds": inv["duration"]["mean_seconds"],
                              "coverage": inv["evidence_coverage"]["status"]}
    return out


# --- 13. Semantic traceability ---------------------------------------------------------------

def _finding_id(record):
    body = {k: v for k, v in record.items() if k != "id"}
    return f"finding:{content_fingerprint(body)[:16]}"


def _summary_id(record):
    body = {k: v for k, v in record.items() if k != "id"}
    return f"summary:{content_fingerprint(body)[:16]}"


def provenance_checks(skeleton, executions, findings, summaries, as_of):
    """Construction and assessment-time provenance of executions, findings and summaries."""
    fp, cid, failures = content_fingerprint(skeleton), skeleton.get("construction_id"), []
    by_id = {e["id"]: e for e in executions}
    for e in executions:
        if e["as_of"] != as_of or e["construction"] != {"construction_id": cid,
                                                         "skeleton_fingerprint": fp}:
            failures.append(f"{e['id']}: construction or assessment time")
    for r in list(findings) + list(summaries):
        if r["as_of"] != as_of or r["construction"] != {"construction_id": cid,
                                                         "skeleton_fingerprint": fp}:
            failures.append(f"{r['id']}: construction or assessment time")
    for f in findings:
        e = by_id.get(f["execution_id"])
        if e is None or e["as_of"] != f["as_of"]:
            failures.append(f"{f['id']}: execution established at another time")
    return failures


def _reseal(findings, summaries, changed_finding_ids):
    """Recompute finding ids for changed findings and propagate them into summaries;
    recompute every summary id."""
    renamed = {}
    for f in findings:
        if f["id"] in changed_finding_ids:
            new = _finding_id(f)
            renamed[f["id"]], f["id"] = new, new
    for s in summaries.values():
        s["contributing_finding_ids"] = [renamed.get(i, i) for i in s["contributing_finding_ids"]]
        s["id"] = _summary_id(s)


def pp_traceability(spec, built):
    import run_process_performance_experiment as exp06
    from interpreters.performance_policy import load_policy
    from interpreters.process_performance import ExecutionPerformanceFinding, \
        InterpretationError, ProcessPerformanceSummary, interpret_performance
    x, c = spec["traceability"]["process_performance"], Checks()
    policy = load_policy(ROOT / POLICY)
    pp = built[PP]
    as_of = spec["process_performance"]["as_of"]
    rt = operationalise_pp(pp, read_events(MAIN_EVENTS))
    rep, run = interpret(pp, rt, as_of, policy)
    executions = rep["process_executions"]
    construction = {"scope": pp["scope"], "skeleton": pp["skeleton"]}
    base = exp06.trace(construction, rt, executions, run, policy)
    c.add("traceability.process_performance.semantic_checks",
          [x["exp06_semantic_checks"], x["exp06_semantic_failures"]],
          [base["semantic_checks"]["checked"], len(base["semantic_checks"]["failed"])])
    findings, summaries = findings_of(run), summaries_of(run)
    prov = provenance_checks(pp["skeleton"], executions, findings, summaries.values(), as_of)
    c.add("traceability.process_performance.provenance", x["provenance_checks_all_pass"], not prov)

    by_key = {(f["execution_key"]["process_definition_key"],
               f["execution_key"]["process_execution_id"]): f for f in findings}
    exe_by_key = {(e["execution_key"]["process_definition_key"],
                   e["execution_key"]["process_execution_id"]): e for e in executions}
    se_fp = content_fingerprint(built[SE]["skeleton"])
    other_time = "2026-10-30T12:00:00Z"

    def forge(name):
        ex, fs, ss = copy.deepcopy(executions), copy.deepcopy(findings), copy.deepcopy(summaries)
        ek = {(e["execution_key"]["process_definition_key"], e["execution_key"]["process_execution_id"]): e
              for e in ex}
        fk = {(f["execution_key"]["process_definition_key"], f["execution_key"]["process_execution_id"]): f
              for f in fs}
        interpreter_input, change = None, None
        if name == "start-evidence-of-another-execution":
            f = fk[("investigate", "execution-003")]
            other = by_key[("investigate", "execution-001")]["supporting_evidence"]["started_at"]
            f["supporting_evidence"]["started_at"] = list(other)
            _reseal(fs, ss, {f["id"]})
            change = f"Investigate execution-003 finding cites {other} (start of execution-001)"
        elif name == "completion-evidence-of-another-process":
            f = fk[("investigate", "execution-001")]
            other = by_key[("validate", "execution-001")]["supporting_evidence"]["completed_at"]
            f["supporting_evidence"]["completed_at"] = list(other)
            _reseal(fs, ss, {f["id"]})
            change = f"Investigate execution-001 finding cites {other} (completion of Validate)"
        elif name == "duration-inconsistent-with-timestamps":
            e, f = ek[("investigate", "execution-002")], fk[("investigate", "execution-002")]
            e["derived_attributes"]["duration_seconds"]["value"] = 3000.0
            f["duration_seconds"] = 3000.0
            f["execution_fingerprint"] = content_fingerprint(e)
            s = ss[INVESTIGATE]
            durations = [g["duration_seconds"] for g in fs if g["process_ea_id"] == INVESTIGATE]
            s["duration"].update(mean_seconds=sum(durations) / len(durations),
                                 min_seconds=min(durations), max_seconds=max(durations))
            _reseal(fs, ss, {f["id"]})
            interpreter_input = (ex, as_of)
            change = "Investigate execution-002 duration 3600 -> 3000 in execution, finding and mean"
        elif name == "threshold-inconsistent-with-policy":
            f = fk[("investigate", "execution-001")]
            f["threshold"]["threshold_seconds"] = 7200.0
            _reseal(fs, ss, {f["id"]})
            change = "finding threshold 3600 -> 7200 with the same policy fingerprint"
        elif name == "aggregate-includes-incomplete-execution":
            s = ss[INVESTIGATE]
            s["duration"]["contributing_execution_ids"].append(
                exe_by_key[("investigate", "execution-004")]["id"])
            _reseal(fs, ss, set())
            change = "Investigate summary lists execution-004 (incomplete) as contributing"
        elif name == "interpretation-at-wrong-assessment-time":
            f = fk[("investigate", "execution-003")]
            f["as_of"] = other_time
            _reseal(fs, ss, {f["id"]})
            interpreter_input = (ex, other_time)
            change = f"finding as_of {as_of} -> {other_time}"
        elif name == "interpretation-of-wrong-construction":
            f = fk[("investigate", "execution-003")]
            f["construction"] = {**f["construction"], "skeleton_fingerprint": se_fp}
            _reseal(fs, ss, {f["id"]})
            other = copy.deepcopy(ex)       # the analogous runtime input, kept apart from the trace
            for e in other:
                e["construction"] = {**e["construction"], "skeleton_fingerprint": se_fp}
            interpreter_input = (other, as_of)
            change = "finding cites the service exposure skeleton fingerprint"
        return ex, fs, ss, interpreter_input, change

    controls = {}
    for name, (want_detect, want_reject) in x["negative_controls"].items():
        ex, fs, ss, interpreter_input, change = forge(name)
        forged_run = {"records": [ExecutionPerformanceFinding(**f) for f in fs]
                      + [ProcessPerformanceSummary(**s) for s in ss.values()]}
        result = exp06.trace(construction, rt, ex, forged_run, policy)
        failed = result["semantic_checks"]["failed"]
        prov_failed = provenance_checks(pp["skeleton"], ex, fs, ss.values(), as_of)
        ids_consistent = all(f["id"] == _finding_id(f) for f in fs) and \
            all(s["id"] == _summary_id(s) for s in ss.values())
        if interpreter_input is None:
            rejected = "not_an_interpreter_input"
        else:
            try:
                interpret_performance(pp["skeleton"], pp["graph"], interpreter_input[0], policy,
                                      interpreter_input[1])
                rejected = False
            except InterpretationError:
                rejected = True
        controls[name] = {"change": change, "record_identifiers_recomputed": ids_consistent,
                          "detected_by_evaluation": bool(failed or prov_failed),
                          "failed_semantic_checks": failed, "failed_provenance_checks": prov_failed,
                          "rejected_by_interpreter": rejected}
        c.add(f"traceability.process_performance.negative_control.{name}",
              [want_detect, want_reject, True],
              [bool(failed or prov_failed), rejected, ids_consistent])
    return {"checks": c.items, "semantic_checks": base["semantic_checks"],
            "provenance_failures": prov, "negative_controls": controls,
            "representative_chain": base["representative_chain"],
            "note": "Each forged control recomputes the affected record identifiers so that only "
                    "semantic consistency checks can detect it. 'rejected_by_interpreter' records "
                    "what happens when the analogous forged runtime input is supplied to the "
                    "interpreter directly; the interpreter does not recompute durations from "
                    "evidence, so an internally consistent forged duration is detected only by the "
                    "evaluation."}


def se_traceability(spec, exp04_dir):
    from evaluation.traceability import evaluate_traceability
    x, c = spec["traceability"]["service_exposure_feedback"], Checks()
    t = evaluate_traceability(exp04_dir, EXPERIMENTS["exp-04"]["spec"])
    chain = [k for k in t["checks"] if k["level"] != "reconstructability"]
    rebuilt = [k for k in t["checks"] if k["level"] == "reconstructability"]
    c.add("traceability.service_exposure_feedback.chain", True, all(k["passed"] for k in chain))
    c.add("traceability.service_exposure_feedback.reconstructability", True,
          all(k["passed"] for k in rebuilt))
    c.add("traceability.service_exposure_feedback.negative_controls",
          [sorted(x["negative_controls"]), x["negative_controls_all_detected"]],
          [sorted(t["negative_controls"]), t["negative_controls_all_detected"]])
    return {"checks": c.items, "evaluation": t}


# --- 6.3 Historical replay -------------------------------------------------------------------

def _analytical_view(executions, run):
    ex = [{k: v for k, v in e.items() if k != "evidence_known_after_as_of"} for e in executions]
    rec = [{k: v for k, v in r.items()
            if k not in ("id", "execution_fingerprint", "contributing_finding_ids")}
           for r in records(run)]
    return ex, rec


def replay(spec, built):
    from interpreters.performance_policy import load_policy
    x, c = spec["replay"], Checks()
    policy = load_policy(ROOT / POLICY)
    pp = built[PP]
    rows, differs = [], []
    for label, path in (("main", MAIN_EVENTS), ("temporal", TEMPORAL_EVENTS)):
        events = read_events(path)
        full = operationalise_pp(pp, events)
        for as_of in x[label]:
            eligible = [e for e in events if known_at(e) <= _dt(as_of)]
            then = operationalise_pp(pp, eligible)
            rep_then, run_then = interpret(pp, then, as_of, policy)
            rep_full, run_full = interpret(pp, full, as_of, policy)
            a_then = _assess(pp["skeleton"], then, rep_then, as_of, LIFECYCLE_BINDING)
            a_full = _assess(pp["skeleton"], full, rep_full, as_of, LIFECYCLE_BINDING)
            equal = (_analytical_view(rep_then["process_executions"], run_then)
                     == _analytical_view(rep_full["process_executions"], run_full)
                     and a_then == a_full)
            later = sorted({i for e in rep_full["process_executions"]
                            for i in e["evidence_known_after_as_of"]})
            ids_then = sorted(r["id"] for r in records(run_then))
            ids_full = sorted(r["id"] for r in records(run_full))
            metadata_differs = bool(later) or ids_then != ids_full
            if metadata_differs:
                differs.append(as_of)
            rows.append({"fixture": label, "as_of": as_of, "eligible_events": len(eligible),
                         "all_events": len(events), "analytical_conclusions_equal": equal,
                         "later_known_evidence_referenced": later,
                         "record_identifiers_equal": ids_then == ids_full,
                         "executions_byte_equal": rep_then["process_executions"]
                         == rep_full["process_executions"]})
            c.add(f"replay.{label}.{as_of}.analytical_conclusions_equal",
                  x["analytical_conclusions_equal"], equal)
    c.add("replay.retrospective_metadata_differs_at", sorted(x["retrospective_metadata_differs_at"]),
          sorted(differs))
    return {"checks": c.items, "replays": rows,
            "distinction": (
                "Analytical conclusions (lifecycle assessments, observed attributes, derived "
                "durations, findings, aggregates and the operationalisation assessment) at a "
                "historical as_of are identical whether only the evidence eligible then, or all "
                "evidence known later, is registered. Retrospective metadata differs: execution "
                "records list evidence_known_after_as_of (evidence the replay environment holds "
                "but did not use), which changes their content fingerprints and therefore the "
                "identifiers of findings and summaries derived from them. Byte-identical historical "
                "artefacts are not expected when the evidence snapshot has changed.")}


# --- 6. Safeguards --------------------------------------------------------------------------

def _load_historical_interpreter(commit):
    source = _historical_source(commit, "interpreters/process_performance.py")
    module_spec = importlib.util.spec_from_loader(f"process_performance_{commit[:7]}", loader=None)
    module = importlib.util.module_from_spec(module_spec)
    exec(compile(source, f"{commit[:7]}:interpreters/process_performance.py", "exec"),
         module.__dict__)
    return module


def safeguards(spec, built):
    from interpreters.performance_policy import load_policy
    from interpreters.process_performance import InterpretationError, interpret_performance
    from runtime.lifecycle import classify_identity_rejection
    x, c = spec["safeguards"], Checks()
    policy = load_policy(ROOT / POLICY)
    pp = built[PP]
    sk, graph = pp["skeleton"], pp["graph"]
    as_of = spec["process_performance"]["as_of"]
    earlier = "2026-10-30T12:00:00Z"
    old = _load_historical_interpreter(spec["baselines"]["checkpoint_6b"])
    rt = operationalise_pp(pp, read_events(MAIN_EVENTS))
    executions = rt.establish(as_of)["process_executions"]

    def inv(result):
        s = next(s for s in result[1] if s.process_ea_id == INVESTIGATE)
        return {"known": s.executions["known"], "complete": s.executions["complete"],
                "denominator": s.exceedance["denominator"], "mean": s.duration["mean_seconds"]}

    # 6.1 interpretation-time consistency
    try:
        interpret_performance(sk, graph, executions, policy, earlier)
        rejected = False
    except InterpretationError as e:
        rejected, message = True, str(e)
    try:
        old_result = inv(old.interpret_performance(sk, graph, executions, policy, earlier))
    except Exception:
        old_result = None
    correct = inv(interpret_performance(sk, graph, rt.establish(earlier)["process_executions"],
                                        policy, earlier))
    c.add("safeguards.interpretation_time.later_representation_rejected",
          x["interpretation_time"]["later_representation_rejected"], rejected)
    c.add("safeguards.interpretation_time.accepted_by_6b_interpreter",
          x["interpretation_time"]["accepted_by_6b_interpreter"], old_result is not None)
    interpretation_time = {"requested_as_of": earlier, "representation_as_of": as_of,
                           "current": {"rejected": rejected, "message": message if rejected else None},
                           "6b_interpreter_result_for_investigate": old_result,
                           "correct_result_from_representation_established_at_requested_time": correct}

    # 6.2 duplicate execution records
    doubled = executions + copy.deepcopy(executions)
    cur, pre = inv(interpret_performance(sk, graph, doubled, policy, as_of)), \
        inv(old.interpret_performance(sk, graph, doubled, policy, as_of))
    e = x["duplicate_executions"]
    c.add("safeguards.duplicate_executions.identical_count_once",
          [e["current"]["investigate_known"], e["current"]["investigate_denominator"],
           e["current"]["investigate_mean"]], [cur["known"], cur["denominator"], cur["mean"]])
    c.add("safeguards.duplicate_executions.inflated_by_6b_interpreter",
          [e["pre_6c"]["investigate_known"], e["pre_6c"]["investigate_denominator"],
           e["pre_6c"]["investigate_mean"]], [pre["known"], pre["denominator"], pre["mean"]])
    forged = copy.deepcopy(executions[0])
    forged["derived_attributes"]["duration_seconds"]["value"] = 60.0
    try:
        interpret_performance(sk, graph, executions + [forged], policy, as_of)
        conflict_rejected = False
    except InterpretationError:
        conflict_rejected = True
    try:
        old.interpret_performance(sk, graph, executions + [forged], policy, as_of)
        old_accepted = True
    except Exception:
        old_accepted = False
    c.add("safeguards.duplicate_executions.conflicting_rejected", e["conflicting_rejected"],
          conflict_rejected)
    c.add("safeguards.duplicate_executions.conflicting_accepted_by_6b_interpreter",
          e["conflicting_accepted_by_6b_interpreter"], old_accepted)

    # 6.4 identity rejection classification
    neg = operationalise_pp(pp, read_events(NEG_EVENTS), NEG_BINDING)
    classes = {r["event_id"]: classify_identity_rejection(r) for r in neg.rejected}
    c.add("safeguards.identity_classification.negative_controls", x["identity_classification"],
          classes)
    committed = load_json(ROOT / EXPERIMENTS["exp-06"]["committed"] / "negative-control-results.json")
    c.add("safeguards.identity_classification.rejection_categories_unchanged",
          {r["event_id"]: r["rejection"] for r in committed["lifecycle_and_identity"]["rejected"]},
          {r["event_id"]: r["rejection"] for r in neg.rejected})

    # 6.5 redelivery with changed ingestion metadata (documented limitation)
    events = read_events(MAIN_EVENTS)
    redelivered = dict(next(ev for ev in events if ev["event_id"] == "pe-002"),
                       ingestion_time="2026-10-30T09:50:00Z")
    rd = operationalise_pp(pp, events + [redelivered])
    rep, run = interpret(pp, rd, as_of, policy)
    exe = next(ev for ev in rep["process_executions"]
               if ev["execution_key"]["process_definition_key"] == "investigate"
               and ev["execution_key"]["process_execution_id"] == "execution-001")
    s = summaries_of(run)[INVESTIGATE]
    r = x["redelivery"]
    c.add("safeguards.redelivery.changed_metadata_treated_as_conflict",
          [r["store_conflicts"], r["investigate_execution_001_lifecycle"], r["investigate_complete"],
           r["investigate_mean_seconds"]],
          [len(rd.store.conflicts), exe["lifecycle_assessment"]["status"],
           s["executions"]["complete"], s["duration"]["mean_seconds"]])
    return {"checks": c.items, "interpretation_time": interpretation_time,
            "duplicate_executions": {"main_executions_supplied_twice": {"current": cur, "6b": pre},
                                     "conflicting_record": {"current_rejected": conflict_rejected,
                                                            "6b_accepted": old_accepted},
                                     "distinction": "Duplicate operational observations are "
                                                    "handled at registration by the evidence store; "
                                                    "this safeguard concerns runtime execution "
                                                    "records supplied directly to the interpreter."},
            "identity_classification": classes,
            "redelivery": {"redelivered_event": redelivered,
                           "lifecycle": exe["lifecycle_assessment"]["status"],
                           "investigate_summary": {"complete": s["executions"]["complete"],
                                                   "mean_seconds": s["duration"]["mean_seconds"]},
                           "limitation": (
                               "The evidence identity policy compares complete payloads, so a "
                               "redelivery of the same operational fact with changed delivery "
                               "metadata (here ingestion_time) is a conflicting payload: the "
                               "evidence identity becomes disputed and the execution loses its "
                               "duration. Distinguishing operational facts (event type, execution, "
                               "event time) from delivery metadata (ingestion time, transport) is "
                               "a possible future improvement; it was not redesigned in 6C.")}}


# --- 14. Reproducibility -------------------------------------------------------------------

ARTEFACT_TYPES = {
    "architectural scopes": r"selected-scope\.json$",
    "DTO skeletons": r"dto-skeleton\.json$",
    "evidence and evidence assessments": r"(evidence|evidence-assessment|evidence-assessments|"
                                         r"invocation-evidence|accepted-evidence|rejected-evidence)\.json$",
    "runtime execution representations": r"(process-executions|lifecycle-assessments)\.json$",
    "operationalisation assessments": r"operationalisation-assessment\.json$",
    "individual and aggregate interpretations": r"(interpretations|performance-interpretations)\.json$",
    "proposals and feedback results": r"(proposals|eligibility|feedback/.*)\.json$",
    "corrected architectural model": r"corrected-ea-model\.archimate$",
    "experiment evaluation conclusions": r"(evaluation|comparison)\.json$",
    "experiment manifests": r"experiment-manifest\.json$",
}


def reproducibility(reproduction):
    c = Checks()
    by_type = {}
    for label, pattern in ARTEFACT_TYPES.items():
        files, between, committed = 0, [], []
        for name, r in reproduction.items():
            for f in _files(ROOT / EXPERIMENTS[name]["committed"]):
                if re.search(pattern, f):
                    files += 1
                    if f in r["between_runs"]["byte_differences"]:
                        between.append(f"{name}/{f}")
                    if f in r["against_committed"]["byte_differences"]:
                        committed.append(f"{name}/{f}")
        by_type[label] = {"files": files, "identical_between_runs": not between,
                          "differing_between_runs": between,
                          "differing_from_committed_historical_record": committed}
    for name, r in reproduction.items():
        c.add(f"reproducibility.runs_identical.{name}", True, r["runs_identical"])
        constr = [f for f in r["between_runs"]["byte_differences"]
                  if re.search(r"(selected-scope|dto-skeleton)\.json$", f)]
        c.add(f"reproducibility.construction.{name}", [], constr)
    return {"checks": c.items, "by_artefact_type": by_type,
            "experiments": {n: {k: v for k, v in r.items()} for n, r in reproduction.items()},
            "legitimate_variation": [
                "Implementation provenance: the exp-06 manifest records the git commit at run time; "
                "exp-05 and exp-06 record source fingerprints of files extended since their "
                "committed record.",
                "Historical versus current experiment versions: exp-05's dispatch expectation "
                "(not_implemented in 6A, missing_runtime_input since 6B).",
                "Environment-dependent Archi verification (only when Archi is installed).",
                "Evaluation environment metadata (Python, OS, dependency versions).",
                "Retrospective evidence metadata in historical replays (evidence_known_after_as_of "
                "and the identifiers derived from it)."],
            "byte_vs_semantic": "Runs are compared byte for byte; files that differ are also "
                                "compared after parsing (JSON) or canonicalisation (XML)."}


def evaluation_repeatability(first, second):
    """The evaluation sections computed twice in-process: identical results."""
    c = Checks()
    for name in first:
        c.add(f"reproducibility.evaluation_section.{name}", True,
              json.dumps(first[name], sort_keys=True, default=str)
              == json.dumps(second[name], sort_keys=True, default=str))
    return c.items


# --- 15. Reuse and extensibility ------------------------------------------------------------

def _file_status(path, commit):
    """'unchanged', 'modified' or 'added' relative to a verified historical baseline. A path
    the baseline does not declare raises instead of being reported as added."""
    return default_store().status(commit, path, (ROOT / path).read_bytes())


RULES = {
    "reused_unchanged": lambda s: all(v == "unchanged" for v in s),
    "extended_through_configuration": lambda s: all(v == "unchanged" for v in s),
    "extended_reusable_implementation": lambda s: "modified" in s and "added" not in s,
    "newly_implemented_shared": lambda s: all(v == "added" for v in s),
    "newly_implemented_purpose_specific": lambda s: all(v == "added" for v in s),
    "not_applicable": lambda s: all(v == "unchanged" for v in s),
}


def reuse(spec, invocations):
    x, c = spec["reuse"], Checks()
    cp5, b6 = spec["baselines"]["checkpoint_5"], spec["baselines"]["checkpoint_6b"]
    components = {}
    for name, comp in x["components"].items():
        status = {f: _file_status(f, cp5) for f in comp["files"]}
        since_6b = {f: _file_status(f, b6) for f in comp["files"]}
        used = {p: sorted(set(comp["files"]) & set(invocations[p])) for p in (SE, PP)}
        components[name] = {**comp, "status_since_checkpoint_5": status,
                            "status_since_6b": since_6b,
                            "files_executed": used,
                            "configuration_sha256": {f: sha256_of(ROOT / f)
                                                     for f in comp.get("configuration", [])}}
        c.add(f"reuse.component.{name}", True, RULES[comp["classification"]](list(status.values())),
              classification=comp["classification"], status=status)
        operational = [p for p in comp["used_by"] if p in (SE, PP)]
        if operational or comp["classification"] != "not_applicable":
            observed = sorted(p for p in (SE, PP) if used[p])
            c.add(f"reuse.invocation.{name}", sorted(operational), observed)
    # Extension effort: files added or modified between Checkpoint 5 and 6B (committed).
    diff = default_store().diff(cp5, b6)
    categories = {
        "purpose specifications": r"^purpose_profiles/",
        "traversal rules": r"^traversal-rules",
        "observation contracts and bindings": r"^bindings/",
        "analytical policy configuration": r"^performance_policies/",
        "synthetic evidence fixtures": r"^synthetic-logs/",
        "reusable construction extensions": r"^(construction/|experiments/conditions\.py)",
        "reusable orchestration and dispatch": r"^(runtime/(orchestration|operationalisation|evidence)\.py|interpreters/registry\.py|interpret\.py)",
        "purpose-specific runtime logic": r"^runtime/(lifecycle|process_execution)\.py",
        "purpose-specific interpretation logic": r"^interpreters/(process_performance|performance_policy)\.py",
        "experiment specifications and runners": r"^(experiments/|run_)",
        "tests": r"^tests/",
        "documentation": r"(README|\.gitignore)",
        "committed experiment outputs": r"^output/",
    }
    effort = {k: [] for k in categories}
    for line in diff:
        status, path = line.split("\t", 1)
        cat = next((k for k, p in categories.items() if re.search(p, path)), "other")
        effort.setdefault(cat, []).append(f"{status} {path}")
    from runtime.evidence import EVIDENCE_KINDS
    from runtime.lifecycle import LIFECYCLE_CONTRACTS
    old_evidence = _historical_source(cp5, "runtime/evidence.py").decode()
    c.add("reuse.extension.lifecycle_contract_added_in_code",
          [True, True, False],
          ["process_lifecycle" in LIFECYCLE_CONTRACTS,
           ("process_monitoring", "process_lifecycle") in EVIDENCE_KINDS,
           "process_lifecycle" in old_evidence])
    c.add("reuse.extension.no_new_feedback_operation_or_semantic_rule", [],
          [line for line in diff if re.search(r"\t(feedback/|semantic_rules/|proposal_policies/)", line)])
    return {"checks": c.items, "baseline_commit": cp5, "components": components,
            "extension_effort": {k: v for k, v in effort.items() if v},
            "note": "Classification uses source comparison with the Checkpoint 5 commit and the "
                    "files actually executed on each purpose's construction-to-assessment path "
                    "(evaluation/invocation_probe.py). File counts describe the extension; they "
                    "are not a measure of reuse effectiveness."}


# --- 16. Requirements and claims --------------------------------------------------------------

RANK = {"failed": 0, "not_demonstrated": 1, "not_evaluated": 1, "partially_demonstrated": 2,
        "demonstrated_within_evaluated_scope": 3}
HISTORICAL, UNAVAILABLE = "historical", "unavailable"


def _evidence(ref, checks, cp5_scenarios, tests):
    if "check" in ref:
        k = checks.get(ref["check"])
        return {"type": "check", "reference": ref["check"], "freshness": "fresh",
                "status": "missing" if k is None else PASSED if k["passed"] else FAILED}
    if "checks_prefix" in ref:
        ks = [k for i, k in checks.items() if i.startswith(ref["checks_prefix"])]
        return {"type": "checks", "reference": ref["checks_prefix"] + "*", "freshness": "fresh",
                "count": len(ks),
                "status": "missing" if not ks else PASSED if all(k["passed"] for k in ks) else FAILED}
    if "cp5_scenario" in ref:
        s = cp5_scenarios.get(ref["cp5_scenario"])
        status = ("missing" if s is None else PASSED if s["status"] == PASSED
                  else SKIPPED if s["status"] == "passed_with_skipped_evidence" else FAILED)
        return {"type": "cp5_scenario", "reference": ref["cp5_scenario"], "freshness": "fresh",
                "status": status}
    if "test" in ref:
        node = ref["test"]
        matched = {n: o for n, o in tests.items()
                   if n == node or n.startswith(node + "::") or n.startswith(node + "[")}
        status = ("missing" if not matched else PASSED if all(o == PASSED for o in matched.values())
                  else SKIPPED if all(o == SKIPPED for o in matched.values()) else FAILED)
        return {"type": "test", "reference": node, "freshness": "fresh", "status": status}
    path = ref["historical"]
    return {"type": "historical", "reference": path, "freshness": HISTORICAL,
            "status": HISTORICAL if (ROOT / path).exists() else "missing"}


def assess_requirements(spec, checks, cp5_scenarios, tests):
    out = {}
    for rid, req in spec["requirements"].items():
        criteria = []
        for cr in req["criteria"]:
            evidence = [_evidence(r, checks, cp5_scenarios, tests) for r in cr["evidence"]]
            fresh = [e for e in evidence if e["freshness"] == "fresh"]
            statuses = {e["status"] for e in evidence}
            declared = cr["assessment"]
            if statuses & {FAILED, "missing"}:
                assessment, status = "failed", "failed or missing evidence"
            elif not fresh:
                ok = declared in ("not_evaluated", "not_demonstrated")
                assessment = declared if ok else "failed"
                status = ("no freshly executed evidence (not observable or not implemented)"
                          if ok else "declared as demonstrated without fresh evidence")
            elif SKIPPED in statuses:
                assessment = min(declared, "partially_demonstrated", key=RANK.get)
                status = "skipped evidence: assessment capped at partially_demonstrated"
            else:
                assessment, status = declared, "all freshly executed evidence passed"
            criteria.append({"id": cr["id"], "question": cr["question"], "criterion": cr["criterion"],
                             "cp5_assessment": cr.get("cp5_assessment"),
                             "declared_assessment": declared, "assessment": assessment,
                             "evidence_status": status, "evidence": evidence,
                             "limitations": cr["limitations"]})
        failed = any(c["assessment"] == "failed" for c in criteria)
        out[rid] = {"title": req["title"], "cp5_assessment": req["cp5_assessment"],
                    "declared_assessment": req["assessment"],
                    "assessment": "failed" if failed else req["assessment"],
                    "rationale": req["rationale"],
                    "criteria_by_assessment": {k: [c["id"] for c in criteria if c["assessment"] == k]
                                               for k in RANK if any(c["assessment"] == k
                                                                    for c in criteria)},
                    "criteria": criteria}
    return out


def claims_matrix(spec, requirements):
    criteria = {c["id"]: c for r in requirements.values() for c in r["criteria"]}
    rows = []
    for claim in spec["claims"]:
        linked = [criteria[i] for i in claim["criteria"]]
        if "unsupported" in claim:
            rows.append({"claim": claim["claim"], "criteria": claim["criteria"],
                         "status": "unsupported", "supported": False,
                         "linked_assessments": {c["id"]: c["assessment"] for c in linked},
                         "qualification": claim["unsupported"]})
            continue
        weakest = min(linked, key=lambda c: RANK[c["assessment"]])
        rows.append({"claim": claim["claim"], "criteria": claim["criteria"],
                     "status": weakest["assessment"],
                     "supported": RANK[weakest["assessment"]] >= RANK["partially_demonstrated"],
                     "linked_assessments": {c["id"]: c["assessment"] for c in linked},
                     "evidence": sorted({e["reference"] for c in linked for e in c["evidence"]}),
                     "qualification": claim["qualification"]})
    return rows
