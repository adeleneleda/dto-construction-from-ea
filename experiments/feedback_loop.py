"""Run the corrective architectural feedback loop (Checkpoint 4), compare its conditions and evaluate them.

Mechanism (given the experiment's inputs only, never ground truth or
expected outcomes):
  build_condition()        Activities 1-3 (experiments.feedback_conditions,
                           unchanged) plus interpretation, eligibility and
                           proposal generation for one EA model
  run_feedback()           validation, the declared simulated review, and
                           application (feedback.application) to a new model
  validate_bindings()      the existing binding validators against the
                           reconstructed DTO
  run_negative_controls()  application attempts that must be refused

Outputs only:
  summarise_condition(), compare_conditions(), compare_models() and
  build_trace() look at generated artefacts.

evaluate_feedback_loop() is the only function that reads expected outcomes.
compare_models() and evaluate_feedback_loop() are the only ones that read
the ground truth (the relationship removed in exp-01) or the reference model
next to the corrected one.
"""

import copy
import difflib
import json
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import asdict, replace
from pathlib import Path

from archimate.archi_file import XSI_TYPE, load_model, strip_prefix
from archimate.model_update import add_relationship
from experiments.conditions import write_json
from experiments.feedback_conditions import run_feedback_condition
from experiments.model_variant import read_model_text, remove_relationship, write_model_text
from experiments.proposal_conditions import _analyse
from feedback.application import APPLIED, ApplicationContext, apply_proposal
from feedback.config import config_fingerprint, load_feedback_config, load_semantic_rule
from feedback.proposal_validation import validate_proposal, with_validation
from feedback.proposals import generate_proposals, proposal_record_id
from feedback.review import ACCEPTED, REJECTED, make_review_decision, review_record_id
from fingerprint import content_fingerprint, sha256_of
from ingest_events import read_events
from runtime.binding import load_binding
from runtime.evidence import EvidenceStore
from runtime.evidence_assessment import assess_evidence
from runtime.invocation import InvocationValidator, load_observation_binding, register_all
from runtime.validator import BindingValidator

CORRECTED = "corrected"
# Negative-control keys whose values are input files.
FILE_KEYS = ("review_for_other_proposal", "semantic_rule", "invocation_binding",
             "additional_events")
POTENTIALLY_EXPOSED = "potentially_exposed"


class FeedbackLoopError(ValueError):
    """The feedback loop cannot continue as declared."""


# --- Mechanism ---------------------------------------------------------------

def _register(events, binding, feedback, scope, skeleton):
    store = EvidenceStore()
    register_all(events, InvocationValidator(binding, feedback, scope, skeleton), store)
    return store.versions()


def build_condition(name, model_path, spec, out_dir, write=True):
    """Construct the DTO from model_path with the unchanged method, replay the
    shared evidence, and run interpretation, eligibility and generation.
    Writes <out_dir>/<name>/<name>-*.json (the existing file naming, so the
    skeleton records the same scope file name as in Checkpoints 1-3)."""
    shared = spec["shared"]
    directory = Path(out_dir) / name
    outputs = run_feedback_condition(model_path, shared, directory, name)
    feedback = load_feedback_config(shared["feedback"])
    binding = load_observation_binding(shared["invocation_binding"])
    events = list(read_events(shared["invocation_events"]))
    scope, skeleton = outputs["selected-scope"], outputs["dto-skeleton"]
    analysis = _analyse(model_path, scope, skeleton, feedback, binding, events, shared["as_of"])
    if analysis["interpretations"] != outputs["dependency-interpretations"]["interpretations"]:
        raise FeedbackLoopError(f"{name}: the analysis does not reproduce the condition's "
                                f"dependency interpretations")
    registry, generation = generate_proposals(analysis["assessments"],
                                              analysis["interpretations"], feedback)
    proposals = list(registry)
    if write:
        write_json(directory / f"{name}-evidence-assessment.json",
                   assess_evidence(analysis["records"], shared["as_of"]).to_dict())
        write_json(directory / f"{name}-proposal-eligibility.json",
                   {"as_of": shared["as_of"], "assessments": analysis["assessments"]})
        write_json(directory / f"{name}-architectural-change-proposals.json", {
            "note": "Candidate modifications generated in this condition, pending review.",
            "proposals": proposals, "generation": generation})
    return {"name": name, "model_path": str(model_path), "outputs": outputs,
            "feedback": feedback, "binding": binding, "events": events, "analysis": analysis,
            "proposals": proposals, "generation": generation}


def _context(condition, records=None, validations=(), change_records=(), feedback=None,
             binding=None, interpretations=None, assessments=None, model_path=None):
    outputs, analysis = condition["outputs"], condition["analysis"]
    return ApplicationContext(
        model_path=model_path or condition["model_path"],
        scope=outputs["selected-scope"], skeleton=outputs["dto-skeleton"],
        feedback=feedback or condition["feedback"], binding=binding or condition["binding"],
        records=tuple(analysis["records"] if records is None else records),
        interpretations=tuple(analysis["interpretations"] if interpretations is None
                              else interpretations),
        assessments=tuple(analysis["assessments"] if assessments is None else assessments),
        validations=tuple(validations), change_records=tuple(change_records))


def _validate(proposal, condition, as_of, records=None):
    a, o = condition["analysis"], condition["outputs"]
    return validate_proposal(proposal, a["interpretations"], a["assessments"],
                             a["records"] if records is None else records, condition["binding"],
                             condition["feedback"], o["selected-scope"], o["dto-skeleton"],
                             a["context"], as_of)


def run_feedback(spec, condition, out_dir):
    """Validate the condition's proposal, record the declared simulated review,
    and apply the proposal to a new model version. Writes <out_dir>/feedback/."""
    declared = spec["feedback"]
    if len(condition["proposals"]) != 1:
        raise FeedbackLoopError(f"The simulated review is declared for exactly one proposal; "
                                f"{condition['name']} generated {len(condition['proposals'])}")
    (proposal,) = condition["proposals"]
    initial = _validate(proposal, condition, declared["initial_validation_at"])
    review = make_review_decision(proposal, initial, **declared["simulated_review"])
    context = _context(condition, validations=(initial,))
    output = Path(out_dir) / CORRECTED / declared["corrected_model"]
    result, change, application_validation = apply_proposal(
        proposal, review, context, declared["applied_at"], output)

    directory = Path(out_dir) / "feedback"
    write_json(directory / "architectural-change-proposals.json", {
        "note": "The proposal the simulated review accepted, with its validation at generation.",
        "proposals": [with_validation(proposal, initial)]})
    write_json(directory / "initial-validation.json", initial)
    write_json(directory / "review-decision.json", review)
    write_json(directory / "application-evidence-assessment.json",
               assess_evidence(context.records, declared["applied_at"]).to_dict())
    write_json(directory / "application-validation.json", application_validation)
    write_json(directory / "application-result.json", result)
    if change:
        write_json(directory / "architectural-change-record.json", change)
    return {"proposal": proposal, "initial_validation": initial, "review": review,
            "context": context, "result": result, "change": change,
            "application_validation": application_validation, "corrected_model": output}


def validate_bindings(spec, predecessor, condition):
    """Revalidate the shared bindings against a (reconstructed) DTO with the
    existing validators. Bindings name EA element ids, not model versions, so
    they are reused unchanged when they validate."""
    shared = spec["shared"]
    scope, skeleton = condition["outputs"]["selected-scope"], condition["outputs"]["dto-skeleton"]
    previous = predecessor["outputs"]

    def construction(outputs):
        return {"model_sha256": outputs["selected-scope"]["source"]["sha256"],
                "construction_id": outputs["dto-skeleton"]["construction_id"],
                "selected_scope_fingerprint": content_fingerprint(outputs["selected-scope"]),
                "dto_skeleton_fingerprint": content_fingerprint(outputs["dto-skeleton"])}

    entries = []
    for kind, path, validate in (
            ("health_observation", shared["binding"],
             lambda b: asdict(BindingValidator(b, scope, skeleton).ea_reference)),
            ("invocation_observation", shared["invocation_binding"],
             lambda b: {"anchor": InvocationValidator(
                 b, condition["feedback"], scope, skeleton).anchor_id})):
        binding = (load_binding if kind == "health_observation" else
                   load_observation_binding)(path)
        try:
            target, status, error = validate(binding), "valid", None
        except ValueError as e:
            target, status, error = None, "invalid", str(e)
        content = asdict(binding)
        entries.append({
            "kind": kind, "binding_id": binding.id, "file": Path(path).name,
            "file_sha256": sha256_of(path), "fingerprint": config_fingerprint(binding),
            "model_version_references": [k for k in ("model_sha256", "model_id", "construction_id")
                                         if k in json.dumps(content)],
            "status": status, "error": error, "validated_target": target,
            "treatment": "reused_unchanged_revalidated" if status == "valid" else "invalid",
            "identity_mappings": content.get("identity_mappings") or [content.get("identity")],
        })
    return {
        "construction": construction(condition["outputs"]),
        "predecessor_construction": construction(previous),
        "bindings": entries,
        "all_valid": all(e["status"] == "valid" for e in entries),
        "note": "The bindings refer to operational identities and EA element ids only, not to a "
                "model version or construction, so they are reused unchanged and revalidated "
                "against the reconstructed scope and skeleton by the existing validators "
                "(runtime.validator.BindingValidator, runtime.invocation.InvocationValidator). "
                "No binding was migrated or re-instantiated.",
    }


# --- Negative controls -------------------------------------------------------

def _variant(name, change, base_model, directory):
    """A model derived from base_model by one declared change, for a control."""
    text = read_model_text(base_model)
    if "remove_relationship" in change:
        text, _ = remove_relationship(text, change["remove_relationship"])
    else:
        add = change["add_relationship"]
        text = add_relationship(text, add["type"], f"id-control-{name}", add["source"],
                                add["target"])
    path = Path(directory) / f"{name}.archimate"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_model_text(path, text)
    return path


def _equivalent_count(model_path, relationship):
    _, _, rels = load_model(model_path)
    return len([r for r in rels if (r["type"], r["source"], r["target"]) == (
        relationship.get("type"), relationship.get("source_ea_id"),
        relationship.get("target_ea_id"))])


def run_control(name, control, spec, conditions, main, controls_dir):
    """One application attempt with the declared change to the main inputs.
    controls_dir: a scratch directory for derived models and attempted outputs."""
    declared = spec["feedback"]
    base = conditions[declared["proposal_from"]]
    proposal = copy.deepcopy(main["proposal"])
    review, validations = main["review"], [main["initial_validation"]]
    condition, records = base, None
    feedback, binding, model_path = base["feedback"], base["binding"], None
    applied_at = declared["applied_at"]
    change_records, serialise, extra = [], None, {}
    controls_dir = Path(controls_dir)

    if control.get("embedded_review_status"):
        proposal["review"] = {**proposal["review"], "status": control["embedded_review_status"],
                              "practitioner_approval": control["embedded_review_status"]}
    if "alter_proposal" in control or "alter_relationship" in control:
        proposal.update(copy.deepcopy(control.get("alter_proposal", {})))
        proposal["relationship"] = {**proposal["relationship"],
                                    **control.get("alter_relationship", {})}
        if control.get("recompute_proposal_id"):
            proposal["proposal_id"] = proposal_record_id(proposal)
    if control.get("review") == "none":
        review = None
    elif control.get("review") == REJECTED:
        review = make_review_decision(
            main["proposal"], main["initial_validation"], decision=REJECTED,
            reviewer_id=main["review"]["reviewer_id"], review_type=main["review"]["review_type"],
            reviewed_at=main["review"]["reviewed_at"],
            semantic_assessment="rejected_for_controlled_experiment",
            rationale="Simulated rejection declared by the negative control.")
    if "alter_review" in control:
        review = {**review, **control["alter_review"]}
        if control.get("recompute_review_id"):
            review["review_decision_id"] = review_record_id(review)
    if "review_for_other_proposal" in control:
        events = list(read_events(control["review_for_other_proposal"]))
        o = base["outputs"]
        other_analysis = _analyse(base["model_path"], o["selected-scope"], o["dto-skeleton"],
                                  base["feedback"], base["binding"], events, spec["shared"]["as_of"])
        registry, _ = generate_proposals(other_analysis["assessments"],
                                         other_analysis["interpretations"], base["feedback"])
        (other,) = list(registry)
        other_validation = validate_proposal(
            other, other_analysis["interpretations"], other_analysis["assessments"],
            other_analysis["records"], base["binding"], base["feedback"], o["selected-scope"],
            o["dto-skeleton"], other_analysis["context"], spec["shared"]["as_of"])
        review = make_review_decision(other, other_validation, **declared["simulated_review"])
        validations.append(other_validation)
        extra["other_proposal"] = {"proposal_id": other["proposal_id"],
                                   "candidate_key": other["candidate_key"],
                                   "supporting_evidence_ids":
                                       other["support"]["supporting_evidence_ids"]}

    if "condition" in control:
        condition = conditions[control["condition"]]
    if "model_variant" in control:
        path = _variant(name, control["model_variant"], base["model_path"],
                        controls_dir / "models")
        condition = build_condition(name, path, spec, controls_dir / "conditions", write=False)
        extra["derived_model"] = {"derived_from": Path(base["model_path"]).name,
                                  "change": control["model_variant"], "sha256": sha256_of(path),
                                  "retained": False,
                                  "note": "Regenerated from the specification on every run."}
    if "context_model" in control:
        model_path = conditions[control["context_model"]]["model_path"]
    if "semantic_rule" in control:
        feedback = replace(feedback, semantic_rule=load_semantic_rule(control["semantic_rule"]))
    if "invocation_binding" in control:
        binding = load_observation_binding(control["invocation_binding"])
    if "proposal_policy_change" in control:
        changes = {k: tuple(v) if isinstance(v, list) else v
                   for k, v in control["proposal_policy_change"].items()}
        feedback = replace(feedback, proposal_policy=replace(feedback.proposal_policy, **changes))
    if condition is not base or "additional_events" in control:
        events = list(base["events"]) + (list(read_events(control["additional_events"]))
                                         if "additional_events" in control else [])
        o = condition["outputs"]
        records = _register(events, base["binding"], base["feedback"], o["selected-scope"],
                            o["dto-skeleton"])
    if "remove_evidence" in control:
        records = [r for r in (records or base["analysis"]["records"])
                   if r.id not in control["remove_evidence"]]
    if control.get("change_records") == "main":
        change_records = [main["change"]]
    if control.get("serialise_fault") == "truncate":
        def serialise(text):
            return text[: len(text) // 2]

    # The retained interpretations and assessments are the ones the proposal cites.
    context = _context(condition, records=records, validations=validations,
                       change_records=change_records, feedback=feedback, binding=binding,
                       interpretations=base["analysis"]["interpretations"],
                       assessments=base["analysis"]["assessments"], model_path=model_path)
    output = controls_dir / name / declared["corrected_model"]
    before = _equivalent_count(context.model_path, main["proposal"]["relationship"])
    result, change, validation = apply_proposal(proposal, review, context, applied_at, output,
                                                serialise=serialise)
    record = {
        "control": name,
        "description": control.get("description"),
        "changes": {k: ({"file": Path(v).name, "sha256": sha256_of(v)} if k in FILE_KEYS else v)
                    for k, v in control.items() if k != "description"},
        "originating_model": {"file": Path(context.model_path).name,
                              "sha256": result["originating_model"]["sha256_before"]},
        "proposal_id": proposal.get("proposal_id"),
        "original_proposal_id": main["proposal"]["proposal_id"],
        "proposal_id_changed": proposal.get("proposal_id") != main["proposal"]["proposal_id"],
        "review_decision": review,
        "outcome": result["outcome"],
        "application_result": result,
        "application_validation_failed_checks": validation["failed_checks"] if validation else [],
        "originating_model_unchanged": result["originating_model"]["unchanged"],
        "model_published": output.exists(),
        "change_record_created": change is not None,
        "equivalent_relationships_in_originating_model": {
            "before": before,
            "after": _equivalent_count(context.model_path, main["proposal"]["relationship"])},
        **extra,
    }

    if "historical_validation_at" in control:
        historical = validate_proposal(
            proposal, list(context.interpretations), list(context.assessments),
            list(context.records), context.binding, context.feedback, context.scope,
            context.skeleton, condition["analysis"]["context"], control["historical_validation_at"])
        record["historical_validation"] = {
            "validated_as_of": historical["validated_as_of"], "status": historical["status"],
            "failed_checks": historical["failed_checks"], "validation_id":
                historical["validation_id"]}
    if control.get("revised_proposal"):
        late = list(read_events(control["additional_events"])) \
            if "additional_events" in control else []
        record["revised_proposal"] = _revised_proposal(condition, context, late, review,
                                                       applied_at, controls_dir / name, main)
    return record


def _revised_proposal(condition, context, late_events, original_review, applied_at, directory,
                      main):
    """Reassess the evidence known at applied_at with the existing mechanism,
    and show that the original acceptance does not authorise the revision."""
    o = condition["outputs"]
    analysis = _analyse(condition["model_path"], o["selected-scope"], o["dto-skeleton"],
                        context.feedback, context.binding,
                        list(condition["events"]) + late_events, applied_at)
    registry, _ = generate_proposals(analysis["assessments"], analysis["interpretations"],
                                     context.feedback)
    revised = [p for p in registry if p["candidate_key"] == main["proposal"]["candidate_key"]]
    if len(revised) != 1:
        return {"generated": False, "proposals": len(revised)}
    (revised,) = revised
    validation = validate_proposal(revised, analysis["interpretations"], analysis["assessments"],
                                   analysis["records"], context.binding, context.feedback,
                                   o["selected-scope"], o["dto-skeleton"], analysis["context"],
                                   applied_at)
    revised_context = replace(context, interpretations=tuple(analysis["interpretations"]),
                              assessments=tuple(analysis["assessments"]),
                              records=tuple(analysis["records"]),
                              validations=(*context.validations, validation))
    attempts = {}
    for label, review in (("with_original_review", original_review), ("without_review", None)):
        result, _, _ = apply_proposal(revised, review, revised_context, applied_at,
                                      directory / f"revised-{label}.archimate")
        attempts[label] = {"outcome": result["outcome"], "rationale": result["rationale"],
                           "model_published": (directory / f"revised-{label}.archimate").exists(),
                           "application_id": result["application_id"]}
    return {
        "generated": True,
        "proposal": with_validation(revised, validation),
        "validation": validation,
        "same_candidate_key": revised["candidate_key"] == main["proposal"]["candidate_key"],
        "same_proposal_id": revised["proposal_id"] == main["proposal"]["proposal_id"],
        "application_attempts": attempts,
        "review_status": "pending: the revised proposal needs its own review",
    }


def run_negative_controls(spec, conditions, main):
    """Every control's application attempt. Derived models and attempted
    outputs go to a scratch directory that is removed afterwards: a refused
    application publishes nothing, and its result records what happened."""
    with tempfile.TemporaryDirectory() as scratch:
        return {name: run_control(name, control, spec, conditions, main, scratch)
                for name, control in spec["negative_controls"].items()}


# --- Outputs only: summaries, comparisons, trace ------------------------------

def focal_relationship(proposal):
    """The relationship the feedback is about, as the generated proposal states it."""
    rel = proposal["relationship"]
    return {"type": rel["type"], "source_ea_id": rel["source_ea_id"],
            "target_ea_id": rel["target_ea_id"]}


def summarise_condition(condition, focal):
    o = condition["outputs"]
    scope = o["selected-scope"]
    _, _, rels = load_model(condition["model_path"])
    focal_ids = sorted(r["id"] for r in rels if (r["type"], r["source"], r["target"]) == (
        focal["type"], focal["source_ea_id"], focal["target_ea_id"]))
    exposed = {r["target_ea_id"]: r["supporting_relationship_id"]
               for r in o["interpretations"]["interpretations"]
               if r["type"] == POTENTIALLY_EXPOSED and r["status"] == "current"}
    dependency = {r["subject_id"]: {
        "classification": r["classification"],
        "selected_scope_relationship_ids":
            (r["relationship_assessment"] or {}).get("selected_scope_relationship_ids"),
        "originating_ea_relationship_ids":
            (r["relationship_assessment"] or {}).get("originating_ea_relationship_ids"),
        "supporting_evidence_ids": r["supporting_evidence_ids"],
        "interpretation_id": r["interpretation_id"]}
        for r in condition["analysis"]["interpretations"]}
    focal_subject = next((r["subject_id"] for r in condition["analysis"]["interpretations"]
                          if r["architectural_subjects"].get("service_ea_id") ==
                          focal["source_ea_id"]
                          and r["architectural_subjects"].get("process_ea_id") ==
                          focal["target_ea_id"]), None)
    return {
        "model": {"file": Path(condition["model_path"]).name,
                  "sha256": scope["source"]["sha256"]},
        "focal_relationship_ids": focal_ids,
        "focal_relationship_present": bool(focal_ids),
        "focal_target_in_scope": any(e["id"] == focal["target_ea_id"] for e in scope["elements"]),
        "selected_elements": len(scope["elements"]),
        "selected_relationships": len(scope["relationships"]),
        "selected_element_ids": sorted(e["id"] for e in scope["elements"]),
        "selected_relationship_ids": sorted(r["id"] for r in scope["relationships"]),
        "potentially_exposed": sorted(exposed),
        "exposure_support": dict(sorted(exposed.items())),
        "focal_exposure_established": focal["target_ea_id"] in exposed,
        # One service instance is bound to the anchor; its state at as_of.
        "health_state": next(iter(s["value"] for s in o["evidence"]["state_at_as_of"]), None)
        if len(o["evidence"]["state_at_as_of"]) == 1 else
        [s["value"] for s in o["evidence"]["state_at_as_of"]],
        "focal_subject": focal_subject,
        "focal_dependency": dependency.get(focal_subject, {}).get("classification"),
        "dependency_interpretations": dependency,
        "eligibility": {a["subject_id"]: a["outcome"]
                        for a in condition["analysis"]["assessments"]},
        "corrective_proposals": len(condition["proposals"]),
        "proposals": [{"proposal_id": p["proposal_id"], "relationship": focal_relationship(p),
                       "supporting_evidence_ids": p["support"]["supporting_evidence_ids"]}
                      for p in condition["proposals"]],
        "skeleton": {"construction_id": o["dto-skeleton"]["construction_id"],
                     "fingerprint": content_fingerprint(o["dto-skeleton"]),
                     "source_model_sha256": o["dto-skeleton"]["source"]["model_sha256"]},
    }


ROWS = (("focal_relationship_present", "Direct focal relationship in the EA model"),
        ("focal_target_in_scope", "Focal target in selected scope"),
        ("selected_elements", "Selected elements"),
        ("selected_relationships", "Selected relationships"),
        ("potentially_exposed", "Potential exposure targets"),
        ("focal_exposure_established", "Focal exposure established"),
        ("health_state", "Health state at as_of"),
        ("focal_dependency", "Focal dependency interpretation"),
        ("corrective_proposals", "New corrective proposals"))


def compare_conditions(summaries, focal, as_of):
    names = list(summaries)
    return {
        "as_of": as_of,
        "focal_relationship": focal,
        "focal_relationship_source": "the relationship of the generated corrective proposal",
        "table": [{"property": key, "label": label,
                   **{n: summaries[n][key] for n in names}} for key, label in ROWS],
        "conditions": summaries,
    }


def _views(path):
    root = ET.parse(path).getroot()
    views = [el for el in root.iter("element")
             if strip_prefix(el.get(XSI_TYPE)).endswith("DiagramModel")]
    return {v.get("id"): ET.canonicalize(ET.tostring(v, "unicode"), strip_text=True)
            for v in views}


def _concept_diff(a, b):
    _, na, _ = load_model(a)
    _, nb, _ = load_model(b)
    return {"only_in_first": sorted(set(na) - set(nb)), "only_in_second": sorted(set(nb) - set(na)),
            "changed": sorted(i for i in set(na) & set(nb) if na[i] != nb[i]),
            "in_both": len(set(na) & set(nb))}


def _triples(path):
    _, nodes, rels = load_model(path)
    elements = sorted((i, n["type"], n["name"]) for i, n in nodes.items()
                      if not n["type"].endswith("Relationship"))
    return elements, sorted((r["type"], r["source"], r["target"]) for r in rels)


def compare_models(spec, models, change, ground_truth=None):
    """models: name -> path. Formatting versus semantic differences between the
    three model versions, and (for evaluation) the applied relationship against
    the removed one."""
    experimental, corrected, reference = (models["experimental"], models[CORRECTED],
                                          models["reference"])
    exp_text, cor_text = read_model_text(experimental), read_model_text(corrected)
    newline = "\r\n" if "\r\n" in exp_text else "\n"
    exp_lines, cor_lines = exp_text.split(newline), cor_text.split(newline)
    diff = [line for line in difflib.unified_diff(exp_lines, cor_lines, lineterm="", n=0)
            if line[:1] in "+-" and not line.startswith(("+++", "---"))]
    added = [line[1:] for line in diff if line.startswith("+")]
    removed = [line[1:] for line in diff if line.startswith("-")]
    exp_model, _, _ = load_model(experimental)
    cor_model, _, _ = load_model(corrected)
    ref_elements, ref_triples = _triples(reference)
    cor_elements, cor_triples = _triples(corrected)
    exp_views, cor_views, ref_views = _views(experimental), _views(corrected), _views(reference)
    applied = change["applied_relationship"]
    comparison = {
        "models": {name: {"file": Path(p).name, "model_id": load_model(p)[0]["id"],
                          "sha256": sha256_of(p)} for name, p in models.items()},
        "experimental_to_corrected": {
            "concepts": _concept_diff(experimental, corrected),
            "model_id_preserved": exp_model["id"] == cor_model["id"],
            "metadata_preserved": (exp_model["name"] == cor_model["name"]),
            "text": {"lines_removed": len(removed),
                     "lines_added": len(added), "added_lines": added,
                     "line_endings_preserved": ("\r\n" in cor_text) == ("\r\n" in exp_text)},
            "views_unchanged": exp_views == cor_views,
            "view_count": len(cor_views),
        },
        "reference_to_corrected": {
            "concepts": _concept_diff(reference, corrected),
            "elements_equal": ref_elements == cor_elements,
            "relationship_triples_equal": ref_triples == cor_triples,
            "views_differing": sorted(v for v in set(ref_views) | set(cor_views)
                                      if ref_views.get(v) != cor_views.get(v)),
            "note": "Compared semantically (element ids, types and names; relationship type, "
                    "source and target), not by relationship id or bytes.",
        },
    }
    if ground_truth is not None:
        removed = ground_truth["removed_relationship"]
        comparison["ground_truth_comparison"] = {
            "evaluation_only": True,
            "removed_relationship": removed,
            "applied_relationship": {k: applied[k] for k in
                                     ("relationship_id", "type", "source_ea_id", "target_ea_id")},
            "applied_matches_removed_relationship": (applied["type"], applied["source_ea_id"],
                                                     applied["target_ea_id"]) ==
                                                    (removed["type"], removed["source"],
                                                     removed["target"]),
            "applied_id_differs_from_removed_id": applied["relationship_id"] != removed["id"],
            "removed_view_connection_restored":
                ground_truth["removed_view_connection"] in cor_text,
        }
    return comparison


def _find(value, key, wanted):
    """The first dict in a JSON value whose key equals wanted, or None."""
    if isinstance(value, dict):
        if value.get(key) == wanted:
            return value
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            found = _find(item, key, wanted)
            if found is not None:
                return found
    return None


def build_trace(out_dir, focal):
    """The end-to-end trace, from the files written, with every reference resolved."""
    out = Path(out_dir)

    def load(rel):
        return json.loads((out / rel).read_text(encoding="utf-8"))

    references = []

    def ref(step, artefact, key, value, source=None):
        if artefact.endswith(".archimate"):
            _, nodes, _ = load_model(out / artefact)
            resolved = value in nodes
        else:
            resolved = _find(load(artefact), key, value) is not None
        references.append({"step": step, "artefact": artefact, "field": key, "value": value,
                           "referenced_from": source, "resolved": resolved})
        return value

    change = load("feedback/architectural-change-record.json")
    result = load("feedback/application-result.json")
    review = load("feedback/review-decision.json")
    (proposal,) = load("feedback/architectural-change-proposals.json")["proposals"]
    rel_id = change["applied_relationship"]["relationship_id"]
    support = proposal["support"]

    # Backwards: from the new relationship to the invocation observations.
    backward = []
    backward.append({"step": "updated EA model", "relationship_id": ref(
        "updated EA model", "corrected/corrected-ea-model.archimate", "id", rel_id,
        "feedback/architectural-change-record.json"),
        "model_sha256": change["updated_model"]["sha256"]})
    backward.append({"step": "applied change record", "change_id": ref(
        "applied change record", "feedback/architectural-change-record.json", "change_id",
        change["change_id"], "feedback/application-result.json"),
        "predecessor_sha256": change["originating_model"]["sha256"],
        "successor_sha256": change["updated_model"]["sha256"]})
    backward.append({"step": "application result", "application_id": ref(
        "application result", "feedback/application-result.json", "application_id",
        result["application_id"]), "outcome": result["outcome"]})
    backward.append({"step": "application-time validation", "validation_id": ref(
        "application-time validation", "feedback/application-validation.json", "validation_id",
        change["application_validation_id"], "feedback/architectural-change-record.json")})
    backward.append({"step": "explicit review", "review_decision_id": ref(
        "explicit review", "feedback/review-decision.json", "review_decision_id",
        change["review_decision_id"], "feedback/architectural-change-record.json"),
        "decision": review["decision"], "review_type": review["review_type"]})
    backward.append({"step": "initial validation", "validation_id": ref(
        "initial validation", "feedback/initial-validation.json", "validation_id",
        review["supporting_validation_id"], "feedback/review-decision.json")})
    backward.append({"step": "architectural change proposal", "proposal_id": ref(
        "architectural change proposal", "feedback/architectural-change-proposals.json",
        "proposal_id", change["proposal_id"], "feedback/architectural-change-record.json")})
    backward.append({"step": "eligibility and alternative-pattern assessment", "assessment_id": ref(
        "eligibility assessment", "experimental/experimental-proposal-eligibility.json", "assessment_id",
        support["eligibility_assessment_id"], "feedback/architectural-change-proposals.json")})
    backward.append({"step": "discrepancy interpretation (semantic rule, identity resolution)",
                     "interpretation_id": ref(
                         "discrepancy interpretation", "experimental/experimental-dependency-interpretations.json",
                         "interpretation_id", support["interpretation_id"],
                         "feedback/architectural-change-proposals.json"),
                     "classification": support["interpretation_classification"],
                     "semantic_rule": proposal["semantic_rule"]})
    for evidence_id, fp in zip(support["supporting_evidence_ids"],
                               support["supporting_payload_fingerprints"]):
        backward.append({"step": "conflict-aware evidence assessment", "evidence_id": ref(
            "evidence assessment", "experimental/experimental-evidence-assessment.json", "payload_fingerprint",
            fp, "feedback/architectural-change-proposals.json"), "evidence_id_": evidence_id})
        backward.append({"step": "accepted invocation observation", "evidence_id": ref(
            "invocation observation", "experimental/experimental-invocation-evidence.json", "id", evidence_id,
            "feedback/architectural-change-proposals.json")})

    # Forwards: from the change to the restored interpretations.
    scope = load("corrected/corrected-selected-scope.json")
    skeleton = load("corrected/corrected-dto-skeleton.json")
    health = load("corrected/corrected-interpretations.json")
    dependency = load("corrected/corrected-dependency-interpretations.json")
    finding = next(r for r in health["interpretations"]
                   if r["type"] == POTENTIALLY_EXPOSED and r["target_ea_id"] == focal["target_ea_id"])
    documented = next(r for r in dependency["interpretations"]
                      if r["architectural_subjects"].get("process_ea_id") == focal["target_ea_id"])
    eligibility = load("corrected/corrected-proposal-eligibility.json")["assessments"]
    forward = [
        {"step": "selected architectural subset", "relationship_id": ref(
            "selected scope", "corrected/corrected-selected-scope.json", "id", rel_id),
         "source_model_sha256": scope["source"]["sha256"],
         "matches_updated_model": scope["source"]["sha256"] == change["updated_model"]["sha256"]},
        {"step": "reconstructed skeleton", "relationship_id": ref(
            "reconstructed skeleton", "corrected/corrected-dto-skeleton.json", "relationship_id", rel_id),
         "source_model_sha256": skeleton["source"]["model_sha256"],
         "matches_updated_model":
             skeleton["source"]["model_sha256"] == change["updated_model"]["sha256"]},
        {"step": "revalidated bindings", "bindings": [
            ref("binding validation", "corrected/corrected-binding-validation.json", "binding_id", b["binding_id"])
            for b in load("corrected/corrected-binding-validation.json")["bindings"]]},
        {"step": "replayed health evidence and state", "state_assertion_id": ref(
            "health state", "corrected/corrected-evidence.json", "id", finding["supporting_state_assertion_id"],
            "corrected/corrected-interpretations.json"),
         "evidence_ids": [ref("health evidence", "corrected/corrected-evidence.json", "id", e,
                              "corrected/corrected-interpretations.json")
                          for e in finding["supporting_evidence_ids"]]},
        {"step": "restored exposure finding", "interpretation": ref(
            "exposure finding", "corrected/corrected-interpretations.json", "id", finding["id"]),
         "target_ea_id": finding["target_ea_id"],
         "supporting_relationship_id": finding["supporting_relationship_id"],
         "supported_by_applied_relationship": finding["supporting_relationship_id"] == rel_id},
        {"step": "updated dependency interpretation", "interpretation_id": ref(
            "dependency interpretation", "corrected/corrected-dependency-interpretations.json",
            "interpretation_id", documented["interpretation_id"]),
         "classification": documented["classification"],
         "selected_scope_relationship_ids":
             documented["relationship_assessment"]["selected_scope_relationship_ids"],
         "historical_interpretation_id": ref(
             "historical interpretation", "experimental/experimental-dependency-interpretations.json",
             "interpretation_id", support["interpretation_id"])},
        {"step": "updated proposal eligibility", "assessment_id": ref(
            "updated eligibility", "corrected/corrected-proposal-eligibility.json", "assessment_id",
            next(a["assessment_id"] for a in eligibility
                 if a["interpretation_id"] == documented["interpretation_id"])),
         "outcome": next(a["outcome"] for a in eligibility
                         if a["interpretation_id"] == documented["interpretation_id"]),
         "new_proposals": len(load("corrected/corrected-architectural-change-proposals.json")["proposals"]),
         "historical_proposal_change_id": change["change_id"]},
    ]
    return {
        "note": "Every reference is looked up in the artefact named; resolved is false if it is "
                "not found there.",
        "applied_relationship_id": rel_id,
        "backward_from_applied_relationship": backward,
        "forward_to_updated_interpretations": forward,
        "references": references,
        "all_resolved": all(r["resolved"] for r in references),
    }


# --- Evaluation: the only place expected outcomes are read --------------------

def _check(name, expected, observed):
    return {"check": name, "expected": expected, "observed": observed,
            "passed": expected == observed}


def evaluate_feedback_loop(spec, summaries, main, models_comparison, bindings, replay,
                           reconstruction, trace, controls, originals_unchanged):
    expected = spec["expected_outcomes"]
    checks = []
    for name, want in expected["conditions"].items():
        observed = {k: summaries[name][k] for k in want}
        checks.append(_check(f"{name}: condition outcomes", want, observed))

    corrected = summaries[CORRECTED]
    change = main["change"] or {}
    applied_id = (change.get("applied_relationship") or {}).get("relationship_id")
    want = expected["selected_scope"][CORRECTED]
    checks.append(_check("corrected: selected elements", want["elements"],
                         corrected["selected_element_ids"]))
    checks.append(_check("corrected: selected relationships besides the applied one",
                         want["relationships_besides_applied"],
                         [r for r in corrected["selected_relationship_ids"] if r != applied_id]))
    checks.append(_check("corrected: applied relationship selected", True,
                         applied_id in corrected["selected_relationship_ids"]))

    proposal, want = main["proposal"], expected["proposal"]
    checks.append(_check("proposal", want, {
        "feedback_type": proposal["feedback_type"], "operation": proposal["operation"],
        "relationship": focal_relationship(proposal),
        "supporting_evidence_ids": proposal["support"]["supporting_evidence_ids"],
        "initial_validation": main["initial_validation"]["status"]}))
    checks.append(_check("review", expected["review"], {
        "decision": main["review"]["decision"], "review_type": main["review"]["review_type"]}))
    checks.append(_check("review refers to the exact proposal", True,
                         main["review"]["proposal_id"] == proposal["proposal_id"]))
    checks.append(_check("application", expected["application"], {
        "outcome": main["result"]["outcome"],
        "application_validation": main["application_validation"]["status"],
        "originating_model_unchanged": main["result"]["originating_model"]["unchanged"]}))
    checks.append(_check("change record refers to proposal, review and validation", True,
                         change.get("proposal_id") == proposal["proposal_id"]
                         and change.get("review_decision_id") == main["review"]["review_decision_id"]
                         and change.get("application_validation_id") ==
                         main["application_validation"]["validation_id"]))

    exp_cor = models_comparison["experimental_to_corrected"]
    integrity = change.get("integrity_verification") or {}
    checks.append(_check("corrected model", expected["corrected_model"], {
        "model_id_preserved": exp_cor["model_id_preserved"],
        "concepts_added": len(exp_cor["concepts"]["only_in_second"]),
        "concepts_removed": len(exp_cor["concepts"]["only_in_first"]),
        "concepts_changed": len(exp_cor["concepts"]["changed"]),
        "equivalent_direct_relationships": len(corrected["focal_relationship_ids"]),
        "views_unchanged": exp_cor["views_unchanged"],
        "loads_with_existing_loader": bool(integrity.get("loader", {}).get("relationship_present"))}))
    checks.append(_check("corrected model: applied relationship is the added concept", [applied_id],
                         exp_cor["concepts"]["only_in_second"]))

    exposure = expected["exposure"]
    experimental = summaries["experimental"]
    checks.append(_check("exposure: focal finding supported by the applied relationship",
                         exposure["focal_supported_by_applied_relationship"],
                         corrected["exposure_support"].get(proposal["relationship"]
                                                           ["target_ea_id"]) == applied_id))
    checks.append(_check("exposure: other findings unchanged", exposure["unchanged_from_experimental"],
                         sorted(t for t, r in corrected["exposure_support"].items()
                                if experimental["exposure_support"].get(t) == r)))

    focal = corrected["dependency_interpretations"][corrected["focal_subject"]]
    checks.append(_check("dependency: corrected relationship is the applied one",
                         expected["dependency"]["corrected_relationship_is_applied"],
                         focal["selected_scope_relationship_ids"] == [applied_id]))
    checks.append(_check("dependency: historical experimental interpretation retained",
                         expected["dependency"]["historical_experimental_classification"],
                         experimental["focal_dependency"]))
    checks.append(_check("replay", expected["replay"], replay))
    treatments = {b["treatment"] for b in bindings["bindings"]}
    checks.append(_check("bindings", expected["bindings"], {
        "treatment": treatments.pop() if len(treatments) == 1 else "mixed",
        "all_valid": bindings["all_valid"]}))
    checks.append(_check("reconstruction", expected["reconstruction"], reconstruction))
    gt = models_comparison["ground_truth_comparison"]
    checks.append(_check("ground truth comparison", expected["ground_truth_comparison"],
                         {k: gt[k] for k in expected["ground_truth_comparison"]}))
    ref_cor = models_comparison["reference_to_corrected"]
    checks.append(_check("reference vs corrected (semantic)", expected["reference_vs_corrected"],
                         {k: ref_cor[k] for k in expected["reference_vs_corrected"]}))
    checks.append(_check("originating models unchanged", expected["originating_models_unchanged"],
                         originals_unchanged))
    checks.append(_check("trace resolves", expected["trace_resolved"], trace["all_resolved"]))

    checks.append(_check("negative controls: outcomes", expected["negative_controls"],
                         {n: c["outcome"] for n, c in controls.items()}))
    for name, wanted in expected["negative_control_failed_checks"].items():
        failed = controls[name]["application_validation_failed_checks"]
        checks.append(_check(f"negative control {name}: failed checks include", wanted,
                             [c for c in wanted if c in failed]))
    checks.append(_check("negative controls: no model published, originating models unchanged, "
                         "no change record, no added relationship",
                         {n: True for n in controls},
                         {n: (not c["model_published"] and c["originating_model_unchanged"]
                              and not c["change_record_created"]
                              and c["equivalent_relationships_in_originating_model"]["before"] ==
                              c["equivalent_relationships_in_originating_model"]["after"])
                          for n, c in controls.items()}))
    rejected = controls["rejected-proposal"]["review_decision"]
    checks.append(_check("negative controls: rejection retained", REJECTED,
                         (rejected or {}).get("decision")))
    late, want = controls["late-conflict"], expected["late_conflict"]
    revised = late.get("revised_proposal") or {}
    checks.append(_check("late conflict", want, {
        "historical_validation": late["historical_validation"]["status"],
        "application_validation": late["application_result"]["application_validation"]["status"],
        "revised_proposal_supporting_evidence_ids":
            ((revised.get("proposal") or {}).get("support") or {}).get("supporting_evidence_ids"),
        "revised_proposal_validation": (revised.get("validation") or {}).get("status"),
        "revised_proposal_with_original_review":
            revised.get("application_attempts", {}).get("with_original_review", {}).get("outcome"),
        "revised_proposal_without_review":
            revised.get("application_attempts", {}).get("without_review", {}).get("outcome")}))
    checks.append(_check("late conflict: revised proposal is distinct, same modification",
                         {"same_candidate_key": True, "same_proposal_id": False},
                         {"same_candidate_key": revised.get("same_candidate_key"),
                          "same_proposal_id": revised.get("same_proposal_id")}))
    return checks
