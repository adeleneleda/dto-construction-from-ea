"""Proposal eligibility assessment: does a discrepancy interpretation give sufficient
grounds for generating a candidate corrective architectural modification?

An interpretation says what the evidence and the architecture show; it never
proposes anything. This assessment decides, under the feedback
configuration's proposal policy, whether a proposal may be generated. Every
interpretation gets an assessment, so a withheld discrepancy stays visible
with its reasons. Nothing is modified.

Inputs: the interpretation (as serialised), every accepted evidence payload
(EvidenceStore.versions()), the observation binding, the feedback
configuration (semantic rule, proposal policy), the selected scope, the DTO
skeleton and the complete originating EA model (ResolutionContext). The
original reference model and any experimental ground truth are never inputs.

Ten criteria are checked, and every result is recorded:

   1 provenance_consistent             the record matches its interpretation_id
   2 analytical_context_current        same model, scope, skeleton, configuration
   3 eligible_classification           the policy allows the classification
   4 identities_resolved               both subjects resolve, with the rule's types
   5 evidence_resolvable               every supporting payload is available
   6 relevant_to_purpose               the service is the DTO anchor, evidence is bound
   7 sufficient_undisputed_evidence    undisputed evidence alone meets the rule
   8 supported_candidate_relationship  the policy supports this relationship addition
   9 no_equivalent_direct_relationship the relationship is not in the model
  10 no_supported_alternative_detected no alternative pattern of the rule is found

The outcome is the first one in OUTCOME_PRECEDENCE among the failed
criteria, or `eligible` when all are satisfied. `eligible` authorises
generating a candidate for practitioner review. It does not mean that the
relationship is valid, and there is no confidence score.
"""

from feedback.config import SELECTED_SCOPE, config_fingerprint
from fingerprint import content_fingerprint
from interpreters.dependency_conformance import (
    AMBIGUOUS_IDENTITY,
    DOCUMENTED_DEPENDENCY,
    INSUFFICIENT_EVIDENCE,
    OUTSIDE_SELECTED_SCOPE,
    UNRESOLVED_IDENTITY as UNRESOLVED_CLASSIFICATION,
    UNSUPPORTED_RELATIONSHIP_PATTERN as UNSUPPORTED_CLASSIFICATION,
    analytical_context,
    direct_relationships,
    interpretation_record_id,
    pattern_paths,
)
from runtime.evidence_assessment import UNDISPUTED, assess_evidence, payload_fingerprint
from runtime.identity import RESOLVED, resolve_identity

ELIGIBLE = "eligible"
NOT_APPLICABLE = "not_applicable"
INSUFFICIENT_UNDISPUTED_EVIDENCE = "insufficient_undisputed_evidence"
SEMANTIC_INVESTIGATION_REQUIRED = "semantic_investigation_required"
UNRESOLVED_IDENTITY = "unresolved_identity"
UNSUPPORTED_RELATIONSHIP_PATTERN = "unsupported_relationship_pattern"
INCONSISTENT_PROVENANCE = "inconsistent_provenance"
STALE_CONTEXT = "stale_context"

# When several criteria fail, the outcome reported is the first of these.
OUTCOME_PRECEDENCE = (STALE_CONTEXT, INCONSISTENT_PROVENANCE, NOT_APPLICABLE, UNRESOLVED_IDENTITY,
                      UNSUPPORTED_RELATIONSHIP_PATTERN, INSUFFICIENT_UNDISPUTED_EVIDENCE,
                      SEMANTIC_INVESTIGATION_REQUIRED)

# Why evidence cited by an interpretation is excluded from proposal support.
EXCLUDED_UNAVAILABLE, EXCLUDED_DISPUTED, EXCLUDED_NOT_RELEVANT, EXCLUDED_INCOMPLETE = (
    "unavailable", "disputed", "not_relevant_to_subjects", "incomplete_observation")

# Alternative-pattern assessment statuses.
NO_SUPPORTED_ALTERNATIVE_DETECTED = "no_supported_alternative_detected"
ALTERNATIVE_REPRESENTATION_DETECTED = "alternative_representation_detected"
NOT_ASSESSED = "not_assessed"

# Why an interpretation whose classification the policy does not allow is withheld.
_CLASSIFICATION_OUTCOMES = {
    DOCUMENTED_DEPENDENCY: NOT_APPLICABLE,
    OUTSIDE_SELECTED_SCOPE: NOT_APPLICABLE,
    UNRESOLVED_CLASSIFICATION: UNRESOLVED_IDENTITY,
    AMBIGUOUS_IDENTITY: UNRESOLVED_IDENTITY,
    INSUFFICIENT_EVIDENCE: INSUFFICIENT_UNDISPUTED_EVIDENCE,
    UNSUPPORTED_CLASSIFICATION: UNSUPPORTED_RELATIONSHIP_PATTERN,
}


def eligibility_record_id(assessment):
    return "eligibility:" + content_fingerprint(
        {k: v for k, v in assessment.items() if k != "assessment_id"})


def policy_reference(policy):
    return {"id": policy.id, "version": policy.version, "fingerprint": config_fingerprint(policy)}


def context_mismatches(recorded, current):
    """Keys of an analytical context (interpretation provenance) that differ
    from the current one; as_of is a property of the record, not of the context."""
    return sorted(k for k in set(recorded) | set(current)
                  if k != "as_of" and recorded.get(k) != current.get(k))


def _resolution_elements(feedback, role, scope_data, context):
    if feedback.identity_resolution[role] == SELECTED_SCOPE:
        return {e["id"]: {"type": e["type"], "name": e["name"]} for e in scope_data["elements"]}
    return context.elements


def undisputed_support(records, as_of, evidence_ids, subjects, binding, feedback, scope_data,
                       context):
    """The undisputed evidence among evidence_ids that supports the subjects
    under the semantic rule, as known at as_of.

    subjects: role -> EA id. Returns (supporting records, distinct process
    executions, excluded [{evidence_id, payload_fingerprint, kind, reason}]).
    A disputed identity is excluded with every payload; identical repeats
    are one payload; each process execution counts once."""
    rule = feedback.semantic_rule
    evidence = assess_evidence(records, as_of)
    supporting, excluded = [], []
    for evidence_id in evidence_ids:
        payloads = evidence.records_for(evidence_id)
        if not payloads:
            excluded.append({"evidence_id": evidence_id, "payload_fingerprint": None,
                             "kind": EXCLUDED_UNAVAILABLE,
                             "reason": f"not available or not known at {as_of}"})
            continue
        if evidence.status(evidence_id) != UNDISPUTED:
            excluded += [{"evidence_id": evidence_id, "payload_fingerprint": payload_fingerprint(r),
                          "kind": EXCLUDED_DISPUTED,
                          "reason": "disputed: the source reported different payloads for the "
                                    "same event"} for r in payloads]
            continue
        (record,) = payloads
        reason, kind = None, EXCLUDED_NOT_RELEVANT
        if record.observation_type != rule.observation_type:
            reason = f"'{record.observation_type}' observations are not read by rule {rule.id}"
        else:
            for role, ea_id in subjects.items():
                resolution = resolve_identity(
                    role, record.operational_identities.get(role), binding.identity_mappings,
                    _resolution_elements(feedback, role, scope_data, context),
                    feedback.identity_resolution[role])
                if resolution.status != RESOLVED or resolution.ea_id != ea_id:
                    reason = f"its {role} identity does not resolve to {ea_id}"
                    break
            missing = [f for f in rule.evidence_requirements.required_observation_fields
                       if not record.correlation.get(f)]
            if reason is None and missing:
                reason, kind = f"does not report {', '.join(missing)}", EXCLUDED_INCOMPLETE
        if reason:
            excluded.append({"evidence_id": evidence_id, "payload_fingerprint":
                             payload_fingerprint(record), "kind": kind, "reason": reason})
        else:
            supporting.append(record)
    executions = sorted({r.correlation.get("process_execution_id") or r.id for r in supporting})
    return supporting, executions, excluded


def alternative_pattern_assessment(rule, source_id, target_id, context):
    """The rule's alternative patterns, searched in the complete originating
    model, with the architectural elements and relationships of every path."""
    rels = {r[0]: r for r in context.relationships}
    patterns = []
    for p in rule.alternative_patterns:
        paths = pattern_paths(context.relationships, context.elements, source_id, target_id,
                              p.path)
        rel_ids = sorted({i for path in paths for i in path})
        element_ids = sorted({e for i in rel_ids for e in rels[i][2:4]})
        patterns.append({
            "pattern_id": p.id,
            "description": p.description,
            "detected": bool(paths),
            "originating_ea_paths": paths,
            "relationships": [{"id": i, "type": rels[i][1], "source_ea_id": rels[i][2],
                               "target_ea_id": rels[i][3]} for i in rel_ids],
            "elements": [{"id": e, **context.elements.get(e, {})} for e in element_ids],
        })
    return {
        "status": (ALTERNATIVE_REPRESENTATION_DETECTED if any(p["detected"] for p in patterns)
                   else NO_SUPPORTED_ALTERNATIVE_DETECTED),
        "searched_in": {"model_id": context.model_id, "sha256": context.sha256},
        "patterns": patterns,
        "note": "Only the semantic rule's predefined patterns were searched. A detected pattern "
                "is not claimed to be equivalent to the candidate relationship, and an "
                "undetected one does not show that no other representation exists.",
    }


def _criterion(name, satisfied, detail, outcome):
    return {"criterion": name, "satisfied": satisfied, "detail": detail,
            "outcome_if_not_satisfied": outcome}


def assess_eligibility(interpretation, records, binding, feedback, scope_data, skeleton, context,
                       as_of=None):
    """The eligibility assessment (a dict) of one interpretation (a dict).

    as_of: when the evidence is assessed; defaults to the interpretation's
    own as_of. A later as_of sees conflicts discovered after the
    interpretation, which is how a proposal is revalidated."""
    policy = feedback.proposal_policy
    if policy is None:
        raise ValueError(f"Feedback configuration {feedback.id} has no proposal policy")
    rule = feedback.semantic_rule
    candidate = rule.candidate_relationship
    as_of = as_of or interpretation["as_of"]
    classification = interpretation["classification"]
    criteria = []

    # 1. The record is the one its interpretation_id names.
    intact = (interpretation_record_id(interpretation) == interpretation.get("interpretation_id")
              and interpretation.get("subject_id") == interpretation.get("id"))
    criteria.append(_criterion(
        "provenance_consistent", intact,
        "The interpretation's content matches its interpretation_id." if intact else
        "The interpretation's content does not match its interpretation_id; it is not the "
        "record it claims to be.", INCONSISTENT_PROVENANCE))

    # 2. It was produced in the current analytical context (same EA model,
    #    scope, skeleton, profile, feedback configuration, rule, binding).
    current = analytical_context(binding, feedback, scope_data, skeleton, context,
                                 interpretation["as_of"])
    mismatched = context_mismatches(interpretation.get("analytical_context") or {}, current)
    criteria.append(_criterion(
        "analytical_context_current", not mismatched,
        "The interpretation was produced against the current originating EA model and "
        "configuration." if not mismatched else
        f"The interpretation was produced in a different analytical context: {mismatched} "
        f"differ. It must be reassessed.", STALE_CONTEXT))

    # 3. The policy allows the classification.
    allowed = classification in policy.eligible_classifications
    assessment = interpretation.get("relationship_assessment") or {}
    if allowed:
        detail = f"'{classification}' may lead to a corrective proposal under policy {policy.id}."
    elif classification == DOCUMENTED_DEPENDENCY:
        detail = (f"The candidate relationship is already represented in the selected scope "
                  f"({', '.join(assessment.get('selected_scope_relationship_ids') or [])}); no "
                  f"corrective relationship addition applies.")
    elif classification == OUTSIDE_SELECTED_SCOPE:
        detail = (f"The candidate relationship is represented in the originating EA model "
                  f"({', '.join(assessment.get('originating_ea_relationship_ids') or [])}) but "
                  f"lies outside the selected scope. This may motivate reconsidering the "
                  f"architectural scope; it does not call for an EA modification.")
    else:
        detail = (f"'{classification}' draws no relationship conclusion, so no corrective "
                  f"proposal applies.")
    criteria.append(_criterion("eligible_classification", allowed, detail,
                               _CLASSIFICATION_OUTCOMES.get(classification, NOT_APPLICABLE)))

    # 4. Both identities resolve, with the rule's architectural types.
    subjects = {role: interpretation["architectural_subjects"].get(f"{role}_ea_id")
                for role in rule.required_identities}
    unresolved = [r for r, ea_id in subjects.items() if ea_id not in context.elements]
    wrong_type = [f"{r} {ea_id} is a {context.elements[ea_id]['type']}, not a "
                  f"{rule.required_identities[r]}" for r, ea_id in subjects.items()
                  if r not in unresolved
                  and context.elements[ea_id]["type"] != rule.required_identities[r]]
    resolved = not unresolved and not wrong_type
    criteria.append(_criterion(
        "identities_resolved", resolved,
        "Both architectural identities are resolved in the originating EA model." if resolved
        else "; ".join([*(f"{r} identity is not resolved to an element of the originating EA "
                          f"model" for r in unresolved), *wrong_type]),
        UNRESOLVED_IDENTITY if unresolved else UNSUPPORTED_RELATIONSHIP_PATTERN))

    # 5. Every supporting payload the interpretation read is available.
    available = {payload_fingerprint(r) for r in records}
    recorded = (interpretation.get("evidence_assessment") or {}).get("payloads", [])
    supporting_ids = interpretation.get("supporting_evidence_ids") or []
    missing = sorted({p["evidence_id"] for p in recorded
                      if p["evidence_id"] in supporting_ids
                      and p["payload_fingerprint"] not in available})
    resolvable = bool(supporting_ids) and not missing
    criteria.append(_criterion(
        "evidence_resolvable", resolvable,
        "Every supporting evidence payload is available." if resolvable else
        ("The interpretation cites no supporting evidence." if not supporting_ids else
         f"Supporting evidence {missing} cannot be resolved to the payloads the interpretation "
         f"read."), INCONSISTENT_PROVENANCE if supporting_ids else INSUFFICIENT_UNDISPUTED_EVIDENCE))

    # 6. Relevant to the DTO's purpose: the relevance role maps to the anchor,
    #    and the evidence was accepted under this binding.
    anchor = skeleton.get("anchor", {}).get("ea_reference", {}).get("concept_id")
    unbound = sorted({r.id for r in records if r.id in supporting_ids
                      and r.binding_id != binding.id})
    relevant = subjects.get(feedback.relevance_role) == anchor and not unbound
    criteria.append(_criterion(
        "relevant_to_purpose", relevant,
        f"The {feedback.relevance_role} is the DTO anchor {anchor}, and the evidence was "
        f"accepted under binding {binding.id}." if relevant else
        f"The {feedback.relevance_role} ({subjects.get(feedback.relevance_role)}) is not the DTO "
        f"anchor {anchor}, or evidence {unbound} was not accepted under binding {binding.id}.",
        NOT_APPLICABLE))

    # 7. Undisputed evidence alone meets the rule. Evidence the interpretation
    #    already found insufficient is assessed too, so its exclusion is recorded.
    cited_ids = list(dict.fromkeys([*supporting_ids, *(
        i["evidence_id"] for i in interpretation.get("insufficient_evidence") or [])]))
    support, executions, excluded = (
        undisputed_support(records, as_of, cited_ids, subjects, binding, feedback,
                           scope_data, context) if resolved else ([], [], []))
    required = rule.evidence_requirements.min_distinct_process_executions
    sufficient = resolved and len(executions) >= required
    criteria.append(_criterion(
        "sufficient_undisputed_evidence", sufficient if resolved else None,
        f"{len(executions)} distinct process execution(s) in undisputed evidence; rule {rule.id} "
        f"needs at least {required}." + (
            f" Excluded: {', '.join(sorted({e['evidence_id'] for e in excluded}))}."
            if excluded else ""),
        INSUFFICIENT_UNDISPUTED_EVIDENCE))

    # 8. The policy supports this relationship addition, and it is the rule's candidate.
    source_id, target_id = subjects.get(candidate.source), subjects.get(candidate.target)
    candidate_relationship = None
    if resolved:
        source, target = context.elements[source_id], context.elements[target_id]
        candidate_relationship = {
            "type": candidate.type,
            "source_ea_id": source_id, "source_type": source["type"], "source_name": source["name"],
            "target_ea_id": target_id, "target_type": target["type"], "target_name": target["name"]}
        matches_interpretation = (not allowed or (
            assessment.get("type"), assessment.get("source_ea_id"),
            assessment.get("target_ea_id")) == (candidate.type, source_id, target_id))
        supported = policy.supports(candidate.type, source["type"], target["type"]) and \
            matches_interpretation
        detail = (f"Adding a {candidate.type} from {source['type']} to {target['type']} is "
                  f"supported by policy {policy.id}." if supported else
                  f"Adding a {candidate.type} from {source['type']} to {target['type']} is not a "
                  f"supported proposal, or it is not the relationship the interpretation assessed.")
    else:
        supported, detail = None, "Not assessed: the identities are not resolved."
    criteria.append(_criterion("supported_candidate_relationship", supported, detail,
                               UNSUPPORTED_RELATIONSHIP_PATTERN))

    # 9. No equivalent direct relationship in the complete model.
    existing = (direct_relationships(context.relationships, candidate.type, source_id, target_id)
                if resolved else [])
    criteria.append(_criterion(
        "no_equivalent_direct_relationship", (not existing) if resolved else None,
        "Not assessed: the identities are not resolved." if not resolved else
        f"No direct {candidate.type} from {source_id} to {target_id} exists in the originating "
        f"EA model." if not existing else
        f"The originating EA model already has {', '.join(existing)}.", NOT_APPLICABLE))

    # 10. No alternative pattern of the rule needs semantic investigation.
    alternatives = (alternative_pattern_assessment(rule, source_id, target_id, context)
                    if resolved else {"status": NOT_ASSESSED, "patterns": []})
    detected = [p["pattern_id"] for p in alternatives["patterns"] if p["detected"]]
    criteria.append(_criterion(
        "no_supported_alternative_detected", (not detected) if resolved else None,
        "Not assessed: the identities are not resolved." if not resolved else
        "None of the rule's alternative patterns was found." if not detected else
        f"Alternative patterns {detected} were found in the originating EA model; the "
        f"interaction may already be represented. Automatic proposal generation is withheld "
        f"and the finding requires semantic investigation.",
        SEMANTIC_INVESTIGATION_REQUIRED))

    failed = [c for c in criteria if c["satisfied"] is False]
    outcomes = {c["outcome_if_not_satisfied"] for c in failed}
    outcome = next((o for o in OUTCOME_PRECEDENCE if o in outcomes), ELIGIBLE)
    result = {
        "assessment_id": "",
        "subject_id": interpretation["subject_id"],
        "interpretation_id": interpretation["interpretation_id"],
        "interpretation_classification": classification,
        "outcome": outcome,
        "proposal_authorised": outcome == ELIGIBLE,
        "reasons": [c["detail"] for c in failed],
        "criteria": criteria,
        "candidate_relationship": candidate_relationship,
        "evidence": {
            "assessed_as_of": as_of,
            "eligible_evidence_ids": list(dict.fromkeys(r.id for r in support)),
            "eligible_payload_fingerprints": [payload_fingerprint(r) for r in support],
            "distinct_process_executions": executions,
            "min_distinct_process_executions": required,
            "excluded": excluded,
        },
        "alternative_pattern_assessment": alternatives,
        "proposal_policy": policy_reference(policy),
        "originating_ea_model": {"model_id": context.model_id, "sha256": context.sha256},
        "analytical_context": interpretation.get("analytical_context"),
    }
    result["assessment_id"] = eligibility_record_id(result)
    return result


def assess_all(interpretations, records, binding, feedback, scope_data, skeleton, context,
               as_of=None):
    """An eligibility assessment for every interpretation (dicts), in order."""
    return [assess_eligibility(i, records, binding, feedback, scope_data, skeleton, context, as_of)
            for i in interpretations]

