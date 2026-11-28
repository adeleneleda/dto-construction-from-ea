"""Semantic traceability evaluation of the corrective feedback loop (Checkpoint 5, REQ4).

The exp-04 trace (feedback-loop-trace.json) shows that references resolve.
This module checks the same chain at four levels:

  presence           the reference is populated
  resolution         the referenced record can be located in a retained artefact
  consistency        the record is the one claimed (its content fingerprint is
                     recomputed) and it concerns the right subjects, evidence,
                     model version, configuration or decision (semantic)
  reconstructability the decision is reproduced from its identified inputs
                     with the existing mechanisms

Negative controls alter a copy of the artefacts. For the forged controls,
every content-addressed identifier is recomputed and propagated ("resealed"),
so presence, resolution and fingerprint checks still pass and only the
semantic checks can detect the inconsistency.

Only the existing mechanisms are used: record-id functions, the loader,
identity resolution, the validator, eligibility, generation and construction.
"""

import copy
import json
import tempfile
from pathlib import Path

import yaml

from archimate.archi_file import load_model
from archimate.model import EAGraph
from construction.constructor import construct, describe_inputs
from construction.profile import load_profile
from experiments.conditions import run_condition
from experiments.feedback_loop import build_condition
from feedback.application import record_id, relationship_id_for
from feedback.config import config_fingerprint, load_feedback_config
from feedback.eligibility import assess_eligibility, eligibility_record_id, policy_reference
from feedback.proposal_validation import validate_proposal, validation_record_id
from feedback.proposals import candidate_key, generate_proposal, proposal_record_id
from feedback.review import make_review_decision, review_record_id
from fingerprint import content_fingerprint, sha256_of
from interpreters.dependency_conformance import interpretation_record_id
from runtime.identity import RESOLVED, resolve_identity
from runtime.invocation import load_observation_binding
from selection.rules import load_rules
from selection.scope_file import build_scope_json, load_ea_graph
from selection.traversal import traverse

PRESENCE, RESOLUTION, CONSISTENCY, RECONSTRUCTABILITY = (
    "presence", "resolution", "consistency", "reconstructability")
LEVELS = (PRESENCE, RESOLUTION, CONSISTENCY, RECONSTRUCTABILITY)
FINGERPRINT, SEMANTIC = "content_fingerprint", "semantic"


def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_artefacts(exp04_dir, spec_path):
    """The retained artefacts of the feedback loop, as dicts."""
    d = Path(exp04_dir)
    spec = yaml.safe_load(Path(spec_path).read_text(encoding="utf-8"))
    controls = _json(d / "negative-control-results.json")["controls"]
    revised = (controls.get("late-conflict", {}).get("revised_proposal") or {}).get("proposal")
    (proposal,) = _json(d / "feedback/architectural-change-proposals.json")["proposals"]
    return {
        "spec": spec,
        "change": _json(d / "feedback/architectural-change-record.json"),
        "result": _json(d / "feedback/application-result.json"),
        "application_validation": _json(d / "feedback/application-validation.json"),
        "review": _json(d / "feedback/review-decision.json"),
        "initial_validation": _json(d / "feedback/initial-validation.json"),
        "proposal": proposal,
        # Every retained proposal record, for resolving review references.
        "retained_proposals": [proposal] + ([revised] if revised else []),
        "eligibility": _json(d / "experimental/experimental-proposal-eligibility.json")[
            "assessments"],
        "interpretations": _json(d / "experimental/experimental-dependency-interpretations.json")[
            "interpretations"],
        "invocations": _json(d / "experimental/experimental-invocation-evidence.json")["accepted"],
        "evidence_assessment": _json(d / "experimental/experimental-evidence-assessment.json"),
        "experimental_scope": _json(d / "experimental/experimental-selected-scope.json"),
        "experimental_skeleton": _json(d / "experimental/experimental-dto-skeleton.json"),
        "experimental_health_evidence": _json(d / "experimental/experimental-evidence.json"),
        "corrected_scope": _json(d / "corrected/corrected-selected-scope.json"),
        "corrected_skeleton": _json(d / "corrected/corrected-dto-skeleton.json"),
        "corrected_bindings": _json(d / "corrected/corrected-binding-validation.json"),
        "corrected_health_evidence": _json(d / "corrected/corrected-evidence.json"),
        "corrected_invocations": _json(d / "corrected/corrected-invocation-evidence.json")[
            "accepted"],
        "corrected_health": _json(d / "corrected/corrected-interpretations.json")[
            "interpretations"],
        "corrected_dependency": _json(d / "corrected/corrected-dependency-interpretations.json")[
            "interpretations"],
        "corrected_eligibility": _json(d / "corrected/corrected-proposal-eligibility.json")[
            "assessments"],
        "corrected_proposals": _json(d / "corrected/corrected-architectural-change-proposals.json")[
            "proposals"],
        "paths": {
            "dir": d,
            "corrected_model": d / "corrected" / spec["feedback"]["corrected_model"],
            "corrected_scope": d / "corrected/corrected-selected-scope.json",
            "experimental_model": Path(spec["conditions"]["experimental"]["model"]),
        },
    }


class Checks:
    def __init__(self):
        self.items = []

    def add(self, cid, direction, link, level, passed, detail, kind=None):
        self.items.append({"id": cid, "direction": direction, "link": link, "level": level,
                           **({"kind": kind} if kind else {}), "passed": bool(passed),
                           "detail": detail})
        return bool(passed)


def _first(items, key, value):
    return next((i for i in items if isinstance(i, dict) and i.get(key) == value), None)


def _triple(rel):
    return (rel.get("type"), rel.get("source_ea_id"), rel.get("target_ea_id"))


def check_chain(a, removed_relationship_id=None):
    """Presence, resolution and consistency checks over the artefacts a.
    Returns the list of check records."""
    c = Checks()
    B, F = "backward", "forward"
    change, proposal, review = a.get("change") or {}, a.get("proposal") or {}, a.get("review")
    paths = a["paths"]
    applied = change.get("applied_relationship") or {}
    rel_id = applied.get("relationship_id")
    feedback = load_feedback_config(a["spec"]["shared"]["feedback"])
    binding = load_observation_binding(a["spec"]["shared"]["invocation_binding"])
    rel = proposal.get("relationship") or {}

    # B1 the applied relationship in the corrected model.
    c.add("B1.presence", B, "change record -> relationship", PRESENCE, rel_id, rel_id)
    _, cor_nodes, _ = load_model(paths["corrected_model"])
    node = cor_nodes.get(rel_id)
    c.add("B1.resolution", B, "change record -> relationship", RESOLUTION, node,
          "found in the corrected model" if node else "not in the corrected model")
    node = node or {"properties": {}}
    c.add("B1.endpoints", B, "relationship = change record = proposal", CONSISTENCY,
          (node.get("type"), node.get("source"), node.get("target")) == _triple(applied) ==
          _triple(rel), f"model {(node.get('type'), node.get('source'), node.get('target'))}, "
                        f"change {_triple(applied)}, proposal {_triple(rel)}", SEMANTIC)
    c.add("B1.model_provenance", B, "relationship properties -> proposal and review", CONSISTENCY,
          node["properties"].get("dto-feedback:proposal_id") == change.get("proposal_id")
          and node["properties"].get("dto-feedback:review_decision_id") ==
          change.get("review_decision_id"),
          f"properties {node['properties']}", SEMANTIC)

    # B2 the change record and both model versions.
    c.add("B2.fingerprint", B, "change record", CONSISTENCY,
          record_id("architecture-change", change, "change_id") == change.get("change_id"),
          "change_id recomputed from content", FINGERPRINT)
    originating = change.get("originating_model") or {}
    updated = change.get("updated_model") or {}
    c.add("B2.originating_model", B, "change record -> originating EA version", CONSISTENCY,
          originating.get("sha256") == sha256_of(paths["experimental_model"]) ==
          (proposal.get("originating_ea_model") or {}).get("sha256") ==
          updated.get("predecessor_sha256"),
          f"change {originating.get('sha256')}, model file "
          f"{sha256_of(paths['experimental_model'])}, proposal "
          f"{(proposal.get('originating_ea_model') or {}).get('sha256')}, predecessor "
          f"{updated.get('predecessor_sha256')}", SEMANTIC)

    # B3 the exact accepted proposal.
    c.add("B3.presence", B, "change record -> proposal", PRESENCE, change.get("proposal_id"),
          change.get("proposal_id"))
    resolved = _first(a["retained_proposals"], "proposal_id", change.get("proposal_id"))
    c.add("B3.resolution", B, "change record -> proposal", RESOLUTION, resolved,
          "retained" if resolved else "not retained")
    c.add("B3.fingerprint", B, "proposal", CONSISTENCY,
          proposal_record_id(proposal) == proposal.get("proposal_id") == change.get("proposal_id"),
          "proposal_id recomputed from content", FINGERPRINT)
    model_sha = (proposal.get("originating_ea_model") or {}).get("sha256")
    c.add("B3.candidate_key", B, "proposal -> modification", CONSISTENCY,
          rel and proposal.get("candidate_key") == candidate_key(proposal.get("operation"), rel,
                                                                 model_sha),
          proposal.get("candidate_key"), SEMANTIC)

    # B4 the explicit review decision.
    c.add("B4.presence", B, "change record -> review", PRESENCE, change.get("review_decision_id"),
          change.get("review_decision_id"))
    c.add("B4.resolution", B, "change record -> review", RESOLUTION,
          review and review.get("review_decision_id") == change.get("review_decision_id"),
          "retained review decision")
    review = review or {}
    c.add("B4.fingerprint", B, "review", CONSISTENCY,
          review_record_id(review) == review.get("review_decision_id"),
          "review_decision_id recomputed from content", FINGERPRINT)
    reviewed = _first(a["retained_proposals"], "proposal_id", review.get("proposal_id"))
    c.add("B4.reviewed_proposal_resolves", B, "review -> proposal", RESOLUTION, reviewed,
          f"review names {review.get('proposal_id')}")
    c.add("B4.same_proposal", B, "review -> accepted proposal", CONSISTENCY,
          review.get("proposal_id") == change.get("proposal_id")
          and review.get("proposal_content_fingerprint") ==
          (change.get("proposal_id") or "").removeprefix("proposal:")
          and review.get("decision") == "accepted",
          f"review {review.get('proposal_id')} ({review.get('decision')}), change "
          f"{change.get('proposal_id')}", SEMANTIC)

    # B5 application-time validation, B6 initial validation.
    for cid, name, ref, link in (
            ("B5", "application_validation", change.get("application_validation_id"),
             "change record -> application-time validation"),
            ("B6", "initial_validation", review.get("supporting_validation_id"),
             "review -> initial validation")):
        v = a.get(name)
        c.add(f"{cid}.presence", B, link, PRESENCE, ref, ref)
        c.add(f"{cid}.resolution", B, link, RESOLUTION, v and v.get("validation_id") == ref,
              "retained" if v else "missing")
        v = v or {}
        c.add(f"{cid}.fingerprint", B, link, CONSISTENCY,
              validation_record_id(v) == v.get("validation_id") if v else False,
              "validation_id recomputed from content", FINGERPRINT)
        c.add(f"{cid}.concerns_proposal", B, link, CONSISTENCY,
              v.get("proposal_id") == change.get("proposal_id")
              and v.get("status") == "valid_within_supported_constraints",
              f"validation of {v.get('proposal_id')}: {v.get('status')}", SEMANTIC)
    av, iv = a.get("application_validation") or {}, a.get("initial_validation") or {}
    c.add("B5.application_context", B, "application-time validation -> model and time",
          CONSISTENCY,
          (av.get("validated_against") or {}).get("originating_ea_model", {}).get("sha256") ==
          originating.get("sha256") and av.get("validated_as_of") == change.get("applied_at"),
          f"validated against {(av.get('validated_against') or {}).get('originating_ea_model')} "
          f"at {av.get('validated_as_of')}", SEMANTIC)
    c.add("B6.before_review", B, "initial validation -> review", CONSISTENCY,
          iv.get("validated_as_of", "~") <= review.get("reviewed_at", "") <=
          change.get("applied_at", ""),
          f"validated {iv.get('validated_as_of')}, reviewed {review.get('reviewed_at')}, applied "
          f"{change.get('applied_at')}", SEMANTIC)

    # B7 eligibility, B8 interpretation.
    support = proposal.get("support") or {}
    assessment = _first(a["eligibility"], "assessment_id", support.get("eligibility_assessment_id"))
    c.add("B7.presence", B, "proposal -> eligibility", PRESENCE,
          support.get("eligibility_assessment_id"), support.get("eligibility_assessment_id"))
    c.add("B7.resolution", B, "proposal -> eligibility", RESOLUTION, assessment,
          "retained" if assessment else "missing")
    assessment = assessment or {}
    c.add("B7.fingerprint", B, "eligibility", CONSISTENCY,
          eligibility_record_id(assessment) == assessment.get("assessment_id"),
          "assessment_id recomputed from content", FINGERPRINT)
    c.add("B7.supports_proposal", B, "eligibility -> proposal", CONSISTENCY,
          assessment.get("outcome") == "eligible"
          and assessment.get("interpretation_id") == support.get("interpretation_id")
          and assessment.get("candidate_relationship") == rel
          and (assessment.get("evidence") or {}).get("eligible_evidence_ids") ==
          support.get("supporting_evidence_ids"),
          f"outcome {assessment.get('outcome')}, interpretation "
          f"{assessment.get('interpretation_id')}", SEMANTIC)
    interpretation = _first(a["interpretations"], "interpretation_id",
                            support.get("interpretation_id"))
    c.add("B8.presence", B, "proposal -> interpretation", PRESENCE,
          support.get("interpretation_id"), support.get("interpretation_id"))
    c.add("B8.resolution", B, "proposal -> interpretation", RESOLUTION, interpretation,
          "retained" if interpretation else "missing")
    interpretation = interpretation or {}
    c.add("B8.fingerprint", B, "interpretation", CONSISTENCY,
          interpretation_record_id(interpretation) == interpretation.get("interpretation_id"),
          "interpretation_id recomputed from content", FINGERPRINT)
    subjects = interpretation.get("architectural_subjects") or {}
    c.add("B8.subjects", B, "interpretation -> proposed relationship", CONSISTENCY,
          (subjects.get("service_ea_id"), subjects.get("process_ea_id")) ==
          (rel.get("source_ea_id"), rel.get("target_ea_id"))
          and interpretation.get("classification") == "potential_missing_relationship"
          and (interpretation.get("relationship_assessment") or {}).get(
              "present_in_originating_ea") is False,
          f"interpretation of {subjects} ({interpretation.get('classification')}); proposal "
          f"{_triple(rel)}", SEMANTIC)
    context = interpretation.get("analytical_context") or {}
    c.add("B8.model_version", B, "interpretation -> originating EA version", CONSISTENCY,
          context.get("originating_ea_model", {}).get("sha256") == model_sha,
          f"interpreted against {context.get('originating_ea_model')}", SEMANTIC)

    # B9 semantic rule, feedback configuration and policy as currently configured.
    rule_fp = config_fingerprint(feedback.semantic_rule)
    c.add("B9.semantic_rule", B, "proposal and interpretation -> semantic rule", CONSISTENCY,
          (proposal.get("semantic_rule") or {}).get("fingerprint") == rule_fp ==
          context.get("semantic_rule", {}).get("fingerprint"),
          f"rule {feedback.semantic_rule.id} fingerprint {rule_fp[:12]}…", SEMANTIC)
    c.add("B9.proposal_policy", B, "proposal -> proposal policy", CONSISTENCY,
          proposal.get("proposal_policy") == policy_reference(feedback.proposal_policy),
          f"policy {feedback.proposal_policy.id}", SEMANTIC)
    provenance = proposal.get("configuration_provenance") or {}
    c.add("B9.feedback_configuration", B, "proposal -> feedback configuration", CONSISTENCY,
          (provenance.get("feedback_configuration") or {}).get("fingerprint") ==
          config_fingerprint(feedback), f"configuration {feedback.id}", SEMANTIC)

    # B10 supporting evidence: resolvable, the cited payload, about the proposed
    # subjects, undisputed.
    status = {i["evidence_id"]: i["status"] for i in a["evidence_assessment"]["identities"]}
    elements = {e["id"]: {"type": e["type"], "name": e["name"]}
                for e in a["experimental_scope"]["elements"]}
    _, exp_nodes, _ = load_model(paths["experimental_model"])
    model_elements = {i: {"type": n["type"], "name": n["name"]} for i, n in exp_nodes.items()
                      if not n["type"].endswith("Relationship")}
    contexts = {"selected_scope": elements, "originating_ea_model": model_elements}
    ids = support.get("supporting_evidence_ids") or []
    c.add("B10.presence", B, "proposal -> evidence", PRESENCE, ids, ids)
    for n, (evidence_id, fp) in enumerate(zip(ids, support.get("supporting_payload_fingerprints")
                                              or [])):
        record = _first(a["invocations"], "id", evidence_id)
        c.add(f"B10.{n}.resolution", B, f"proposal -> {evidence_id}", RESOLUTION, record,
              "accepted observation found" if record else "not among accepted observations")
        record = record or {"raw_event": {}, "operational_identities": {}}
        c.add(f"B10.{n}.payload", B, f"proposal -> {evidence_id} payload", CONSISTENCY,
              content_fingerprint(record["raw_event"]) == fp,
              "cited payload fingerprint matches the accepted payload", FINGERPRINT)
        resolved = {}
        for role in feedback.semantic_rule.required_identities:
            r = resolve_identity(role, record["operational_identities"].get(role),
                                 binding.identity_mappings,
                                 contexts[feedback.identity_resolution[role]],
                                 feedback.identity_resolution[role])
            resolved[role] = r.ea_id if r.status == RESOLVED else None
        c.add(f"B10.{n}.subjects", B, f"{evidence_id} -> proposed subjects", CONSISTENCY,
              (resolved.get("service"), resolved.get("process")) ==
              (rel.get("source_ea_id"), rel.get("target_ea_id"))
              and record.get("observation_type") == feedback.semantic_rule.observation_type,
              f"identities {record['operational_identities']} resolve to {resolved}", SEMANTIC)
        c.add(f"B10.{n}.undisputed", B, f"{evidence_id} at proposal time", CONSISTENCY,
              status.get(evidence_id) == "undisputed", f"status {status.get(evidence_id)}",
              SEMANTIC)

    # B11 construction context of the originating DTO.
    profile_path = a["spec"]["shared"]["purpose_profile"]
    c.add("B11.construction_context", B, "proposal -> scope, skeleton, binding, profile",
          CONSISTENCY,
          (provenance.get("selected_scope") or {}).get("fingerprint") ==
          content_fingerprint(a["experimental_scope"])
          and (provenance.get("dto_skeleton") or {}).get("fingerprint") ==
          content_fingerprint(a["experimental_skeleton"])
          and (provenance.get("observation_binding") or {}).get("fingerprint") ==
          config_fingerprint(binding)
          and (provenance.get("purpose_profile") or {}).get("sha256") == sha256_of(profile_path),
          "scope, skeleton, observation binding and purpose profile fingerprints", SEMANTIC)

    # --- Forward ---
    cor_sha = sha256_of(paths["corrected_model"])
    cor_model, _, _ = load_model(paths["corrected_model"])
    c.add("F1.corrected_model", F, "change record -> corrected EA", CONSISTENCY,
          updated.get("sha256") == cor_sha and updated.get("model_id") == cor_model["id"] ==
          originating.get("model_id"),
          f"change {updated.get('sha256')}, file {cor_sha}", SEMANTIC)
    scope = a["corrected_scope"]
    scope_rel = _first(scope["relationships"], "id", rel_id) or {}
    c.add("F2.scope", F, "corrected EA -> reconstructed scope", CONSISTENCY,
          scope["source"]["sha256"] == cor_sha
          and (scope_rel.get("type"), scope_rel.get("source_id"), scope_rel.get("target_id")) ==
          _triple(applied),
          f"scope from {scope['source']['sha256'][:12]}…, relationship {scope_rel.get('id')} "
          f"selected by {scope_rel.get('selected_by')}", SEMANTIC)
    skeleton = a["corrected_skeleton"]
    served = skeleton["architectural_context"].get("directly_served_processes", [])
    c.add("F3.skeleton", F, "reconstructed scope -> skeleton", CONSISTENCY,
          skeleton["source"]["model_sha256"] == cor_sha
          and skeleton["source"]["selected_scope_sha256"] == sha256_of(paths["corrected_scope"])
          and {"element_id": applied.get("target_ea_id"), "relationship_id": rel_id} in served,
          f"served {served}", SEMANTIC)
    bindings = a["corrected_bindings"]
    c.add("F4.bindings", F, "skeleton -> revalidated bindings", CONSISTENCY,
          bindings["all_valid"]
          and bindings["construction"]["model_sha256"] == cor_sha
          and bindings["construction"]["dto_skeleton_fingerprint"] ==
          content_fingerprint(skeleton)
          and bindings["construction"]["selected_scope_fingerprint"] ==
          content_fingerprint(scope),
          "bindings validated against the reconstructed scope and skeleton", SEMANTIC)
    c.add("F5.replay", F, "replayed evidence = original evidence", CONSISTENCY,
          a["corrected_health_evidence"]["evidence"] ==
          a["experimental_health_evidence"]["evidence"]
          and a["corrected_invocations"] == a["invocations"],
          "health and invocation evidence identical to the experimental condition", SEMANTIC)
    finding = next((r for r in a["corrected_health"] if r["type"] == "potentially_exposed"
                    and r["target_ea_id"] == applied.get("target_ea_id")
                    and r["status"] == "current"), None)
    c.add("F6.resolution", F, "skeleton -> restored exposure finding", RESOLUTION, finding,
          finding["id"] if finding else "no current finding for the target")
    finding = finding or {}
    c.add("F6.relationship", F, "finding -> applied relationship", CONSISTENCY,
          finding.get("supporting_relationship_id") == rel_id
          and (removed_relationship_id is None
               or finding.get("supporting_relationship_id") != removed_relationship_id),
          f"finding cites {finding.get('supporting_relationship_id')}; applied {rel_id}; "
          f"removed {removed_relationship_id}", SEMANTIC)
    health = a["corrected_health_evidence"]
    assertion = _first(health["state_assertions"], "id",
                       finding.get("supporting_state_assertion_id")) or {}
    instance = _first(health["service_instances"], "id", assertion.get("subject_id")) or {}
    c.add("F6.health_evidence", F, "finding -> state assertion -> evidence", CONSISTENCY,
          assertion.get("value") == "degraded"
          and finding.get("supporting_evidence_ids") == assertion.get("evidence_ids")
          and all(_first(health["evidence"], "id", e) for e in assertion.get("evidence_ids", []))
          and instance.get("ea_reference", {}).get("concept_id") == applied.get("source_ea_id")
          and instance.get("ea_reference", {}).get("model_sha256") == cor_sha,
          f"assertion {assertion.get('id')} ({assertion.get('value')}) on "
          f"{instance.get('ea_reference')}", SEMANTIC)
    documented = next((r for r in a["corrected_dependency"]
                       if r["architectural_subjects"].get("process_ea_id") ==
                       applied.get("target_ea_id")), {})
    c.add("F7.dependency", F, "corrected EA -> documented dependency", CONSISTENCY,
          documented.get("classification") == "documented_dependency"
          and (documented.get("relationship_assessment") or {}).get(
              "selected_scope_relationship_ids") == [rel_id]
          and interpretation_record_id(documented) == documented.get("interpretation_id")
          and documented.get("analytical_context", {}).get("originating_ea_model", {}).get(
              "sha256") == cor_sha
          and documented.get("subject_id") == interpretation.get("subject_id")
          and documented.get("supporting_evidence_ids") == ids,
          f"{documented.get('classification')} via "
          f"{(documented.get('relationship_assessment') or {}).get('selected_scope_relationship_ids')}",
          SEMANTIC)
    updated_assessment = _first(a["corrected_eligibility"], "interpretation_id",
                                documented.get("interpretation_id")) or {}
    c.add("F8.eligibility", F, "documented dependency -> updated eligibility", CONSISTENCY,
          updated_assessment.get("outcome") == "not_applicable"
          and eligibility_record_id(updated_assessment) == updated_assessment.get("assessment_id")
          and a["corrected_proposals"] == [],
          f"outcome {updated_assessment.get('outcome')}, "
          f"{len(a['corrected_proposals'])} new proposal(s)", SEMANTIC)
    c.add("F9.history_retained", F, "historical interpretation retained", RESOLUTION,
          interpretation and interpretation.get("interpretation_id") !=
          documented.get("interpretation_id"),
          "the potential_missing_relationship record is retained alongside the documented one")
    return c.items


def check_reconstructability(a):
    """Re-derive the recorded decisions from their identified inputs."""
    c = Checks()
    R = "reconstruction"
    spec, shared = a["spec"], a["spec"]["shared"]
    proposal, change = a["proposal"], a["change"]
    c.add("R1.relationship_id", R, "proposal -> relationship id", RECONSTRUCTABILITY,
          relationship_id_for(proposal) == change["applied_relationship"]["relationship_id"],
          relationship_id_for(proposal))
    with tempfile.TemporaryDirectory() as tmp:
        condition = build_condition("experimental", spec["conditions"]["experimental"]["model"],
                                    spec, tmp, write=False)
        analysis, o = condition["analysis"], condition["outputs"]
        feedback, binding = condition["feedback"], condition["binding"]
        interpretation = next(i for i in analysis["interpretations"]
                              if i["interpretation_id"] == proposal["support"]["interpretation_id"])
        c.add("R2.interpretation", R, "evidence + EA + rule -> interpretation", RECONSTRUCTABILITY,
              interpretation is not None, interpretation["interpretation_id"])
        assessment = assess_eligibility(interpretation, analysis["records"], binding, feedback,
                                        o["selected-scope"], o["dto-skeleton"],
                                        analysis["context"])
        c.add("R3.eligibility", R, "interpretation + policy -> eligibility", RECONSTRUCTABILITY,
              assessment["assessment_id"] == proposal["support"]["eligibility_assessment_id"],
              assessment["assessment_id"])
        regenerated = generate_proposal(assessment, interpretation, feedback)
        c.add("R4.proposal", R, "eligibility -> proposal", RECONSTRUCTABILITY,
              regenerated["proposal_id"] == proposal["proposal_id"], regenerated["proposal_id"])
        for cid, name, as_of in (("R5", "initial_validation",
                                  spec["feedback"]["initial_validation_at"]),
                                 ("R7", "application_validation", spec["feedback"]["applied_at"])):
            v = validate_proposal(regenerated, analysis["interpretations"],
                                  analysis["assessments"], analysis["records"], binding, feedback,
                                  o["selected-scope"], o["dto-skeleton"], analysis["context"],
                                  as_of)
            c.add(f"{cid}.{name}", R, f"proposal + context at {as_of} -> validation",
                  RECONSTRUCTABILITY, v["validation_id"] == a[name]["validation_id"],
                  v["validation_id"])
        review = a["review"]
        remade = make_review_decision(
            regenerated, a["initial_validation"], decision=review["decision"],
            reviewer_id=review["reviewer_id"], review_type=review["review_type"],
            reviewed_at=review["reviewed_at"], semantic_assessment=review["semantic_assessment"],
            rationale=review["rationale"])
        c.add("R6.review", R, "declared simulated review -> review decision", RECONSTRUCTABILITY,
              remade["review_decision_id"] == review["review_decision_id"],
              remade["review_decision_id"])

        # Activities 1 and 2 on the corrected model.
        model_path = a["paths"]["corrected_model"]
        config, rules = load_rules(shared["traversal_rules"])
        model, nodes, rels = load_model(model_path)
        anchor = shared["anchor"]["id"]
        traversal = traverse(nodes, rels, [anchor], rules, 0)
        scope = build_scope_json(model, nodes, traversal, model_path, anchor, config,
                                 Path(shared["traversal_rules"]), 0)
        c.add("R8.scope", R, "corrected EA + traversal rules -> scope", RECONSTRUCTABILITY,
              scope == a["corrected_scope"], f"{len(scope['elements'])} elements, "
                                             f"{len(scope['relationships'])} relationships")
        scope_path = a["paths"]["corrected_scope"]
        elements, relationships, scope_data = load_ea_graph(scope_path)
        graph = EAGraph(elements, relationships)
        profile = load_profile(shared["purpose_profile"])
        skeleton = construct(graph, scope_data["source"], anchor, profile,
                             profile.id.replace("_", "-"),
                             describe_inputs(scope_path, scope_data, shared["purpose_profile"]))
        c.add("R9.skeleton", R, "scope + purpose profile -> skeleton", RECONSTRUCTABILITY,
              skeleton == a["corrected_skeleton"], skeleton["construction_id"])
        replay = run_condition(model_path, shared, tmp, "corrected")
        c.add("R10.interpretations", R, "skeleton + replayed evidence -> health interpretations",
              RECONSTRUCTABILITY,
              replay["interpretations"]["interpretations"] == a["corrected_health"],
              f"{len(replay['interpretations']['interpretations'])} finding(s)")
    return c.items


# --- Negative controls ----------------------------------------------------------

def _reseal(a):
    """Recompute and propagate every content-addressed identifier after a forged
    change to the proposal, so only semantic checks can detect the forgery."""
    p = a["proposal"]
    p["proposal_id"] = proposal_record_id(p)
    for name in ("initial_validation", "application_validation"):
        v = a.get(name)
        if v:
            v["proposal_id"] = p["proposal_id"]
            v["validation_id"] = validation_record_id(v)
    r = a["review"]
    r.update(proposal_id=p["proposal_id"],
             proposal_content_fingerprint=p["proposal_id"].removeprefix("proposal:"),
             supporting_validation_id=a["initial_validation"]["validation_id"])
    r["review_decision_id"] = review_record_id(r)
    _reseal_change(a)
    a["retained_proposals"] = [p] + a["retained_proposals"][1:]


def _reseal_change(a):
    ch = a["change"]
    ch.update(proposal_id=a["proposal"]["proposal_id"],
              review_decision_id=a["review"]["review_decision_id"],
              application_validation_id=(a.get("application_validation") or {}).get(
                  "validation_id", ch["application_validation_id"]))
    ch["change_id"] = record_id("architecture-change", ch, "change_id")


def _wrong_interpretation(a):
    other = next(i for i in a["interpretations"]
                 if i["interpretation_id"] != a["proposal"]["support"]["interpretation_id"])
    a["proposal"]["support"]["interpretation_id"] = other["interpretation_id"]
    _reseal(a)
    return f"proposal cites {other['subject_id']} (an existing, intact interpretation)"


def _evidence_of_another_subject(a):
    support = a["proposal"]["support"]
    other = next(r for r in a["invocations"] if r["id"] not in support["supporting_evidence_ids"])
    support["supporting_evidence_ids"][-1] = other["id"]
    support["supporting_payload_fingerprints"][-1] = content_fingerprint(other["raw_event"])
    _reseal(a)
    return f"proposal cites {other['id']} ({other['operational_identities']})"


def _mismatched_model_fingerprint(a, sha256):
    a["change"]["originating_model"]["sha256"] = sha256
    a["change"]["change_id"] = record_id("architecture-change", a["change"], "change_id")
    return f"change record names model sha256 {sha256[:12]}… (the reference model)"


def _review_of_other_version(a):
    revised = a["retained_proposals"][-1]
    r = a["review"]
    r.update(proposal_id=revised["proposal_id"],
             proposal_content_fingerprint=revised["proposal_id"].removeprefix("proposal:"))
    r["review_decision_id"] = review_record_id(r)
    _reseal_change(a)
    return f"review names the retained revised proposal {revised['proposal_id'][:22]}…"


def _missing_artefact(a):
    a["application_validation"] = None
    return "application-time validation record removed"


def _altered_artefact(a):
    a["initial_validation"]["status"] = "stale"
    return "initial validation status edited without recomputing its id"


NEGATIVE_CONTROLS = {
    "wrong-interpretation": (_wrong_interpretation, (CONSISTENCY, SEMANTIC)),
    "evidence-of-another-subject": (_evidence_of_another_subject, (CONSISTENCY, SEMANTIC)),
    "mismatched-model-fingerprint": (None, (CONSISTENCY, SEMANTIC)),
    "review-of-other-proposal-version": (_review_of_other_version, (CONSISTENCY, SEMANTIC)),
    "missing-artefact": (_missing_artefact, (RESOLUTION, None)),
    "altered-artefact": (_altered_artefact, (CONSISTENCY, FINGERPRINT)),
}


def run_negative_controls(a, reference_sha256, removed_relationship_id):
    results = {}
    for name, (forge, (level, kind)) in NEGATIVE_CONTROLS.items():
        forged = {k: (copy.deepcopy(v) if k not in ("paths", "spec") else v) for k, v in a.items()}
        change = (_mismatched_model_fingerprint(forged, reference_sha256) if forge is None
                  else forge(forged))
        checks = check_chain(forged, removed_relationship_id)
        failed = [x for x in checks if not x["passed"]]
        detected_by = sorted({x["level"] + (f"/{x['kind']}" if x.get("kind") else "")
                              for x in failed})
        required = level + (f"/{kind}" if kind else "")
        results[name] = {
            "change": change,
            "detection_required_at": required,
            "detected": any(x["level"] == level and (kind is None or x.get("kind") == kind)
                            for x in failed),
            "detected_by": detected_by,
            "failed_checks": [x["id"] for x in failed],
            "identifier_checks_all_pass": all(x["passed"] for x in checks
                                              if x["level"] == PRESENCE),
            "resolution_checks_all_pass": all(x["passed"] for x in checks
                                              if x["level"] == RESOLUTION),
            "fingerprint_checks_all_pass": all(x["passed"] for x in checks
                                               if x.get("kind") == FINGERPRINT),
        }
    return results


def evaluate_traceability(exp04_dir, spec_path):
    a = load_artefacts(exp04_dir, spec_path)
    truth = a["spec"]["ground_truth"]["removed_relationship"]["id"]
    reference_sha = a["spec"]["conditions"]["reference"]["model_sha256"]
    chain = check_chain(a, truth)
    rebuilt = check_reconstructability(a)
    controls = run_negative_controls(a, reference_sha, truth)
    every = chain + rebuilt
    summary = {level: {"passed": sum(1 for x in every if x["level"] == level and x["passed"]),
                       "failed": sum(1 for x in every if x["level"] == level and not x["passed"])}
               for level in LEVELS}
    return {
        "scope": "The main exp-04 feedback scenario: backward from the applied relationship, "
                 "forward to the updated interpretations. Not every prototype operation.",
        "levels": {PRESENCE: "identifier populated", RESOLUTION: "record located",
                   CONSISTENCY: "record is the one claimed (fingerprint) and concerns the right "
                                "subjects, evidence, model version, configuration or decision "
                                "(semantic)",
                   RECONSTRUCTABILITY: "decision reproduced from its inputs"},
        "summary": summary,
        "all_passed": all(x["passed"] for x in every),
        "checks": every,
        "negative_controls": controls,
        "negative_controls_all_detected": all(c["detected"] for c in controls.values()),
        "not_evaluated": [
            "Traceability of withheld or refused proposals beyond their recorded reasons "
            "(they are retained but not traced end to end here).",
            "Traceability across other purposes, organisations or feedback operations.",
            "Reviewer authenticity: content identity does not establish who reviewed.",
        ],
    }
