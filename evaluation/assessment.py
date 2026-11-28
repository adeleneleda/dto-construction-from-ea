"""Scenario results, requirement assessment, claims matrix and controlled comparison (Checkpoint 5).

Inputs are actual execution results: the experiment evaluation files of a
fresh rerun, the pytest results of a fresh run and the supplementary checks.
Declared assessments in research-evaluation.yml are never upgraded here; a
criterion whose evidence fails or cannot be found becomes `failed`.
"""

import json
from pathlib import Path

from archimate.archi_file import load_model
from fingerprint import content_fingerprint, sha256_of

PASSED, FAILED, MISSING, SKIPPED = "passed", "failed", "missing", "skipped"
RANK = {"failed": 0, "not_demonstrated": 1, "not_evaluated": 1, "partially_demonstrated": 2,
        "demonstrated_within_evaluated_scope": 3}


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def experiment_checks(run_dirs, evaluation_files):
    """exp -> {check name: check record} from the rerun's evaluation files."""
    out = {}
    for name, directory in run_dirs.items():
        data = _load(Path(directory) / evaluation_files[name])
        checks = data.get("checks") or data["evaluation"]["checks"]
        out[name] = {c["check"]: c for c in checks}
    return out


def _evidence_result(ref, checks, tests, controls, supplementary):
    if "experiment" in ref:
        found = checks.get(ref["experiment"], {})
        if "check" in ref:
            matched = [found[ref["check"]]] if ref["check"] in found else []
            label = f"{ref['experiment']}: {ref['check']}"
        else:
            matched = [c for n, c in found.items() if ref["check_contains"] in n]
            label = f"{ref['experiment']}: checks containing '{ref['check_contains']}'"
        status = MISSING if not matched else PASSED if all(c["passed"] for c in matched) \
            else FAILED
        return {"type": "experiment_check", "reference": label, "status": status,
                "count": len(matched),
                "observed": matched[0]["observed"] if len(matched) == 1 else None}
    if "test" in ref:
        node = ref["test"]
        matched = {n: o for n, o in tests.items()
                   if n == node or n.startswith(node + "::") or n.startswith(node + "[")}
        status = MISSING if not matched else PASSED if all(o == PASSED for o in matched.values()) \
            else SKIPPED if all(o == SKIPPED for o in matched.values()) else FAILED
        return {"type": "automated_test", "reference": node, "status": status,
                "count": len(matched)}
    if "exp04_control" in ref:
        control = controls.get(ref["exp04_control"])
        observed = control["outcome"] if control else None
        side_effects = bool(control) and (control["model_published"]
                                          or not control["originating_model_unchanged"])
        status = MISSING if control is None else PASSED if (
            observed == ref["outcome"] and not side_effects) else FAILED
        return {"type": "experiment_control", "reference": f"exp-04 control {ref['exp04_control']}",
                "status": status, "expected": ref["outcome"], "observed": observed}
    key = ref["supplementary"]
    value = supplementary.get(key)
    status = MISSING if value is None else value
    return {"type": "supplementary_check", "reference": key, "status": status}


def evaluate_scenarios(spec, checks, tests, controls, supplementary):
    results = []
    for s in spec["scenarios"]:
        evidence = [_evidence_result(r, checks, tests, controls, supplementary)
                    for r in s["evidence"]]
        statuses = {e["status"] for e in evidence}
        status = (FAILED if statuses & {FAILED, MISSING} else
                  "passed_with_skipped_evidence" if SKIPPED in statuses else PASSED)
        results.append({"id": s["id"], "group": s["group"], "title": s["title"],
                        "expected": s["expected"], "status": status,
                        "coverage": sorted({e["type"] for e in evidence}), "evidence": evidence})
    return results


def catalogue(spec):
    return {"scenarios": [{"id": s["id"], "group": s["group"], "title": s["title"],
                           "responsibility": s["responsibility"], "expected": s["expected"],
                           "evidence_sources": sorted({next(iter(r)) for r in s["evidence"]}),
                           "evidence": s["evidence"]} for s in spec["scenarios"]],
            "note": "Scenarios consolidate existing experiment checks and automated tests by "
                    "conceptual responsibility. They are not independent empirical observations: "
                    "many share the same synthetic inputs and fixtures."}


def assess_requirements(spec, scenario_results):
    by_id = {s["id"]: s for s in scenario_results}
    requirements = {}
    for rid, req in spec["requirements"].items():
        criteria = []
        for c in req["criteria"]:
            linked = [by_id[s] for s in c["scenarios"]]
            failed = [s["id"] for s in linked if s["status"] == FAILED]
            skipped = [s["id"] for s in linked if s["status"] == "passed_with_skipped_evidence"]
            criteria.append({
                "id": c["id"], "question": c["question"], "criterion": c["criterion"],
                "scenarios": c["scenarios"],
                "declared_assessment": c["assessment"],
                "assessment": "failed" if failed else c["assessment"],
                "evidence_status": ("no executed evidence (inspection or not observable)"
                                    if not linked else
                                    f"failed: {failed}" if failed else
                                    f"passed, with skipped evidence in {skipped}" if skipped
                                    else "all linked scenarios passed"),
                "limitations": c["limitations"],
            })
        any_failed = any(c["assessment"] == "failed" for c in criteria)
        requirements[rid] = {
            "title": req["title"],
            "assessment": "failed" if any_failed else req["assessment"],
            "declared_assessment": req["assessment"],
            "rationale": req["rationale"],
            "criteria_by_assessment": {k: [c["id"] for c in criteria if c["assessment"] == k]
                                       for k in RANK if any(c["assessment"] == k
                                                            for c in criteria)},
            "criteria": criteria,
        }
    return requirements


def claims_matrix(spec, requirements):
    criteria = {c["id"]: c for r in requirements.values() for c in r["criteria"]}
    rows = []
    for claim in spec["claims"]:
        linked = [criteria[i] for i in claim["criteria"]]
        weakest = min(linked, key=lambda c: RANK[c["assessment"]])
        rows.append({"claim": claim["claim"], "criteria": claim["criteria"],
                     "scenarios": sorted({s for c in linked for s in c["scenarios"]}),
                     "status": weakest["assessment"], "qualification": claim["qualification"],
                     "supported": RANK[weakest["assessment"]] >= RANK["partially_demonstrated"]})
    return rows


# --- Controlled comparison -----------------------------------------------------------

def controlled_comparison(exp04_dir, spec04):
    d = Path(exp04_dir)
    models = {"reference": Path(spec04["conditions"]["reference"]["model"]),
              "experimental": Path(spec04["conditions"]["experimental"]["model"]),
              "corrected": d / "corrected" / spec04["feedback"]["corrected_model"]}
    anchor = spec04["shared"]["anchor"]["id"]
    change = _load(d / "feedback/architectural-change-record.json")
    applied_id = change["applied_relationship"]["relationship_id"]
    focal = change["applied_relationship"]["target_ea_id"]
    removed = spec04["ground_truth"]["removed_relationship"]["id"]

    def read(name, part):
        return _load(d / name / f"{name}-{part}.json")

    conditions = {}
    for name, model_path in models.items():
        _, nodes, rels = load_model(model_path)
        scope, skeleton = read(name, "selected-scope"), read(name, "dto-skeleton")
        evidence, health = read(name, "evidence"), read(name, "interpretations")
        dependency = read(name, "dependency-interpretations")["interpretations"]
        eligibility = read(name, "proposal-eligibility")["assessments"]
        proposals = read(name, "architectural-change-proposals")["proposals"]
        serving = {r["id"]: r["target"] for r in rels if r["type"] == "ServingRelationship"
                   and r["source"] == anchor and nodes[r["target"]]["type"] == "BusinessProcess"}
        focal_rels = [i for i, t in serving.items() if t == focal]
        conditions[name] = {
            "model": {"file": model_path.name, "sha256": sha256_of(model_path)},
            "anchor_serving_relationships": dict(sorted(serving.items())),
            "focal_relationship": [{"id": i, "provenance": {
                k: v for k, v in nodes[i]["properties"].items() if k.startswith("dto-feedback:")}
                or "original model content"} for i in focal_rels],
            "selected_elements": sorted(e["id"] for e in scope["elements"]),
            "selected_relationships": sorted(r["id"] for r in scope["relationships"]),
            "operational_requirements": skeleton["operational_requirements"],
            "attribute_schemas": skeleton["attribute_schemas"],
            "information_gaps": [g["kind"] for g in skeleton["information_gaps"]],
            "operational_state": {
                "service_instances": len(evidence["service_instances"]),
                "evidence_records": len(evidence["evidence"]),
                "state_assertions": len(evidence["state_assertions"]),
                "coverage_at_as_of": [s["coverage"] for s in evidence["state_at_as_of"]],
                "health_state": [s["value"] for s in evidence["state_at_as_of"]]},
            "exposure": {r["target_ea_id"]: r["supporting_relationship_id"]
                         for r in health["interpretations"]
                         if r["type"] == "potentially_exposed" and r["status"] == "current"},
            "dependency": {r["architectural_subjects"].get("process_ea_id"): {
                "classification": r["classification"],
                "relationship_ids": (r["relationship_assessment"] or {}).get(
                    "selected_scope_relationship_ids")} for r in dependency},
            "eligibility": {a["subject_id"].split(":")[-1]: a["outcome"] for a in eligibility},
            "corrective_proposals": len(proposals),
        }
    ref, exp, cor = (conditions[n]["exposure"] for n in ("reference", "experimental", "corrected"))
    findings = {
        "preserved": sorted(set(ref) & set(exp) & set(cor)),
        "lost_without_correction": sorted(set(ref) - set(exp)),
        "restored_by_correction": sorted((set(ref) - set(exp)) & set(cor)),
        "new_in_corrected": sorted(set(cor) - set(ref)),
        "supporting_relationship_unchanged_for_preserved": all(
            ref[t] == exp[t] == cor[t] for t in set(ref) & set(exp) & set(cor)),
        "restored_finding_cites_applied_relationship": cor.get(focal) == applied_id,
        "restored_finding_does_not_cite_removed_relationship": cor.get(focal) != removed,
        "applied_relationship_id": applied_id,
        "removed_relationship_id (evaluation only)": removed,
    }

    def diff(a, b, keys):
        return {k: {"without_correction": conditions[a][k], "with_correction": conditions[b][k]}
                for k in keys if conditions[a][k] != conditions[b][k]}

    ablation = {
        "comparison": "The same incomplete architecture operated without corrective feedback "
                      "(experimental condition) and after the complete feedback loop "
                      "(corrected condition), with identical evidence and configuration.",
        "differences": diff("experimental", "corrected",
                            ["anchor_serving_relationships", "selected_elements",
                             "selected_relationships", "exposure", "dependency", "eligibility",
                             "corrective_proposals"]),
        "unchanged": [k for k in ("operational_requirements", "attribute_schemas",
                                  "information_gaps", "operational_state")
                      if conditions["experimental"][k] == conditions["corrected"][k]],
        "nature": "Controlled component-level (ablation-style) comparison of the contribution "
                  "of corrective feedback. Not a comparison with other DTO construction methods.",
    }
    isolation = _isolation(d, conditions)
    return {"focal_target": focal, "conditions": conditions, "findings": findings,
            "ablation": ablation, "isolation": isolation}


def _isolation(d, conditions):
    def read(name, part):
        return _load(d / name / f"{name}-{part}.json")

    names = list(conditions)
    held = {
        "purpose profile": [read(n, "dto-skeleton")["purpose_profile"] for n in names],
        "anchor": [read(n, "dto-skeleton")["anchor"]["ea_reference"]["concept_id"] for n in names],
        "traversal rules": [read(n, "selected-scope")["selection"]["rule_set_sha256"]
                            for n in names],
        "operational specifications": [
            (read(n, "dto-skeleton")["operational_requirements"],
             read(n, "dto-skeleton")["attribute_schemas"]) for n in names],
        "health observation binding": [read(n, "evidence")["binding_id"] for n in names],
        "invocation observation binding and identity mappings": [
            read(n, "dependency-interpretations")["interpretations"][0]["analytical_context"][
                "observation_binding"] for n in names],
        "health evidence": [read(n, "evidence")["evidence"] for n in names],
        "invocation evidence": [read(n, "invocation-evidence")["accepted"] for n in names],
        "semantic rule": [read(n, "dependency-interpretations")["interpretations"][0][
            "analytical_context"]["semantic_rule"] for n in names],
        "feedback configuration and proposal policy": [
            (read(n, "dependency-interpretations")["interpretations"][0]["analytical_context"][
                "feedback_configuration"],
             read(n, "proposal-eligibility")["assessments"][0]["proposal_policy"])
            for n in names],
        "analytical replay time": [read(n, "interpretations")["as_of"] for n in names],
    }
    changing = {
        "EA model sha256": [conditions[n]["model"]["sha256"] for n in names],
        "selected scope fingerprint": [content_fingerprint(read(n, "selected-scope"))
                                       for n in names],
        "DTO skeleton fingerprint": [content_fingerprint(read(n, "dto-skeleton")) for n in names],
        "dependency interpretation ids": [sorted(r["interpretation_id"] for r in read(
            n, "dependency-interpretations")["interpretations"]) for n in names],
    }
    return {
        "held_constant": {k: all(v == values[0] for v in values) for k, values in held.items()},
        "necessarily_changing": {k: len({json.dumps(v, sort_keys=True) for v in values}) ==
                                 len(names) for k, values in changing.items()},
        "construction_id": sorted({read(n, "dto-skeleton")["construction_id"] for n in names}),
        "note": "Controlled counterfactual replay: the same historical evidence interpreted "
                "against three architectural representations at the same analytical time. Not "
                "live synchronisation. The construction_id is the profile id in every condition; "
                "constructions are distinguished by their model, scope and skeleton fingerprints.",
    }
