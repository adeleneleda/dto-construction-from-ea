"""Run the second-purpose construction experiment (Checkpoint 6A): process performance and service exposure DTO skeletons from the same EA model.

Both skeletons are constructed with the same construction step
(experiments.conditions.construct_condition: traversal, scope, skeleton).
The declared interpreters are resolved through the explicit registry; the
process_performance interpreter is declared but not implemented, so no
interpretation is reported for it. Writes the scopes, skeletons, the
construction evaluation and the cross-purpose comparison.

Usage:
    python run_process_construction_experiment.py
    python run_process_construction_experiment.py \\
        experiments/exp-05-process-performance-construction.yml \\
        --output-dir output/experiments/exp-05-process-performance-construction
"""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import yaml

from archimate.archi_file import load_model
from experiments.conditions import construct_condition, write_json
from fingerprint import content_fingerprint, sha256_of
from interpreters.registry import REGISTRY, dispatch

DEFAULT_SPEC = "experiments/exp-05-process-performance-construction.yml"
EXP01_REFERENCE = "output/experiments/exp-01-removed-serving-relationship/reference"
PP, SE = "process-performance", "service-exposure"

# Construction mechanisms, classified against the baseline commit.
MECHANISMS = ("archimate/archi_file.py", "archimate/model.py", "selection/traversal.py",
              "selection/rules.py", "selection/scope_file.py", "construction/constructor.py",
              "construction/profile.py", "experiments/conditions.py", "fingerprint.py",
              "interpreters/service_health.py", "interpreters/registry.py")


def load_spec(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def construct_all(spec, out_dir):
    model = spec["model"]["file"]
    outputs = {}
    for name, c in spec["constructions"].items():
        settings = {k: c[k] for k in ("purpose_profile", "traversal_rules", "anchor")}
        scope, skeleton, graph, _ = construct_condition(model, settings, out_dir, name)
        outputs[name] = {"scope": scope, "skeleton": skeleton, "graph": graph}
    return outputs


def dispatch_results(outputs):
    """Resolve each skeleton's declared interpreter. No operational state is
    supplied: construction only, so a completed run has nothing to interpret."""
    results = {}
    for name, o in outputs.items():
        run = dispatch(o["skeleton"], o["graph"], {"service_instances": [], "state_history": None},
                       None)
        results[name] = {k: run[k] for k in ("interpreter", "status", "interpreter_version",
                                             "reason")} | {"records": len(run["records"])}
    return results


def _baseline_status(path, commit):
    """Status relative to the baseline commit, from verified git history or the verified
    snapshot in research-baselines/ (evaluation/baselines.py). An undeclared path or an
    unavailable baseline raises instead of being reported as added."""
    from evaluation.baselines import default_store
    status = default_store().status(commit, path, Path(path).read_bytes())
    return "extended" if status == "modified" else status


def reuse_record(spec):
    commit = spec["baseline_commit"]
    configs = sorted({c[k] for c in spec["constructions"].values()
                      for k in ("purpose_profile", "traversal_rules")})
    return {
        "baseline_commit": commit,
        "mechanisms": {p: {"status": _baseline_status(p, commit), "sha256": sha256_of(p)}
                       for p in MECHANISMS},
        "configurations": {p: {"status": _baseline_status(p, commit), "sha256": sha256_of(p)}
                           for p in configs},
        "note": "Status relative to the baseline commit: unchanged (same bytes), extended "
                "(modified) or added (new file).",
    }


# --- Outputs only ---------------------------------------------------------------

def summarise(name, spec, o):
    scope, skeleton = o["scope"], o["skeleton"]
    c = spec["constructions"][name]
    return {
        "organisational_concern": c["organisational_concern"],
        "anchor": {"id": skeleton["anchor"]["ea_reference"]["concept_id"],
                   "type": next(e["type"] for e in scope["elements"]
                                if e["id"] == skeleton["anchor"]["ea_reference"]["concept_id"]),
                   "name": c["anchor"]["name"]},
        "purpose_profile": skeleton["purpose_profile"],
        "traversal_rules": {"file": scope["selection"]["rule_set"],
                            "sha256": scope["selection"]["rule_set_sha256"]},
        "selected_elements": [{"id": e["id"], "type": e["type"], "name": e["name"],
                               "selected_by": e["selected_by"]} for e in scope["elements"]],
        "selected_relationships": [{"id": r["id"], "type": r["type"], "source_id": r["source_id"],
                                    "target_id": r["target_id"], "selected_by": r["selected_by"]}
                                   for r in scope["relationships"]],
        "relationship_semantics": c["relationship_semantics"],
        "relationship_types": sorted({r["type"] for r in scope["relationships"]}),
        "architectural_context": skeleton["architectural_context"],
        "operational_entities": sorted({r["type"] for r in skeleton["operational_requirements"]}),
        "operational_requirements": skeleton["operational_requirements"],
        "attributes": [a for s in skeleton["attribute_schemas"] for a in s["attributes"]],
        "evidence_requirements": [{k: g[k] for k in ("kind", "requirement", "target", "attribute")
                                   if k in g} for g in skeleton["information_gaps"]],
        "analytical_capability": {"interpreter": skeleton["behavior"]["interpreter"],
                                  "interpretation": skeleton["behavior"]["interpretation"]},
        "model_sha256": scope["source"]["sha256"],
        "scope_fingerprint": content_fingerprint(scope),
        "skeleton_fingerprint": content_fingerprint(skeleton),
    }


def overlap(summaries):
    se, pp = summaries[SE], summaries[PP]
    se_ids = {e["id"]: e for e in se["selected_elements"]}
    pp_ids = {e["id"]: e for e in pp["selected_elements"]}

    def role(summary, element_id):
        roles = []
        if summary["anchor"]["id"] == element_id:
            roles.append("anchor")
        for key, entries in summary["architectural_context"].items():
            if any(x["element_id"] == element_id for x in entries):
                roles.append(f"architectural context: {key}")
        entities = [r["type"] for r in summary["operational_requirements"]
                    if r["ea_reference"]["concept_id"] == element_id]
        roles.append(f"operational entity: {', '.join(entities)}" if entities
                     else "no operational entity")
        return roles

    common = sorted(set(se_ids) & set(pp_ids))
    se_rels = {r["id"]: r for r in se["selected_relationships"]}
    pp_rels = {r["id"]: r for r in pp["selected_relationships"]}
    return {
        "elements": [{"id": i, "name": se_ids[i]["name"], "type": se_ids[i]["type"],
                      SE: {"selected_by": se_ids[i]["selected_by"], "represented_as": role(se, i)},
                      PP: {"selected_by": pp_ids[i]["selected_by"], "represented_as": role(pp, i)}}
                     for i in common],
        "relationships": [{"id": i, "type": se_rels[i]["type"],
                           SE: {"selected_by": se_rels[i]["selected_by"]},
                           PP: {"selected_by": pp_rels[i]["selected_by"]}}
                          for i in sorted(set(se_rels) & set(pp_rels))],
        "only_in": {SE: sorted(set(se_ids) - set(pp_ids)), PP: sorted(set(pp_ids) - set(se_ids))},
    }


def comparison(spec, outputs, dispatches, reuse):
    summaries = {name: summarise(name, spec, o) for name, o in outputs.items()}
    return {
        "note": "Purpose and anchor both differ between the two constructions; differences are "
                "intended consequences of the change of purpose and anchor, not the isolated "
                "effect of the purpose alone.",
        "same_ea_model": len({s["model_sha256"] for s in summaries.values()}) == 1,
        "constructions": summaries,
        "dispatch": dispatches,
        "overlap": overlap(summaries),
        "reuse": reuse,
    }


# --- Evaluation: the only place expected outcomes are read -------------------------

def _check(name, expected, observed):
    return {"check": name, "expected": expected, "observed": observed,
            "passed": expected == observed}


def evaluate(spec, outputs, dispatches, cmp, deterministic, model_nodes):
    pp_e, se_e = spec["expected_outcomes"][PP], spec["expected_outcomes"][SE]
    pp, se = outputs[PP], outputs[SE]
    scope, skeleton = pp["scope"], pp["skeleton"]
    anchor = skeleton["anchor"]["ea_reference"]["concept_id"]
    selected = [e["id"] for e in scope["elements"]]
    attributes = {a["name"]: {k: a[k] for k in ("datatype", "kind", "required", "unit",
                                                "derived_from") if k in a}
                  for s in skeleton["attribute_schemas"] for a in s["attributes"]}
    reference = Path(EXP01_REFERENCE + "-selected-scope.json")
    ref_skeleton = json.loads(Path(EXP01_REFERENCE + "-dto-skeleton.json").read_text())
    se_skeleton = dict(se["skeleton"], source={k: v for k, v in se["skeleton"]["source"].items()
                                               if k != "selected_scope"})
    ref_skeleton = dict(ref_skeleton, source={k: v for k, v in ref_skeleton["source"].items()
                                              if k != "selected_scope"})
    checks = [
        _check(f"{PP}: anchor", pp_e["anchor"], anchor),
        _check(f"{PP}: anchor type", pp_e["anchor_type"], model_nodes[anchor]["type"]),
        _check(f"{PP}: selected elements", pp_e["selected_elements"], selected),
        _check(f"{PP}: selected relationships", pp_e["selected_relationships"],
               [r["id"] for r in scope["relationships"]]),
        _check(f"{PP}: relationship types", pp_e["relationship_types"],
               sorted({r["type"] for r in scope["relationships"]})),
        _check(f"{PP}: excluded neighbours not selected", [],
               [i for i in pp_e["excluded_neighbours"] if i in selected]),
        _check(f"{PP}: constituent processes", pp_e["constituent_processes"],
               skeleton["architectural_context"]["constituent_processes"]),
        _check(f"{PP}: operational requirements", pp_e["operational_requirements"],
               [[r["type"], r["ea_reference"]["concept_id"]]
                for r in skeleton["operational_requirements"]]),
        _check(f"{PP}: every requirement records how it applies", True,
               all(r.get("applies_via", {}).get("context") == "constituent_processes"
                   for r in skeleton["operational_requirements"])),
        _check(f"{PP}: anchor has an operational requirement",
               pp_e["anchor_has_operational_requirement"],
               any(r["ea_reference"]["concept_id"] == anchor
                   for r in skeleton["operational_requirements"])),
        _check(f"{PP}: attributes", pp_e["attributes"], attributes),
        _check(f"{PP}: information gaps", pp_e["information_gaps"],
               [[g["kind"], g.get("target")] for g in skeleton["information_gaps"]]),
        _check(f"{PP}: declared interpreter", pp_e["interpreter"],
               skeleton["behavior"]["interpreter"]),
        _check(f"{PP}: dispatch status", pp_e["dispatch_status"], dispatches[PP]["status"]),
        _check(f"{PP}: no interpretation records", pp_e["dispatch_records"],
               dispatches[PP]["records"]),
        _check(f"{PP}: no fallback to another interpreter", pp_e["interpreter"],
               dispatches[PP]["interpreter"]),
        _check(f"{PP}: scope traceable to the originating model", spec["model"]["sha256"],
               scope["source"]["sha256"]),
        _check(f"{PP}: skeleton traceable to the scope and profile", True,
               skeleton["source"]["model_sha256"] == spec["model"]["sha256"]
               and skeleton["purpose_profile"]["sha256"] ==
               sha256_of(spec["constructions"][PP]["purpose_profile"])
               and skeleton["source"]["traversal_rules_sha256"] ==
               sha256_of(spec["constructions"][PP]["traversal_rules"])),
        _check(f"{SE}: selected elements", se_e["selected_elements"],
               [e["id"] for e in se["scope"]["elements"]]),
        _check(f"{SE}: selected relationships", se_e["selected_relationships"],
               [r["id"] for r in se["scope"]["relationships"]]),
        _check(f"{SE}: operational requirements", se_e["operational_requirements"],
               [[r["type"], r["ea_reference"]["concept_id"]]
                for r in se["skeleton"]["operational_requirements"]]),
        _check(f"{SE}: declared interpreter", se_e["interpreter"],
               se["skeleton"]["behavior"]["interpreter"]),
        _check(f"{SE}: scope identical to exp-01 reference",
               se_e["scope_identical_to_exp01_reference"],
               se["scope"] == json.loads(reference.read_text())),
        _check(f"{SE}: skeleton identical to exp-01 reference except scope file name",
               se_e["skeleton_identical_to_exp01_reference_except_scope_file_name"],
               se_skeleton == ref_skeleton),
        _check("overlap: elements", spec["expected_outcomes"]["overlap"]["elements"],
               [e["id"] for e in cmp["overlap"]["elements"]]),
        _check("overlap: relationships", spec["expected_outcomes"]["overlap"]["relationships"],
               [r["id"] for r in cmp["overlap"]["relationships"]]),
        _check("same EA model", True, cmp["same_ea_model"]),
        _check("deterministic", spec["expected_outcomes"]["deterministic"], deterministic),
    ]
    return checks


# --- Human-readable comparison ---------------------------------------------------

def _cell(v):
    return (", ".join(str(x) for x in v) if isinstance(v, list) else str(v)).replace("|", "\\|")


def comparison_md(cmp, checks):
    se, pp = cmp["constructions"][SE], cmp["constructions"][PP]

    def els(s):
        return [f"{e['name']} ({e['type']})" for e in s["selected_elements"]]

    def attrs(s):
        return [f"{a['name']}" + (f" [{a['kind']}" + (f", {a['unit']}" if a.get("unit") else "")
                                  + "]" if a.get("kind") else "") for a in s["attributes"]]

    def reqs(s):
        return sorted({f"{g['kind']}" + (f" ({g['attribute']})" if g.get("attribute") else "")
                       for g in s["evidence_requirements"]})

    rows = [
        ("Organisational concern", se["organisational_concern"], pp["organisational_concern"]),
        ("Anchor", f"{se['anchor']['name']} ({se['anchor']['type']}, {se['anchor']['id']})",
         f"{pp['anchor']['name']} ({pp['anchor']['type']}, {pp['anchor']['id']})"),
        ("Traversal rules", se["traversal_rules"]["file"], pp["traversal_rules"]["file"]),
        ("Selected elements", f"{len(se['selected_elements'])}: {_cell(els(se))}",
         f"{len(pp['selected_elements'])}: {_cell(els(pp))}"),
        ("Selected relationships", f"{len(se['selected_relationships'])}: "
                                   f"{_cell(se['relationship_types'])}",
         f"{len(pp['selected_relationships'])}: {_cell(pp['relationship_types'])}"),
        ("Relationship semantics", se["relationship_semantics"], pp["relationship_semantics"]),
        ("Operational entity", _cell(se["operational_entities"]),
         _cell(pp["operational_entities"])),
        ("Operational requirements", f"{len(se['operational_requirements'])} (anchor)",
         f"{len(pp['operational_requirements'])} (one per constituent process)"),
        ("Operational attributes", _cell(attrs(se)), _cell(attrs(pp))),
        ("Evidence requirements (information gaps)", f"{len(se['evidence_requirements'])}: "
                                                     f"{_cell(reqs(se))}",
         f"{len(pp['evidence_requirements'])}: {_cell(reqs(pp))}"),
        ("Analytical capability", f"{se['analytical_capability']['interpreter']} → "
                                  f"{se['analytical_capability']['interpretation']}",
         f"{pp['analytical_capability']['interpreter']} → "
         f"{pp['analytical_capability']['interpretation']}"),
        ("Interpreter dispatch", f"{cmp['dispatch'][SE]['status']}",
         f"{cmp['dispatch'][PP]['status']}"),
        ("Construction mechanism", "construct_condition (traversal, scope, skeleton)",
         "the same construct_condition"),
    ]
    lines = ["# Cross-purpose construction comparison", "",
             "Generated from `cross-purpose-construction-comparison.json`. " + cmp["note"], "",
             "| Dimension | Service exposure | Process performance |", "|---|---|---|"]
    lines += [f"| {a} | {_cell(b)} | {_cell(c)} |" for a, b, c in rows]
    lines += ["", "## Elements represented differently", "",
              "| Element | Service exposure | Process performance |", "|---|---|---|"]
    lines += [f"| {e['name']} ({e['id']}) | selected by {_cell(e[SE]['selected_by']) or 'anchor'}; "
              f"{_cell(e[SE]['represented_as'])} | selected by "
              f"{_cell(e[PP]['selected_by']) or 'anchor'}; {_cell(e[PP]['represented_as'])} |"
              for e in cmp["overlap"]["elements"]]
    lines += ["", "Shared relationships: " + ", ".join(
        f"{r['id']} ({r['type']}; {SE}: {_cell(r[SE]['selected_by'])}, "
        f"{PP}: {_cell(r[PP]['selected_by'])})" for r in cmp["overlap"]["relationships"]), "",
        "## Reuse", "", "| Component | Status relative to the Checkpoint 5 commit |", "|---|---|"]
    lines += [f"| {p} | {v['status']} |" for p, v in {**cmp["reuse"]["mechanisms"],
                                                      **cmp["reuse"]["configurations"]}.items()]
    passed = sum(c["passed"] for c in checks)
    lines += ["", f"Construction evaluation: {passed}/{len(checks)} expected outcomes met "
                  "(`construction-evaluation.json`). No operational interpretation is reported "
                  "for process performance: its interpreter is declared, not implemented.", ""]
    return "\n".join(lines)


def build_manifest(spec, spec_path):
    return {
        "experiment_id": spec["id"],
        "description": spec["description"].strip(),
        "specification": {"file": Path(spec_path).as_posix(), "sha256": sha256_of(spec_path)},
        "model": spec["model"],
        "constructions": {n: {**c, "purpose_profile_sha256": sha256_of(c["purpose_profile"]),
                              "traversal_rules_sha256": sha256_of(c["traversal_rules"])}
                          for n, c in spec["constructions"].items()},
        "anchor_selection": spec["anchor_selection"],
        "illustrative_event_contract": spec["illustrative_event_contract"],
        "expected_outcomes": spec["expected_outcomes"],
    }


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

    write_json(out_dir / "experiment-manifest.json", build_manifest(spec, args.spec))
    inputs_only = {k: v for k, v in spec.items() if k != "expected_outcomes"}
    outputs = construct_all(inputs_only, out_dir)
    with tempfile.TemporaryDirectory() as tmp:
        again = construct_all(inputs_only, tmp)
        deterministic = all((Path(tmp) / f"{n}-{part}.json").read_bytes() ==
                            (out_dir / f"{n}-{part}.json").read_bytes()
                            for n in outputs for part in ("selected-scope", "dto-skeleton")) \
            and all(again[n]["skeleton"] == outputs[n]["skeleton"] for n in outputs)
    dispatches = dispatch_results(outputs)
    reuse = reuse_record(spec)
    cmp = comparison(inputs_only, outputs, dispatches, reuse)
    _, nodes, _ = load_model(spec["model"]["file"])
    checks = evaluate(spec, outputs, dispatches, cmp, deterministic, nodes)

    write_json(out_dir / "cross-purpose-construction-comparison.json", cmp)
    Path(out_dir / "cross-purpose-construction-comparison.md").write_text(
        comparison_md(cmp, checks), encoding="utf-8")
    write_json(out_dir / "construction-evaluation.json", {
        "experiment_id": spec["id"], "passed": all(c["passed"] for c in checks),
        "registered_interpreters": {i: {"kind": e.kind, "implemented": e.run is not None}
                                    for i, e in sorted(REGISTRY.items())},
        "checks": checks})

    pp = outputs[PP]
    print(f"{PP}: {len(pp['scope']['elements'])} element(s), "
          f"{len(pp['scope']['relationships'])} relationship(s), "
          f"{len(pp['skeleton']['operational_requirements'])} ProcessExecution requirement(s), "
          f"{len(pp['skeleton']['information_gaps'])} gap(s); interpreter "
          f"{dispatches[PP]['interpreter']}: {dispatches[PP]['status']}")
    failed = [c["check"] for c in checks if not c["passed"]]
    print(f"{len(checks) - len(failed)}/{len(checks)} expected outcome(s) met; wrote {out_dir}")
    if failed:
        parser.exit(1, "error: expected outcomes not met: " + "; ".join(failed) + "\n")


if __name__ == "__main__":
    main()
