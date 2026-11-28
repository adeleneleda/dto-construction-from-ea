"""Run corrective proposal generation and validation (Checkpoint 3) for experimental scenarios, and evaluate them.

run_scenario() registers a scenario's invocation observations against an
already constructed condition (experiments.feedback_conditions), then runs
the mechanism: dependency conformance interpretation, eligibility
assessment, proposal generation (twice, to show that repeating it adds
nothing) and validation. revalidate() validates a generated proposal again
after the experiment has changed one part of its context. Both are given
the scenario's inputs only, never the ground truth or expected outcomes.

evaluate_proposals() is the only function that reads the expected outcomes
and the ground truth.
"""

import copy
from dataclasses import asdict, replace
from pathlib import Path

from detect_discrepancies import evidence_report
from experiments.feedback_conditions import run_feedback_condition
from feedback.config import load_feedback_config, load_semantic_rule
from feedback.eligibility import assess_all
from feedback.proposal_validation import validate_proposal, with_validation
from feedback.proposals import generate_proposals, proposal_record_id
from fingerprint import content_fingerprint, sha256_of
from ingest_events import read_events
from interpreters.dependency_conformance import interpret_dependencies, load_resolution_context
from runtime.evidence import EvidenceStore
from runtime.evidence_assessment import assess_evidence
from runtime.invocation import InvocationValidator, load_observation_binding, register_all


def run_conditions(spec, out_dir):
    """Every architectural condition through the Checkpoint 1 pipeline and
    Checkpoint 2 detection, written to <out_dir>/conditions/."""
    return {name: run_feedback_condition(
                c["model"], {**spec["shared"], "traversal_rules": c["traversal_rules"]},
                Path(out_dir) / "conditions", name)
            for name, c in spec["conditions"].items()}


def _analyse(model_path, scope, skeleton, feedback, binding, events, as_of):
    """Register, interpret and assess eligibility: the mechanism up to proposals."""
    validator = InvocationValidator(binding, feedback, scope, skeleton)
    context = load_resolution_context(model_path, scope, skeleton)
    store = EvidenceStore()
    rejected, outcomes = register_all(events, validator, store)
    records = store.versions()
    interpretations = [asdict(i) for i in interpret_dependencies(
        records, binding, feedback, scope, skeleton, context, as_of)]
    assessments = assess_all(interpretations, records, binding, feedback, scope, skeleton, context)
    return {"store": store, "rejected": rejected, "registration": outcomes, "records": records,
            "context": context, "interpretations": interpretations, "assessments": assessments}


def _protected(model_path, scope, skeleton):
    return {"ea_model": sha256_of(model_path), "selected-scope": content_fingerprint(scope),
            "dto-skeleton": content_fingerprint(skeleton)}


def run_scenario(name, scenario, spec, conditions):
    """One scenario against its condition's DTO; returns its outputs and the
    objects revalidation needs."""
    shared = spec["shared"]
    model_path = spec["conditions"][scenario["condition"]]["model"]
    outputs = conditions[scenario["condition"]]
    scope, skeleton = outputs["selected-scope"], outputs["dto-skeleton"]
    feedback = load_feedback_config(shared["feedback"])
    binding_path = scenario.get("invocation_binding", shared["invocation_binding"])
    binding = load_observation_binding(binding_path)
    events = read_events(scenario["invocation_events"])
    as_of = shared["as_of"]
    before = _protected(model_path, scope, skeleton)

    analysis = _analyse(model_path, scope, skeleton, feedback, binding, events, as_of)
    registry, generation = generate_proposals(analysis["assessments"],
                                              analysis["interpretations"], feedback)
    # Evaluating the same discrepancies again must not add an active proposal.
    again = _analyse(model_path, scope, skeleton, feedback, binding, events, as_of)
    _, repeated = generate_proposals(again["assessments"], again["interpretations"], feedback,
                                     registry)
    raw_proposals = list(registry)
    validations = [validate_proposal(p, analysis["interpretations"], analysis["assessments"],
                                     analysis["records"], binding, feedback, scope, skeleton,
                                     analysis["context"], as_of) for p in raw_proposals]
    after = _protected(model_path, scope, skeleton)

    return {
        "scenario": name,
        "condition": scenario["condition"],
        "inputs": {"invocation_binding": binding_path,
                   "invocation_events": scenario["invocation_events"], "as_of": as_of},
        "invocation-evidence": evidence_report(binding, Path(scenario["invocation_events"]).name,
                                               analysis["store"], analysis["rejected"],
                                               analysis["registration"]),
        "evidence-assessment": assess_evidence(analysis["records"], as_of).to_dict(),
        "interpretations": analysis["interpretations"],
        "eligibility": analysis["assessments"],
        "proposals": [with_validation(p, v) for p, v in zip(raw_proposals, validations)],
        "generation": generation,
        "repeated_generation": repeated,
        "validations": validations,
        "integrity": {k: {"before": before[k], "after": after[k], "unchanged": before[k] == after[k]}
                      for k in before},
        # For revalidation only; not written.
        "_state": {"model_path": model_path, "scope": scope, "skeleton": skeleton,
                   "feedback": feedback, "binding": binding, "events": events,
                   "raw_proposals": raw_proposals, **analysis},
    }


def revalidate(name, item, spec, conditions, scenarios):
    """Validate a scenario's proposal again after changing one part of its
    context as the revalidation item says."""
    base = scenarios[item["proposal_from"]]["_state"]
    (proposal,) = base["raw_proposals"]
    proposal = copy.deepcopy(proposal)
    model_path, scope, skeleton = base["model_path"], base["scope"], base["skeleton"]
    feedback, binding, context = base["feedback"], base["binding"], base["context"]
    records, interpretations = base["records"], base["interpretations"]
    assessments, events = base["assessments"], base["events"]
    as_of = item.get("as_of", spec["shared"]["as_of"])

    if "condition" in item:
        model_path = spec["conditions"][item["condition"]]["model"]
        scope = conditions[item["condition"]]["selected-scope"]
        skeleton = conditions[item["condition"]]["dto-skeleton"]
        context = load_resolution_context(model_path, scope, skeleton)
    if "semantic_rule" in item:
        feedback = replace(feedback, semantic_rule=load_semantic_rule(item["semantic_rule"]))
    if "invocation_binding" in item:
        binding = load_observation_binding(item["invocation_binding"])
    if "condition" in item or "additional_events" in item:
        # The same observations (plus any later ones), registered against the changed DTO.
        extra = list(read_events(item["additional_events"])) if "additional_events" in item else []
        store = EvidenceStore()
        register_all([*events, *extra], InvocationValidator(binding, feedback, scope, skeleton),
                     store)
        records = store.versions()
    if "remove_evidence" in item:
        records = [r for r in records if r.id not in item["remove_evidence"]]
    if "alter_interpretation" in item:
        target = proposal["support"]["interpretation_id"]
        interpretations = [{**i, **item["alter_interpretation"]}
                           if i["interpretation_id"] == target else i for i in interpretations]
    if "alter_proposal" in item:
        proposal["relationship"].update(item["alter_proposal"])
        proposal["proposal_id"] = proposal_record_id(proposal)

    before = _protected(model_path, scope, skeleton)
    result = validate_proposal(proposal, interpretations, assessments, records, binding, feedback,
                               scope, skeleton, context, as_of)
    after = _protected(model_path, scope, skeleton)
    return {"revalidation": name, "proposal_from": item["proposal_from"],
            "original_proposal_id": base["raw_proposals"][0]["proposal_id"],
            "changes": {k: v for k, v in item.items() if k != "proposal_from"},
            "result": result,
            "integrity": {k: before[k] == after[k] for k in before}}


def public(scenario):
    """A scenario's outputs without the in-memory state."""
    return {k: v for k, v in scenario.items() if k != "_state"}


# --- Evaluation: the only place expected outcomes and ground truth are read ---

def _check(name, expected, observed):
    return {"check": name, "expected": expected, "observed": observed,
            "passed": expected == observed}


def _by_subject(records, field):
    return {r["subject_id"]: r[field] for r in records}


def evaluate_proposals(spec, conditions, scenarios, revalidations):
    expected = spec["expected_outcomes"]
    checks = []

    for name, want in expected["scenarios"].items():
        s = scenarios[name]
        checks.append(_check(f"{name}: interpretations", want["interpretations"],
                             _by_subject(s["interpretations"], "classification")))
        checks.append(_check(f"{name}: eligibility", want["eligibility"],
                             _by_subject(s["eligibility"], "outcome")))
        checks.append(_check(f"{name}: disputed evidence", want["disputed_evidence_ids"],
                             s["evidence-assessment"]["disputed_evidence_ids"]))
        checks.append(_check(f"{name}: proposals", want["proposals"], [
            {"relationship": {k: p["relationship"][k]
                              for k in ("type", "source_ea_id", "target_ea_id")},
             "supporting_evidence_ids": p["support"]["supporting_evidence_ids"],
             "validation_status": p["validation"]["status"],
             "review_status": p["review"]["status"]} for p in s["proposals"]]))
        if "rejected" in want:
            checks.append(_check(f"{name}: rejected observations", want["rejected"], {
                r["event_id"]: r["rejection"] for r in s["invocation-evidence"]["rejected"]}))
        if "registration" in want:
            checks.append(_check(f"{name}: registration", want["registration"], [
                [o["evidence_id"], o["outcome"]]
                for o in s["invocation-evidence"]["registration"]]))
        checks.append(_check(f"{name}: repeated generation adds no proposal",
                             [expected["repeated_generation_outcome"]] * len(s["proposals"]),
                             [o["outcome"] for o in s["repeated_generation"]]))
        checks.append(_check(f"{name}: model, scope and skeleton unchanged",
                             {k: True for k in s["integrity"]},
                             {k: v["unchanged"] for k, v in s["integrity"].items()}))
        withheld = [a["subject_id"] for a in s["eligibility"]
                    if a["outcome"] != "eligible" and not a["reasons"]]
        checks.append(_check(f"{name}: every withheld assessment states its reasons", [],
                             withheld))

    first, second = (scenarios[n] for n in expected["order_independent"])
    for part in ("evidence-assessment", "interpretations", "eligibility", "proposals"):
        checks.append(_check(f"arrival order does not change {part}", True,
                             first[part] == second[part]))

    a, b = (scenarios[n]["proposals"] for n in expected["same_proposal"])
    checks.append(_check(f"same analytical inputs give the same proposal_id: "
                         f"{' = '.join(expected['same_proposal'])}", True,
                         [p["proposal_id"] for p in a] == [p["proposal_id"] for p in b]))

    provenance = expected["interpretation_provenance"]
    records = [next(i for i in scenarios[n]["interpretations"]
                    if i["subject_id"] == provenance["subject_id"])
               for n in provenance["scenarios"]]
    checks.append(_check("interpretations of the same subject share subject_id", 1,
                         len({r["subject_id"] for r in records})))
    checks.append(_check("interpretations of the same subject have distinct interpretation_id",
                         len(records), len({r["interpretation_id"] for r in records})))

    for name, want in expected["alternative_patterns"].items():
        (assessment,) = [x for x in scenarios[name]["eligibility"]
                         if x["outcome"] == "semantic_investigation_required"]
        patterns = assessment["alternative_pattern_assessment"]["patterns"]
        checks.append(_check(f"{name}: alternative patterns", want, {
            "detected": [p["pattern_id"] for p in patterns if p["detected"]],
            "relationships": sorted(r["id"] for p in patterns for r in p["relationships"])}))
        interpretation = next(i for i in scenarios[name]["interpretations"]
                              if i["interpretation_id"] == assessment["interpretation_id"])
        checks.append(_check(f"{name}: direct relationship still potentially missing",
                             "potential_missing_relationship", interpretation["classification"]))

    for name, want in expected["revalidation"].items():
        result = revalidations[name]["result"]
        checks.append(_check(f"{name}: revalidation", want, {
            "status": result["status"],
            "failed_checks_include": [c for c in want["failed_checks_include"]
                                      if c in result["failed_checks"]]}))

    truth = spec["ground_truth"]["architectural_omission"]
    omission = [p for s in scenarios.values() if s["condition"] == truth["condition"]
                and s["scenario"].startswith("B-") for p in s["proposals"]]
    checks.append(_check("architectural omission: proposal matches the removed relationship",
                         [{"type": truth["type"], "source_ea_id": truth["source"],
                           "target_ea_id": truth["target"]}],
                         [{k: p["relationship"][k] for k in ("type", "source_ea_id",
                                                             "target_ea_id")}
                          for p in omission]))

    all_proposals = [p for s in scenarios.values() for p in s["proposals"]]
    checks.append(_check("every proposal is pending review", True, all(
        p["review"]["status"] == "pending" and p["review"]["semantic_review_required"]
        for p in all_proposals)))

    for key in ("potentially_exposed", "information_gaps"):
        for name, want in expected[key].items():
            outputs = conditions[name]
            observed = (sorted(r["target_ea_id"] for r in outputs["interpretations"]
                               ["interpretations"]
                               if r["type"] == "potentially_exposed" and r["status"] == "current")
                        if key == "potentially_exposed" else
                        [g["kind"] for g in outputs["dto-skeleton"]["information_gaps"]])
            checks.append(_check(f"{name}: {key.replace('_', ' ')}", want, observed))
    for name, outputs in conditions.items():
        checks.append(_check(f"{name}: unchanged by discrepancy detection",
                             {k: True for k in outputs["integrity"]},
                             {k: v["unchanged"] for k, v in outputs["integrity"].items()}))
    return checks
