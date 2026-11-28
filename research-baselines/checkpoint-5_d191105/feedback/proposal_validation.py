"""Proposal validation: is a corrective change proposal structurally admissible and
evidentially supported within the implemented constraints, in a given context?

validate_proposal() is a reusable operation. It is run when a proposal is
generated, and again immediately before an accepted proposal is applied
(feedback.application, Checkpoint 4), against the model being modified. It reassesses the proposal against the context
it is given (the EA model, scope, skeleton, configuration and evidence
available now) and never trusts what was true when the proposal was made.
Nothing is modified.

Checks, by category:
  schema          supported proposal schema version, feedback type and
                  operation, a complete relationship record, and a
                  candidate_key derived from the proposed content (Checkpoint 4)
  architectural   model identity and fingerprint, both endpoints exist with
                  the supported types, supported relationship type, direction,
                  no equivalent direct relationship
  evidential      evidence references present and resolvable, accepted under
                  the binding, relevant to the subjects, undisputed at the
                  validation time, meeting the rule's requirements without
                  double counting
  interpretation  the exact supporting interpretation exists, is intact,
                  concerns the subjects, supports the candidate, and was made
                  in the current analytical context
  eligibility     the assessment exists, is intact, authorises the proposal,
                  agrees with it, no alternative pattern was ignored, and it
                  can be reproduced now
  configuration   purpose profile, feedback configuration, semantic rule,
                  observation binding, selected scope, DTO skeleton and
                  proposal policy fingerprints match the current ones
  integrity       the proposal's content matches its proposal_id

A proposal_id establishes content identity, not permissibility: a proposal
whose content was altered and whose proposal_id was then recomputed passes
the integrity check, and is refused by the schema and architectural checks
instead (e.g. an unsupported operation or relationship type).

Status model. A failed check makes the proposal either:
  invalid  the proposal is wrong in itself: inconsistent with its support,
           structurally inadmissible, or its records have been altered
  stale    the proposal may have been right, but the context it rests on
           has changed (EA model, configuration, scope or skeleton, a
           relationship documented since, evidence missing or disputed
           since); it must be reassessed, not applied
The overall status is `invalid` if any invalid check fails, else `stale` if
any stale check fails, else `valid_within_supported_constraints`.

Only structural, evidential and provenance conditions are checked.
Semantic appropriateness is never assessed here and practitioner approval
stays pending. This is not an ArchiMate compliance validator.
"""

from feedback.config import FEEDBACK_TYPES, OPERATIONS, config_fingerprint
from feedback.eligibility import (
    ELIGIBLE,
    EXCLUDED_NOT_RELEVANT,
    alternative_pattern_assessment,
    assess_eligibility,
    context_mismatches,
    eligibility_record_id,
    policy_reference,
    undisputed_support,
)
from feedback.proposals import SCHEMA_VERSION, candidate_key, proposal_record_id
from fingerprint import content_fingerprint
from interpreters.dependency_conformance import (
    POTENTIAL_MISSING_RELATIONSHIP,
    analytical_context,
    direct_relationships,
    interpretation_record_id,
)
from runtime.evidence import EventValidationError
from runtime.evidence_assessment import UNDISPUTED, assess_evidence, payload_fingerprint
from runtime.invocation import InvocationValidator

VALID = "valid_within_supported_constraints"
STALE = "stale"
INVALID = "invalid"

SCHEMA, ARCHITECTURAL, EVIDENTIAL, INTERPRETATION, ELIGIBILITY, CONFIGURATION, INTEGRITY = (
    "schema", "architectural", "evidential", "interpretation", "eligibility", "configuration",
    "integrity")
# Which categories each validation dimension is made of.
DIMENSIONS = {
    "structural_admissibility": (SCHEMA, ARCHITECTURAL),
    "evidential_sufficiency": (EVIDENTIAL,),
    "provenance_consistency": (INTERPRETATION, ELIGIBILITY, CONFIGURATION, INTEGRITY),
}


SUPPORTED_SCHEMA_VERSIONS = (SCHEMA_VERSION,)
RELATIONSHIP_FIELDS = ("type", "source_ea_id", "source_type", "source_name", "target_ea_id",
                       "target_type", "target_name")
# Checks whose failure means the requested modification is not one this
# prototype supports at all (feedback.application reports unsupported_operation).
OPERATION_CHECKS = ("feedback_type_supported", "operation_supported",
                    "relationship_type_supported")


def _check(checks, name, category, passed, detail, if_failed):
    checks.append({"check": name, "category": category, "passed": bool(passed), "detail": detail,
                   "status_if_failed": if_failed})
    return bool(passed)


def _schema(checks, proposal, policy):
    """Supported schema, feedback type and operation, and a well-formed record.
    Returns whether the record is complete enough for the other checks."""
    version = proposal.get("schema_version")
    _check(checks, "schema_version_supported", SCHEMA, version in SUPPORTED_SCHEMA_VERSIONS,
           f"Proposal schema version {version!r}; supported: {list(SUPPORTED_SCHEMA_VERSIONS)}.",
           INVALID)
    feedback_type = proposal.get("feedback_type")
    _check(checks, "feedback_type_supported", SCHEMA,
           feedback_type in FEEDBACK_TYPES and feedback_type == policy.feedback_type,
           f"Feedback type {feedback_type!r}; policy {policy.id} supports "
           f"{policy.feedback_type!r} (implemented: {list(FEEDBACK_TYPES)}).", INVALID)
    operation = proposal.get("operation")
    _check(checks, "operation_supported", SCHEMA,
           operation in OPERATIONS and operation == policy.operation,
           f"Operation {operation!r}; policy {policy.id} supports {policy.operation!r} "
           f"(implemented: {list(OPERATIONS)}). Relationship deletion or modification and element "
           f"creation or deletion are not supported.", INVALID)

    rel, model = proposal.get("relationship"), proposal.get("originating_ea_model")
    missing = ([f for f in RELATIONSHIP_FIELDS if not isinstance(rel, dict) or not rel.get(f)]
               + [f"originating_ea_model.{f}" for f in ("model_id", "sha256")
                  if not isinstance(model, dict) or not model.get(f)]
               + [f for f in ("support",) if not isinstance(proposal.get(f), dict)])
    complete = _check(checks, "proposal_record_complete", SCHEMA, not missing,
                      "The proposal states a complete relationship, originating model and support."
                      if not missing else f"The proposal record is incomplete: {missing}.", INVALID)
    if complete:
        expected = candidate_key(operation, rel, model["sha256"])
        _check(checks, "candidate_key_consistent", SCHEMA,
               proposal.get("candidate_key") == expected,
               "The candidate_key is derived from the proposed operation, relationship and model."
               if proposal.get("candidate_key") == expected else
               f"The candidate_key {proposal.get('candidate_key')!r} is not the one derived from "
               f"the proposed content ({expected!r}).", INVALID)
    return complete


def _architectural(checks, proposal, policy, context):
    rel, model = proposal["relationship"], proposal["originating_ea_model"]
    _check(checks, "model_identity", ARCHITECTURAL, model.get("model_id") == context.model_id,
           f"Proposal model {model.get('model_id')}, model under assessment {context.model_id}.",
           STALE)
    same_model = model.get("sha256") == context.sha256
    _check(checks, "model_fingerprint", ARCHITECTURAL, same_model,
           "The originating EA model fingerprint matches the model under assessment." if same_model
           else f"The proposal was made for model sha256 {model.get('sha256')}, but the model "
                f"under assessment has sha256 {context.sha256}.", STALE)

    source, target = context.elements.get(rel["source_ea_id"]), context.elements.get(
        rel["target_ea_id"])
    for end, element in (("source", source), ("target", target)):
        _check(checks, f"{end}_endpoint_exists", ARCHITECTURAL, element is not None,
               f"{rel[f'{end}_ea_id']} is " + ("" if element else "not ") +
               "an element of the originating EA model.", INVALID)

    supported = [s for s in policy.supported_relationships if s.type == rel["type"]]
    _check(checks, "relationship_type_supported", ARCHITECTURAL, bool(supported),
           f"{rel['type']} is " + ("" if supported else "not ") + f"a relationship type policy "
           f"{policy.id} supports.", INVALID)
    for end, element in (("source", source), ("target", target)):
        expected = sorted({getattr(s, f"{end}_type") for s in supported})
        actual = element["type"] if element else None
        _check(checks, f"{end}_type", ARCHITECTURAL,
               actual in expected and actual == rel.get(f"{end}_type"),
               f"The {end} is a {actual} (proposal states {rel.get(f'{end}_type')}); a supported "
               f"{rel['type']} needs a {' or '.join(expected) or 'n/a'} {end}.", INVALID)

    forward = bool(source and target and policy.supports(rel["type"], source["type"],
                                                         target["type"]))
    reverse = bool(source and target and policy.supports(rel["type"], target["type"],
                                                         source["type"]))
    _check(checks, "relationship_direction", ARCHITECTURAL, forward,
           f"The {rel['type']} runs from the {source['type']} to the {target['type']}."
           if forward else
           "The relationship direction is reversed: the supported relationship runs from "
           "the target to the source." if reverse else
           "No supported direction exists between these endpoint types.", INVALID)

    existing = direct_relationships(context.relationships, rel["type"], rel["source_ea_id"],
                                    rel["target_ea_id"])
    _check(checks, "no_equivalent_direct_relationship", ARCHITECTURAL, not existing,
           "No equivalent direct relationship exists in the model under assessment."
           if not existing else
           f"The model under assessment already has {', '.join(existing)}: the relationship has "
           f"been documented.", STALE)
    return same_model


def _evidential(checks, proposal, records, binding, feedback, scope_data, skeleton, context,
                as_of):
    support, rel = proposal["support"], proposal["relationship"]
    rule = feedback.semantic_rule
    ids = support.get("supporting_evidence_ids") or []
    _check(checks, "evidence_references_present", EVIDENTIAL, bool(ids),
           f"{len(ids)} supporting evidence reference(s)." if ids else
           "The proposal cites no supporting evidence.", INVALID)

    evidence = assess_evidence(records, as_of)
    cited = set(support.get("supporting_payload_fingerprints") or [])
    known = {payload_fingerprint(r) for r in evidence.records}
    unresolvable = sorted({i for i in ids if not evidence.records_for(i)} |
                          {i for i in ids for r in evidence.records_for(i)
                           if evidence.status(i) == UNDISPUTED and payload_fingerprint(r) not in
                           cited})
    unresolvable += sorted(f"payload {fp[:12]}…" for fp in cited - known)
    resolvable = _check(
        checks, "evidence_resolvable", EVIDENTIAL, ids and not unresolvable,
        f"Every cited evidence payload is available at {as_of}." if not unresolvable else
        f"Cited evidence cannot be resolved to the payloads the proposal cites at {as_of}: "
        f"{unresolvable}.", STALE)

    disputed = [i for i in ids if evidence.status(i) not in (None, UNDISPUTED)]
    undisputed = _check(
        checks, "evidence_undisputed", EVIDENTIAL, not disputed,
        f"No cited evidence is disputed at {as_of}." if not disputed else
        f"Cited evidence {disputed} is disputed at {as_of}: the source has since reported "
        f"different payloads for the same event. It no longer supports the proposal.", STALE)

    try:
        validator = InvocationValidator(binding, feedback, scope_data, skeleton)
        rejected = []
        for i in ids:
            for r in evidence.records_for(i):
                try:
                    if r.binding_id != binding.id:
                        raise EventValidationError(f"accepted under binding {r.binding_id}")
                    validator.validate_event(r.raw_event)
                except EventValidationError as e:
                    rejected.append(f"{i}: {e}")
        detail = (f"Every cited payload is accepted under binding {binding.id}." if not rejected
                  else f"Not accepted under binding {binding.id}: {rejected}.")
    except ValueError as e:
        rejected, detail = ["binding"], f"Binding {binding.id} cannot be applied to this DTO: {e}"
    _check(checks, "evidence_accepted_under_binding", EVIDENTIAL, not rejected, detail, INVALID)

    subjects = {rule.candidate_relationship.source: rel["source_ea_id"],
                rule.candidate_relationship.target: rel["target_ea_id"]}
    supporting, executions, excluded = undisputed_support(
        records, as_of, ids, subjects, binding, feedback, scope_data, context)
    irrelevant = [e for e in excluded if e["kind"] == EXCLUDED_NOT_RELEVANT]
    _check(checks, "evidence_relevant_to_subjects", EVIDENTIAL, not irrelevant,
           "Every cited observation names the proposed source and target." if not irrelevant else
           f"Cited observations do not concern the proposed relationship: {irrelevant}.", INVALID)

    required = rule.evidence_requirements.min_distinct_process_executions
    _check(checks, "evidence_meets_rule", EVIDENTIAL, len(executions) >= required,
           f"{len(executions)} distinct process execution(s) in undisputed, relevant evidence "
           f"(each payload counted once); rule {rule.id} needs at least {required}." +
           (f" Excluded: {[e['evidence_id'] for e in excluded]}." if excluded else ""),
           STALE if not (resolvable and undisputed) else INVALID)


def _interpretation(checks, proposal, interpretation, current_context):
    rel, support = proposal["relationship"], proposal["support"]
    found = _check(checks, "interpretation_exists", INTERPRETATION, interpretation is not None,
                   f"Interpretation {support.get('interpretation_id')} is " +
                   ("available." if interpretation else "not available."), INVALID)
    interpretation = interpretation or {}
    intact = found and interpretation_record_id(interpretation) == support.get("interpretation_id")
    _check(checks, "interpretation_intact", INTERPRETATION, intact,
           "The interpretation's content matches the cited interpretation_id." if intact else
           "The interpretation's content does not match the cited interpretation_id.", INVALID)

    subjects = interpretation.get("architectural_subjects") or {}
    same_subjects = found and interpretation.get("subject_id") == support.get("subject_id") and \
        {rel["source_ea_id"], rel["target_ea_id"]} == {v for v in subjects.values()}
    _check(checks, "interpretation_concerns_subjects", INTERPRETATION, same_subjects,
           f"The interpretation concerns {sorted(subjects.values()) if subjects else None}; the "
           f"proposal concerns {sorted([rel['source_ea_id'], rel['target_ea_id']])}.", INVALID)

    assessment = interpretation.get("relationship_assessment") or {}
    supports = (interpretation.get("classification") == POTENTIAL_MISSING_RELATIONSHIP
                and (assessment.get("type"), assessment.get("source_ea_id"),
                     assessment.get("target_ea_id")) ==
                (rel["type"], rel["source_ea_id"], rel["target_ea_id"])
                and not assessment.get("present_in_originating_ea"))
    _check(checks, "interpretation_supports_candidate", INTERPRETATION, supports,
           f"The interpretation ({interpretation.get('classification')}) assessed a "
           f"{assessment.get('type')} from {assessment.get('source_ea_id')} to "
           f"{assessment.get('target_ea_id')}; the proposal adds a {rel['type']} from "
           f"{rel['source_ea_id']} to {rel['target_ea_id']}.", INVALID)

    recorded = interpretation.get("analytical_context") or {}
    mismatched = context_mismatches(recorded, current_context) if found else ["missing"]
    model_ok = recorded.get("originating_ea_model") == proposal["originating_ea_model"]
    _check(checks, "interpretation_context_current", INTERPRETATION, not mismatched and model_ok,
           "The interpretation was produced against the proposal's model and the current "
           "analytical context." if not mismatched and model_ok else
           f"The interpretation's analytical context differs from the current one: "
           f"{mismatched or ['originating_ea_model']}.", STALE if model_ok else INVALID)


def _eligibility(checks, proposal, assessment, reproduced, same_model, rule, context):
    support, rel = proposal["support"], proposal["relationship"]
    found = _check(checks, "eligibility_exists", ELIGIBILITY, assessment is not None,
                   f"Eligibility assessment {support.get('eligibility_assessment_id')} is " +
                   ("available." if assessment else "not available."), INVALID)
    assessment = assessment or {}
    intact = (found and eligibility_record_id(assessment) == support.get(
        "eligibility_assessment_id") and assessment.get("interpretation_id") == support.get(
        "interpretation_id"))
    _check(checks, "eligibility_intact", ELIGIBILITY, intact,
           "The assessment matches its id and refers to the cited interpretation." if intact else
           "The assessment does not match its id or refers to another interpretation.", INVALID)
    _check(checks, "eligibility_authorises", ELIGIBILITY,
           assessment.get("outcome") == ELIGIBLE and assessment.get("proposal_authorised"),
           f"Eligibility outcome: {assessment.get('outcome')}.", INVALID)

    evidence = assessment.get("evidence") or {}
    agrees = (found and assessment.get("candidate_relationship") == rel
              and evidence.get("eligible_evidence_ids") == support.get("supporting_evidence_ids")
              and evidence.get("eligible_payload_fingerprints") ==
              support.get("supporting_payload_fingerprints")
              and assessment.get("proposal_policy") == proposal.get("proposal_policy"))
    _check(checks, "proposal_consistent_with_eligibility", ELIGIBILITY, agrees,
           "The proposed relationship, evidence and policy are those of the eligibility "
           "assessment." if agrees else
           "The proposed relationship, evidence or policy differs from the eligibility "
           "assessment.", INVALID)

    alternatives = alternative_pattern_assessment(rule, rel["source_ea_id"], rel["target_ea_id"],
                                                  context) \
        if rel["source_ea_id"] in context.elements and rel["target_ea_id"] in context.elements \
        else {"patterns": []}
    detected = [p["pattern_id"] for p in alternatives["patterns"] if p["detected"]]
    _check(checks, "alternative_patterns_not_ignored", ELIGIBILITY, not detected,
           "None of the rule's alternative patterns is found in the model under assessment."
           if not detected else
           f"Alternative patterns {detected} are found in the model under assessment; the "
           f"proposal requires semantic investigation instead.", INVALID if same_model else STALE)

    _check(checks, "eligibility_reproducible", ELIGIBILITY,
           reproduced is not None and reproduced["outcome"] == ELIGIBLE,
           "Reassessing the interpretation in the current context authorises the proposal."
           if reproduced is not None and reproduced["outcome"] == ELIGIBLE else
           "Reassessing the interpretation in the current context does not authorise the "
           "proposal: " + (f"{reproduced['outcome']} ({'; '.join(reproduced['reasons'])})"
                           if reproduced else "the interpretation is not available."), STALE)


def _configuration(checks, proposal, current_context, policy):
    recorded = proposal.get("configuration_provenance") or {}
    current = {
        "purpose_profile": current_context["purpose_profile"],
        "feedback_configuration": current_context["feedback_configuration"],
        "semantic_rule": None,
        "observation_binding": current_context["observation_binding"],
        "selected_scope": current_context["selected_scope"],
        "dto_skeleton": current_context["dto_skeleton"],
        "proposal_policy": policy_reference(policy),
    }
    for name, value in current.items():
        if name == "semantic_rule":
            ours, theirs = proposal.get("semantic_rule"), current_context["semantic_rule"]
        elif name == "proposal_policy":
            ours, theirs = proposal.get("proposal_policy"), value
        else:
            ours, theirs = recorded.get(name), value
        same = ours == theirs
        _check(checks, f"{name}_fingerprint", CONFIGURATION, same,
               f"The {name.replace('_', ' ')} is the one the proposal was generated with."
               if same else
               f"The {name.replace('_', ' ')} has changed since the proposal was generated "
               f"(recorded {ours}, current {theirs}).", STALE)


def validate_proposal(proposal, interpretations, assessments, records, binding, feedback,
                      scope_data, skeleton, context, as_of):
    """Validate one proposal (a dict) in the given context, as known at as_of.

    interpretations, assessments: dicts, looked up by their ids.
    records: every accepted evidence payload (EvidenceStore.versions()).
    Returns the validation result (a dict)."""
    policy, rule = feedback.proposal_policy, feedback.semantic_rule
    support = proposal.get("support") or {}
    interpretation = next((i for i in interpretations
                           if i.get("interpretation_id") == support.get("interpretation_id")), None)
    assessment = next((a for a in assessments
                       if a.get("assessment_id") == support.get("eligibility_assessment_id")), None)
    current_context = analytical_context(binding, feedback, scope_data, skeleton, context,
                                         proposal.get("as_of"))
    checks = []

    intact = proposal_record_id(proposal) == proposal.get("proposal_id")
    _check(checks, "proposal_record_intact", INTEGRITY, intact,
           "The proposal's content matches its proposal_id." if intact else
           "The proposal's content does not match its proposal_id: it has been altered.", INVALID)
    reproduced = None
    if _schema(checks, proposal, policy):
        same_model = _architectural(checks, proposal, policy, context)
        _evidential(checks, proposal, records, binding, feedback, scope_data, skeleton, context,
                    as_of)
        _interpretation(checks, proposal, interpretation, current_context)
        reproduced = (assess_eligibility(interpretation, records, binding, feedback, scope_data,
                                         skeleton, context, as_of) if interpretation else None)
        _eligibility(checks, proposal, assessment, reproduced, same_model, rule, context)
        _configuration(checks, proposal, current_context, policy)

    failed = [c for c in checks if not c["passed"]]
    status = (INVALID if any(c["status_if_failed"] == INVALID for c in failed)
              else STALE if failed else VALID)
    result = {
        "validation_id": "",
        "proposal_id": proposal.get("proposal_id"),
        "candidate_key": proposal.get("candidate_key"),
        "validated_as_of": as_of,
        "validated_against": {
            "originating_ea_model": {"model_id": context.model_id, "sha256": context.sha256},
            "selected_scope_fingerprint": current_context["selected_scope"]["fingerprint"],
            "dto_skeleton_fingerprint": current_context["dto_skeleton"]["fingerprint"],
            "feedback_configuration_fingerprint": config_fingerprint(feedback),
            "observation_binding_fingerprint": config_fingerprint(binding),
        },
        "status": status,
        "dimensions": {
            **{name: all(c["passed"] for c in checks if c["category"] in categories)
               for name, categories in DIMENSIONS.items()},
            "semantic_appropriateness": "not_assessed: requires practitioner review",
            "practitioner_approval": "pending",
        },
        "failed_checks": [c["check"] for c in failed],
        "checks": checks,
        "reproduced_eligibility_outcome": reproduced["outcome"] if reproduced else None,
        "note": "Valid only within the supported structural, evidential and provenance "
                "constraints; this is not an ArchiMate compliance check and says nothing about "
                "semantic appropriateness.",
    }
    result["validation_id"] = validation_record_id(result)
    return result


def validation_record_id(result):
    """The exact-record reference of a validation result (a dict)."""
    return "validation:" + content_fingerprint(
        {k: v for k, v in result.items() if k != "validation_id"})


def with_validation(proposal, result):
    """The proposal with its validation summary filled in. The proposal_id is
    unchanged: validation is status, not proposed content."""
    return {**proposal, "validation": {"status": result["status"],
                                       "validation_id": result["validation_id"],
                                       "validated_as_of": result["validated_as_of"],
                                       "failed_checks": result["failed_checks"]}}
