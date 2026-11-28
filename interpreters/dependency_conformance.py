"""Dependency conformance interpreter: compare observed service invocations
with architectural knowledge, and classify potential architectural discrepancies.

Inputs, and nothing else:
- accepted service_invocation evidence (runtime.invocation)
- the binding's identity mappings
- the feedback configuration and its semantic rule
- the DTO's selected scope and skeleton (read only)
- the complete EA model the DTO was constructed from (ResolutionContext),
  checked to have the same model ID and sha256 as the selected scope

For each subject (the resolved service and process, or the operational
identities that could not be resolved) the interpreter classifies:

  documented_dependency           the direct candidate relationship is in the selected scope
  outside_selected_scope          it is in the complete model, not in the selected scope
  potential_missing_relationship  it is in neither: a candidate discrepancy for investigation
  unresolved_identity             an identity has no usable mapping in its resolution context
  ambiguous_identity              an identity is mapped to more than one element
  insufficient_evidence           the observations do not meet the rule's evidence requirements
  unsupported_relationship_pattern  no rule applies, or the elements have the wrong types

Only the last four withhold any relationship conclusion. Nothing here
changes the model, the selected scope or the skeleton; an interpretation is
a traceable finding, not a change proposal.

Evidence (Checkpoint 3): the interpreter reads every distinct payload it is
given (EvidenceStore.versions()), assessed at as_of by
runtime.evidence_assessment, so the payload that happened to arrive first
is not preferred. An evidence identity with several payloads known at as_of
is disputed: each payload is interpreted for the subject it names, the
classification is drawn as before (a historical record of what was
inferred), and evidence_assessment states which supporting evidence is
disputed. Whether undisputed evidence alone is sufficient for corrective
feedback is decided by feedback.eligibility, not here.

Identity (Checkpoint 3): `id` (also `subject_id`) names the architectural
subjects and stays the same across conditions, so interpretations of the
same subjects can be compared. `interpretation_id` identifies one exact
record: the sha256 of its canonical JSON (fingerprint.canonical_json), which
includes the analytical context (model, scope, skeleton, purpose profile,
feedback configuration, semantic rule, binding, interpreter, as_of), the
supporting payloads and their dispute status. No generation timestamp is
included, so equivalent inputs give the same interpretation_id.
"""

from dataclasses import asdict, dataclass, field

from archimate.archi_file import load_model
from feedback.config import SELECTED_SCOPE, config_fingerprint
from fingerprint import content_fingerprint, sha256_of
from runtime.evidence import parse_timestamp
from runtime.evidence_assessment import (
    DISPUTED,
    assess_evidence,
    known_at_text,
    payload_fingerprint,
)
from runtime.identity import AMBIGUOUS, RESOLVED, UNRESOLVED, resolve_identity
from runtime.validator import check_same_model

INTERPRETER = "dependency_conformance"
# 1.1 (Checkpoint 3): every distinct payload is read, disputes are reported,
# and records carry subject_id, interpretation_id and analytical_context.
INTERPRETER_VERSION = "1.1"

DOCUMENTED_DEPENDENCY = "documented_dependency"
OUTSIDE_SELECTED_SCOPE = "outside_selected_scope"
POTENTIAL_MISSING_RELATIONSHIP = "potential_missing_relationship"
UNRESOLVED_IDENTITY = "unresolved_identity"
AMBIGUOUS_IDENTITY = "ambiguous_identity"
INSUFFICIENT_EVIDENCE = "insufficient_evidence"
UNSUPPORTED_RELATIONSHIP_PATTERN = "unsupported_relationship_pattern"

CLASSIFICATIONS = (DOCUMENTED_DEPENDENCY, OUTSIDE_SELECTED_SCOPE, POTENTIAL_MISSING_RELATIONSHIP,
                   UNRESOLVED_IDENTITY, AMBIGUOUS_IDENTITY, INSUFFICIENT_EVIDENCE,
                   UNSUPPORTED_RELATIONSHIP_PATTERN)
# Classifications under which no relationship conclusion is drawn at all.
NO_CONCLUSION = (UNRESOLVED_IDENTITY, AMBIGUOUS_IDENTITY, INSUFFICIENT_EVIDENCE,
                 UNSUPPORTED_RELATIONSHIP_PATTERN)

INTERPRETER_LIMITATIONS = (
    "Only the direct candidate relationship and the rule's alternative patterns were checked; "
    "ArchiMate relationship derivation was not applied.",
    "The observations are synthetic and were not collected from an organisation.",
)


class ResolutionContextError(ValueError):
    """The complete EA model is not the one the DTO was constructed from."""


@dataclass(frozen=True)
class ResolutionContext:
    """The complete originating EA model, for resolving identities and
    relationships beyond the selected scope. Never merged into the scope."""
    model_id: str
    sha256: str
    file: str
    elements: dict          # id -> {"type", "name"}
    relationships: tuple    # (id, type, source_id, target_id)


def load_resolution_context(model_path, scope_data, skeleton):
    """Load the complete model, after checking that the selected scope and the
    skeleton were built from exactly this file (model ID and sha256)."""
    model_id, scope_sha256 = check_same_model(scope_data, skeleton)
    model, nodes, relationships = load_model(model_path)
    sha256 = sha256_of(model_path)
    skeleton_sha256 = skeleton.get("source", {}).get("model_sha256")
    if model["id"] != model_id or sha256 != scope_sha256 or (
            skeleton_sha256 and sha256 != skeleton_sha256):
        raise ResolutionContextError(
            f"{model_path} (model {model['id']}, sha256 {sha256}) is not the model the DTO was "
            f"constructed from (model {model_id}, sha256 {scope_sha256})")
    return ResolutionContext(
        model_id=model_id,
        sha256=sha256,
        file=str(model_path),
        elements={i: {"type": n["type"], "name": n["name"]} for i, n in nodes.items()
                  if not n["type"].endswith("Relationship")},
        relationships=tuple((r["id"], r["type"], r["source"], r["target"]) for r in relationships),
    )


@dataclass
class DependencyInterpretation:
    id: str                                  # the subject: stable across conditions
    subject_id: str                          # = id
    interpretation_id: str                   # this exact record (interpretation_record_id)
    interpreter: str
    interpreter_version: str
    classification: str
    purpose_profile: dict                    # {"id", "version"}
    construction_id: str | None
    feedback_configuration: dict             # {"id", "version"}
    originating_ea_model: dict               # {"model_id", "sha256"}
    semantic_rule: dict                      # {"id", "version"}
    operational_identities: dict             # role -> [operational identities]
    identity_resolution: dict                # role -> [IdentityResolution as dict]
    architectural_subjects: dict             # "<role>_ea_id" -> EA id, None if unresolved
    scope_membership: dict                   # "<role>_in_selected_scope" -> bool or None
    relationship_assessment: dict | None     # None when no relationship was assessed
    supporting_evidence_ids: list[str]
    insufficient_evidence: list[dict]        # [{"evidence_id", "reason"}]
    evidence_assessment: dict                # disputed and undisputed evidence of this subject
    process_execution_ids: list[str]
    first_observed_at: str
    last_observed_at: str
    known_since: str
    as_of: str
    analytical_context: dict                 # analytical_context()
    rationale: str
    limitations: list[str] = field(default_factory=list)
    unresolved_conditions: list[str] = field(default_factory=list)


def interpretation_record_id(record):
    """The exact-record reference of an interpretation (a dict, as
    serialised): its content fingerprint, without interpretation_id itself."""
    return "interpretation:" + content_fingerprint(
        {k: v for k, v in record.items() if k != "interpretation_id"})


def analytical_context(binding, feedback, scope_data, skeleton, context, as_of):
    """Everything besides the evidence that an interpretation depends on, by
    content identity. File sha256 values recorded by earlier activities are
    reused (model, traversal rules, purpose profile); parsed configuration
    and in-memory artefacts get content fingerprints."""
    profile = skeleton.get("purpose_profile", {})
    rule = feedback.semantic_rule
    return {
        "interpreter": {"id": INTERPRETER, "version": INTERPRETER_VERSION},
        "originating_ea_model": {"model_id": context.model_id, "sha256": context.sha256},
        "selected_scope": {
            "fingerprint": content_fingerprint(scope_data),
            "traversal_rules_sha256": scope_data.get("selection", {}).get("rule_set_sha256")},
        "dto_skeleton": {"construction_id": skeleton.get("construction_id"),
                         "fingerprint": content_fingerprint(skeleton)},
        "purpose_profile": {"id": profile.get("id"), "version": profile.get("version"),
                            "sha256": profile.get("sha256")},
        "feedback_configuration": {"id": feedback.id, "version": feedback.version,
                                   "fingerprint": config_fingerprint(feedback)},
        "semantic_rule": {"id": rule.id, "version": rule.version,
                          "fingerprint": config_fingerprint(rule)},
        "observation_binding": {"id": binding.id, "fingerprint": config_fingerprint(binding)},
        "as_of": as_of,
    }


def _scope_elements(scope_data):
    return {e["id"]: {"type": e["type"], "name": e["name"]} for e in scope_data["elements"]}


def _scope_relationships(scope_data):
    return tuple((r["id"], r["type"], r["source_id"], r["target_id"])
                 for r in scope_data["relationships"])


def direct_relationships(relationships, rel_type, source_id, target_id):
    return sorted(r[0] for r in relationships
                  if r[1] == rel_type and r[2] == source_id and r[3] == target_id)


def pattern_paths(relationships, elements, start, end, steps):
    """Relationship ID paths from start to end following the pattern steps."""
    frontier = [(start, [])]
    for step in steps:
        following = []
        for node, path in frontier:
            for rel_id, rel_type, source, target in relationships:
                if rel_type != step.relationship:
                    continue
                if step.direction == "outgoing" and source == node:
                    other = target
                elif step.direction == "incoming" and target == node:
                    other = source
                else:
                    continue
                if elements.get(other, {}).get("type") == step.element_type:
                    following.append((other, path + [rel_id]))
        frontier = following
    return sorted(path for node, path in frontier if node == end)


def _name(subject):
    return f"{subject['ea_name']} ({subject['ea_id']}, {subject['ea_type']})"


def _assess_relationship(rule, subjects, scope_rels, scope_elements, context):
    """The candidate relationship, its reverse, other direct relationships and
    alternative patterns, in the selected scope and the complete model."""
    candidate = rule.candidate_relationship
    source, target = subjects[candidate.source]["ea_id"], subjects[candidate.target]["ea_id"]
    model_rels = context.relationships
    in_scope = direct_relationships(scope_rels, candidate.type, source, target)
    in_model = direct_relationships(model_rels, candidate.type, source, target)
    return {
        "type": candidate.type,
        "source_role": candidate.source,
        "target_role": candidate.target,
        "source_ea_id": source,
        "target_ea_id": target,
        "present_in_selected_scope": bool(in_scope),
        "present_in_originating_ea": bool(in_model),
        "selected_scope_relationship_ids": in_scope,
        "originating_ea_relationship_ids": in_model,
        # Same type, opposite direction: never counts as the candidate.
        "reverse_direction_relationship_ids": direct_relationships(model_rels, candidate.type,
                                                                   target, source),
        # Relationships of other types between the two elements, either direction.
        "other_direct_relationships": [
            {"id": r[0], "type": r[1], "source_ea_id": r[2], "target_ea_id": r[3]}
            for r in sorted(model_rels)
            if {r[2], r[3]} == {source, target} and r[1] != candidate.type],
        "alternative_patterns": [
            {"id": p.id, "description": p.description,
             "originating_ea_paths": pattern_paths(model_rels, context.elements, source, target,
                                                   p.path),
             "selected_scope_paths": pattern_paths(scope_rels, scope_elements, source, target,
                                                   p.path)}
            for p in rule.alternative_patterns],
    }


def _relationship_rationale(classification, rule, subjects, assessment, context):
    candidate = rule.candidate_relationship
    svc, proc = subjects[candidate.source], subjects[candidate.target]
    observed = (f"Accepted operational observations show executions of {_name(proc)} invoking "
                f"{_name(svc)}.")
    expected = f"The expected direct {candidate.type} from {svc['ea_name']} to {proc['ea_name']}"
    if classification == DOCUMENTED_DEPENDENCY:
        text = (f"{observed} {expected} "
                f"({', '.join(assessment['selected_scope_relationship_ids'])}) is in the selected "
                f"architectural subset. No missing-relationship discrepancy is established.")
    elif classification == OUTSIDE_SELECTED_SCOPE:
        text = (f"{observed} {expected} "
                f"({', '.join(assessment['originating_ea_relationship_ids'])}) is in the "
                f"originating EA model but not in the selected architectural subset. This concerns "
                f"purpose-specific scoping, not necessarily a modelling error; the scope may "
                f"warrant review if the dependency is relevant to the purpose. No "
                f"missing-relationship discrepancy is established.")
    else:
        text = (f"{observed} Both identities are resolved and the evidence meets rule "
                f"{rule.id} v{rule.version}, but {expected[0].lower()}{expected[1:]} is not "
                f"represented in the originating EA model (sha256 {context.sha256[:12]}…). This is "
                f"a candidate discrepancy for investigation; it does not establish that the EA "
                f"model is incorrect.")
    found = [p["id"] for p in assessment["alternative_patterns"] if p["originating_ea_paths"]]
    if found and classification != DOCUMENTED_DEPENDENCY:
        text += (f" The interaction may already be represented through alternative patterns "
                 f"{found}; review these before treating the direct relationship as missing.")
    if assessment["reverse_direction_relationship_ids"]:
        text += (f" A {candidate.type} in the opposite direction exists "
                 f"({', '.join(assessment['reverse_direction_relationship_ids'])}); it does not "
                 f"match the rule's direction.")
    return text


def interpret_dependencies(records, binding, feedback, scope_data, skeleton, context, as_of):
    """DependencyInterpretation records for the invocation evidence known and
    in effect by as_of, one per subject, sorted by ID.

    records: runtime.invocation.InvocationRecord (accepted evidence)
    binding: runtime.invocation.ObservationBinding (its identity mappings)
    context: ResolutionContext for the model the skeleton was built from"""
    if feedback.interpreter != INTERPRETER:
        raise ValueError(f"Feedback configuration names interpreter '{feedback.interpreter}'")
    model_id, scope_sha256 = check_same_model(scope_data, skeleton)
    if (context.model_id, context.sha256) != (model_id, scope_sha256):
        raise ResolutionContextError(
            f"Resolution context {context.file} is not the model the DTO was constructed from")

    rule = feedback.semantic_rule
    roles = list(rule.required_identities)
    scope_elements, scope_rels = _scope_elements(scope_data), _scope_relationships(scope_data)
    contexts = {SELECTED_SCOPE: scope_elements}
    analytical = analytical_context(binding, feedback, scope_data, skeleton, context, as_of)

    # Accepted evidence known and in effect by as_of: every distinct payload,
    # identical repeats once, disputed identities marked.
    evidence = assess_evidence(records, as_of)

    # 1. Resolve identities and group the evidence by subject.
    groups = {}
    for record in evidence.records:
        if record.observation_type != rule.observation_type:
            key = ("unsupported", record.observation_type,
                   *(record.operational_identities.get(r, "") for r in roles))
            groups.setdefault(key, {"records": [], "resolutions": None})["records"].append(record)
            continue
        resolutions = {
            role: resolve_identity(role, record.operational_identities[role],
                                   binding.identity_mappings,
                                   contexts.get(feedback.identity_resolution[role], context.elements),
                                   feedback.identity_resolution[role])
            for role in roles}
        key = tuple(r.ea_id if r.status == RESOLVED else f"{r.status}:{r.operational_identity}"
                    for r in resolutions.values())
        group = groups.setdefault(key, {"records": [], "resolutions": {role: {} for role in roles}})
        group["records"].append(record)
        for role, resolution in resolutions.items():
            group["resolutions"][role].setdefault(resolution.operational_identity, resolution)

    # 2. Classify each subject.
    results = []
    for key, group in groups.items():
        results.append(_interpret_group(key, group, rule, roles, feedback, skeleton,
                                        scope_elements, scope_rels, context, as_of, evidence,
                                        analytical))
    return sorted(results, key=lambda r: r.id)


def _evidence_assessment(records, evidence, conditions):
    """Which of a subject's evidence is disputed at as_of, with the payloads
    read for this subject and, for disputed identities, all competing ones."""
    ids = list(dict.fromkeys(r.id for r in records))
    disputed = [i for i in ids if evidence.status(i) == DISPUTED]
    for i in disputed:
        identity = evidence.identities[i]
        conditions.append(
            f"Evidence {i} is disputed: the source reported {len(identity.payload_fingerprints)} "
            f"different payloads for the same event (disputed since {identity.disputed_since}); it "
            f"cannot independently support corrective feedback.")
    return {
        "undisputed_evidence_ids": [i for i in ids if i not in disputed],
        "disputed_evidence_ids": disputed,
        "payloads": [{"evidence_id": r.id, "payload_fingerprint": payload_fingerprint(r),
                      "status": evidence.status(r.id)} for r in records],
        "disputes": [{"evidence_id": i,
                      "disputed_since": evidence.identities[i].disputed_since,
                      "competing_payload_fingerprints":
                          evidence.identities[i].payload_fingerprints}
                     for i in disputed],
    }


def _interpret_group(key, group, rule, roles, feedback, skeleton, scope_elements, scope_rels,
                     context, as_of, evidence, analytical):
    records = group["records"]
    limitations = [*rule.limitations, *INTERPRETER_LIMITATIONS]
    conditions, assessment, insufficient = [], None, []
    supporting = list(dict.fromkeys(r.id for r in records))
    subjects = {}

    if group["resolutions"] is None:
        classification = UNSUPPORTED_RELATIONSHIP_PATTERN
        observation_type = records[0].observation_type
        conditions.append(f"No semantic rule supports '{observation_type}' observations "
                          f"(rule {rule.id} reads '{rule.observation_type}').")
        resolutions = {role: [] for role in roles}
        rationale = "The observation cannot be interpreted with a supported semantic rule. " \
                    "No relationship conclusion is drawn."
    else:
        resolutions = {role: list(by_value.values())
                       for role, by_value in group["resolutions"].items()}
        for role in roles:
            (first, *_) = resolutions[role]
            if first.status == RESOLVED:
                subjects[role] = {"ea_id": first.ea_id, "ea_type": first.ea_type,
                                  "ea_name": first.ea_name}
        statuses = {r.status for rs in resolutions.values() for r in rs}
        if UNRESOLVED in statuses or AMBIGUOUS in statuses:
            classification = UNRESOLVED_IDENTITY if UNRESOLVED in statuses else AMBIGUOUS_IDENTITY
            conditions += [r.reason for rs in resolutions.values() for r in rs if r.reason]
            rationale = ("One or more operational identities cannot be resolved unambiguously "
                         "to EA elements, so no relationship conclusion can be established.")
        else:
            wrong = [f"{role} '{subjects[role]['ea_name']}' ({subjects[role]['ea_id']}) is a "
                     f"{subjects[role]['ea_type']}, but rule {rule.id} needs a "
                     f"{rule.required_identities[role]}"
                     for role in roles
                     if subjects[role]["ea_type"] != rule.required_identities[role]]
            if wrong:
                classification = UNSUPPORTED_RELATIONSHIP_PATTERN
                conditions += wrong
                rationale = ("The resolved architectural elements do not form an element "
                             "combination the semantic rule supports, so no relationship "
                             "conclusion is drawn.")
            else:
                classification, assessment, rationale, supporting, insufficient = \
                    _assess_evidence(records, rule, subjects, scope_rels, scope_elements,
                                     context, conditions)

    executions = sorted({r.correlation.get("process_execution_id") for r in records
                         if r.correlation.get("process_execution_id")})
    profile = skeleton.get("purpose_profile", {})
    subject_id = f"{INTERPRETER}:" + ":".join(key)
    evidence_assessment = _evidence_assessment(records, evidence, conditions)
    interpretation = DependencyInterpretation(
        id=subject_id,
        subject_id=subject_id,
        interpretation_id="",
        interpreter=INTERPRETER,
        interpreter_version=INTERPRETER_VERSION,
        classification=classification,
        purpose_profile={"id": profile.get("id"), "version": profile.get("version")},
        construction_id=skeleton.get("construction_id"),
        feedback_configuration={"id": feedback.id, "version": feedback.version},
        originating_ea_model={"model_id": context.model_id, "sha256": context.sha256},
        semantic_rule={"id": rule.id, "version": rule.version},
        operational_identities={role: sorted({r.operational_identities.get(role) for r in records
                                              if r.operational_identities.get(role)})
                                for role in roles},
        identity_resolution={role: [asdict(r) for r in rs] for role, rs in resolutions.items()},
        architectural_subjects={f"{role}_ea_id": subjects.get(role, {}).get("ea_id")
                                for role in roles},
        scope_membership={f"{role}_in_selected_scope":
                          (subjects[role]["ea_id"] in scope_elements if role in subjects else None)
                          for role in roles},
        relationship_assessment=assessment,
        supporting_evidence_ids=supporting,
        insufficient_evidence=insufficient,
        evidence_assessment=evidence_assessment,
        process_execution_ids=executions,
        first_observed_at=min((r.event_time for r in records), key=parse_timestamp),
        last_observed_at=max((r.event_time for r in records), key=parse_timestamp),
        known_since=max((known_at_text(r) for r in records), key=parse_timestamp),
        as_of=as_of,
        analytical_context=analytical,
        rationale=rationale,
        limitations=limitations,
        unresolved_conditions=conditions,
    )
    interpretation.interpretation_id = interpretation_record_id(asdict(interpretation))
    return interpretation


def _assess_evidence(records, rule, subjects, scope_rels, scope_elements, context, conditions):
    """Check the rule's evidence requirements, then assess the relationship.
    Returns (classification, assessment, rationale, supporting ids, insufficient)."""
    requirements = rule.evidence_requirements
    qualifying, insufficient = [], []
    for r in records:
        missing = [f for f in requirements.required_observation_fields if not r.correlation.get(f)]
        if missing:
            item = {"evidence_id": r.id, "reason": f"does not report {', '.join(missing)}"}
            if item not in insufficient:
                insufficient.append(item)
        else:
            qualifying.append(r)
    executions = {r.correlation.get("process_execution_id") or r.id for r in qualifying}
    if len(executions) < requirements.min_distinct_process_executions:
        conditions.append(
            f"{len(executions)} qualifying process execution(s) observed; rule {rule.id} needs "
            f"at least {requirements.min_distinct_process_executions}.")
        return (INSUFFICIENT_EVIDENCE, None,
                "The accepted observations do not meet the semantic rule's evidence "
                "requirements, so no relationship conclusion is drawn.", [], insufficient)

    assessment = _assess_relationship(rule, subjects, scope_rels, scope_elements, context)
    if assessment["present_in_selected_scope"]:
        classification = DOCUMENTED_DEPENDENCY
    elif assessment["present_in_originating_ea"]:
        classification = OUTSIDE_SELECTED_SCOPE
    else:
        classification = POTENTIAL_MISSING_RELATIONSHIP
        conditions.append("Semantic review is required to decide whether the interaction "
                          "warrants an architectural relationship.")
    rationale = _relationship_rationale(classification, rule, subjects, assessment, context)
    return (classification, assessment, rationale, list(dict.fromkeys(r.id for r in qualifying)),
            insufficient)


def interpretation_report(interpretations, feedback, skeleton, context, as_of, input_name=None):
    """The machine-readable output file for a set of interpretations."""
    profile = skeleton.get("purpose_profile", {})
    return {
        "interpreter": INTERPRETER,
        "interpreter_version": INTERPRETER_VERSION,
        "purpose_profile": profile.get("id"),
        "purpose_profile_version": profile.get("version"),
        "construction_id": skeleton.get("construction_id"),
        "feedback_configuration": {"id": feedback.id, "version": feedback.version},
        "semantic_rule": {"id": feedback.semantic_rule.id,
                          "version": feedback.semantic_rule.version},
        "originating_ea_model": {"model_id": context.model_id, "sha256": context.sha256},
        "input": input_name,
        "as_of": as_of,
        "interpretations": [asdict(i) for i in interpretations],
    }
