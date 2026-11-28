"""ProcessExecution representations: lifecycle observations correlated into executions at an assessment time (Checkpoint 6B).

A BusinessProcess is an architectural process definition; a ProcessExecution
is one operational execution of it. Many executions correspond to the same
BusinessProcess, and each keeps its own identity (runtime.lifecycle.execution_id:
source, process-definition key and execution id).

Executions are established at an explicit as_of from every distinct payload
the evidence store holds (EvidenceStore.versions()). Temporal availability and
evidence-identity disputes come unchanged from runtime.evidence_assessment:
a payload counts only once it is known (its ingestion time and event time are
not later than as_of), and an evidence identity with two distinct known
payloads is disputed. The result depends only on the payloads and as_of, not
on the order of arrival, so an earlier as_of replays an earlier assessment.

Each observed transition (started_at, completed_at) is assessed separately:
  not_observed  no known observation asserts it
  established   at least one undisputed observation asserts it, and every
                known payload asserting it (disputed or not) gives the same
                event time; several undisputed observations agreeing
                corroborate it and count once
  conflicting   known payloads assert different event times (a lifecycle
                conflict between distinct evidence identities, or within a
                disputed one)
  disputed_only only payloads of disputed evidence identities assert it
A disputed evidence identity never supports a transition on its own. If
undisputed observations establish the transition and the disputed payloads
agree with it, the transition stands and the dispute is reported; if any
payload disagrees, the transition is conflicting.

The lifecycle assessment is about the evidence, not the execution:
  complete      started_at and completed_at established, completed_at >= started_at
  incomplete    started_at established, no completion observed
  unresolved    completion established, no start observed
  inconsistent  both established, completed_at before started_at
  disputed      any transition conflicting or disputed_only
Precedence: disputed, inconsistent, unresolved, incomplete, complete.

Derived attributes are established only from a complete or incomplete
lifecycle: execution_status is 'completed' or 'running' (the profile's
values; 'running' means no completion was known at as_of). duration_seconds
= completed_at - started_at in seconds, from event times, for a complete
lifecycle only. Nothing is imputed: an unresolved, inconsistent or disputed
execution has no status and no duration, and the reason is recorded.
"""

from datetime import timezone

from fingerprint import content_fingerprint
from runtime.evidence_assessment import DISPUTED, assess_evidence, is_known, payload_fingerprint
from runtime.evidence import parse_timestamp
from runtime.lifecycle import PROCESS_COMPLETED, PROCESS_STARTED, SUPPORTED_EVENT_TYPES

OPERATIONAL_TYPE = "ProcessExecution"
STARTED_AT, COMPLETED_AT = SUPPORTED_EVENT_TYPES[PROCESS_STARTED], SUPPORTED_EVENT_TYPES[PROCESS_COMPLETED]
TRANSITIONS = (STARTED_AT, COMPLETED_AT)

NOT_OBSERVED, ESTABLISHED, CONFLICTING, DISPUTED_ONLY = (
    "not_observed", "established", "conflicting", "disputed_only")
COMPLETE, INCOMPLETE, UNRESOLVED, INCONSISTENT, DISPUTED_LIFECYCLE = (
    "complete", "incomplete", "unresolved", "inconsistent", "disputed")
LIFECYCLE_STATUSES = (COMPLETE, INCOMPLETE, UNRESOLVED, INCONSISTENT, DISPUTED_LIFECYCLE)
RUNNING, COMPLETED = "running", "completed"

DERIVATIONS = {
    "execution_status": {
        "rule": "execution-status-v1",
        "derived_from": [STARTED_AT, COMPLETED_AT],
        "definition": "completed when the lifecycle is complete; running when started_at is "
                      "established and no completion is known at as_of; not established for an "
                      "unresolved, inconsistent or disputed lifecycle",
    },
    "duration_seconds": {
        "rule": "duration-from-event-times-v1",
        "derived_from": [STARTED_AT, COMPLETED_AT],
        "unit": "seconds",
        "definition": "completed_at minus started_at (event times, not ingestion times), "
                      "for a complete lifecycle only; zero is valid, negative is inconsistent",
    },
}

LIMITATIONS = [
    "execution_ids_are_assumed_local_to_source_and_process_definition",
    "no_cross_source_execution_correlation",
    "knowledge_time_is_source_reported_ingestion_time",
    "running_means_no_completion_known_at_as_of_not_that_the_execution_is_still_active",
]


def canonical_time(dt):
    """A timestamp in UTC with a 'Z' suffix, so equal instants print equally."""
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _transition(attribute, payloads, disputed_ids):
    asserting = [p for p in payloads if p.target_attribute == attribute]
    if not asserting:
        return {"status": NOT_OBSERVED, "value": None, "evidence_ids": [],
                "corroborated": False, "asserted_values": []}
    by_value = {}
    for p in asserting:
        by_value.setdefault(parse_timestamp(p.event_time), set()).add(p.id)
    asserted = [{"value": canonical_time(t),
                 "evidence_ids": sorted(i for i in ids if i not in disputed_ids),
                 "disputed_evidence_ids": sorted(i for i in ids if i in disputed_ids)}
                for t, ids in sorted(by_value.items())]
    supporting = sorted({p.id for p in asserting if p.id not in disputed_ids})
    if len(by_value) > 1:
        status = CONFLICTING
    elif not supporting:
        status = DISPUTED_ONLY
    else:
        status = ESTABLISHED
    return {
        "status": status,
        "value": asserted[0]["value"] if status == ESTABLISHED else None,
        "evidence_ids": supporting if status == ESTABLISHED else [],
        "corroborated": status == ESTABLISHED and len(supporting) > 1,
        "asserted_values": asserted,
    }


def _lifecycle(transitions):
    started, completed = transitions[STARTED_AT], transitions[COMPLETED_AT]
    problems = [a for a in TRANSITIONS if transitions[a]["status"] in (CONFLICTING, DISPUTED_ONLY)]
    if problems:
        details = "; ".join(
            f"{a}: " + ("known observations assert different event times"
                        if transitions[a]["status"] == CONFLICTING
                        else "only disputed evidence identities assert it")
            for a in problems)
        return DISPUTED_LIFECYCLE, f"Disputed lifecycle ({details}); no conflict resolution is " \
                                   "performed."
    if started["status"] == ESTABLISHED and completed["status"] == ESTABLISHED:
        if parse_timestamp(completed["value"]) < parse_timestamp(started["value"]):
            return INCONSISTENT, "completed_at precedes started_at in event time."
        return COMPLETE, "started_at and completed_at are established."
    if started["status"] == ESTABLISHED:
        return INCOMPLETE, "started_at is established; no completion is known at as_of."
    return UNRESOLVED, "A completion is established but no start is known at as_of; the " \
                       "duration cannot be derived and is not imputed."


def _derived(status, transitions, supporting_ids):
    execution_status = {COMPLETE: COMPLETED, INCOMPLETE: RUNNING}.get(status)
    duration = None
    if status == COMPLETE:
        duration = (parse_timestamp(transitions[COMPLETED_AT]["value"])
                    - parse_timestamp(transitions[STARTED_AT]["value"])).total_seconds()
    reason = None if execution_status else f"Not established: the lifecycle is {status}."
    return {
        "execution_status": {"value": execution_status, "established": execution_status is not None,
                             **DERIVATIONS["execution_status"],
                             "evidence_ids": supporting_ids if execution_status else [],
                             **({"reason": reason} if reason else {})},
        "duration_seconds": {"value": duration, "established": duration is not None,
                             **DERIVATIONS["duration_seconds"],
                             "evidence_ids": supporting_ids if duration is not None else [],
                             **({} if duration is not None else {
                                 "reason": reason or "Not established: no completion is known "
                                                     "at as_of."})},
    }


def establish_executions(observations, as_of, context):
    """ProcessExecution representations at as_of.

    observations: every distinct payload of accepted lifecycle observations
    (EvidenceStore.versions()), in any order.
    context: {"construction_id", "skeleton_fingerprint", "model_id", "model_sha256",
    "requirements": {ea_id: operational requirement}} from the DTO skeleton.

    Returns (executions, evidence assessment), executions sorted by EA id
    then execution id."""
    observations = list(observations)
    assessment = assess_evidence(observations, as_of)
    as_of_dt = parse_timestamp(as_of)
    disputed_ids = set(assessment.disputed_ids())

    groups, later = {}, {}
    for record in assessment.records:
        groups.setdefault(record.execution_id, []).append(record)
    for record in observations:
        if not is_known(record, as_of_dt):
            later.setdefault(record.execution_id, set()).add(record.id)

    executions = []
    for execution, payloads in groups.items():
        first = payloads[0]
        ea_ids = {p.ea_id for p in payloads}
        if len(ea_ids) != 1:   # cannot happen: one definition key resolves to one element
            raise ValueError(f"{execution} resolves to several EA elements {sorted(ea_ids)}")
        transitions = {a: _transition(a, payloads, disputed_ids) for a in TRANSITIONS}
        status, reason = _lifecycle(transitions)
        supporting = sorted({i for a in TRANSITIONS for i in transitions[a]["evidence_ids"]})
        evidence_ids = sorted({p.id for p in payloads})
        identity_conflicts = [
            {"evidence_id": i,
             "payload_fingerprints": assessment.identities[i].payload_fingerprints,
             "disputed_since": assessment.identities[i].disputed_since}
            for i in evidence_ids if i in disputed_ids]
        lifecycle_conflicts = [{"attribute": a, "asserted_values": transitions[a]["asserted_values"]}
                               for a in TRANSITIONS if transitions[a]["status"] == CONFLICTING]
        requirement = context["requirements"][first.ea_id]
        executions.append({
            "id": execution,
            "operational_type": OPERATIONAL_TYPE,
            "execution_key": {"source_id": first.source_id,
                              "process_definition_key": first.process_definition_key,
                              "process_execution_id": first.process_execution_id},
            "ea_reference": {"model_id": context["model_id"],
                             "model_sha256": context["model_sha256"],
                             "concept_id": first.ea_id},
            "ea_name": first.ea_name,
            "operational_requirement": {"type": requirement["type"],
                                        "applies_via": requirement.get("applies_via")},
            "construction": {"construction_id": context["construction_id"],
                             "skeleton_fingerprint": context["skeleton_fingerprint"]},
            "binding_id": first.binding_id,
            "identity_mapping_ids": sorted({m for p in payloads for m in p.mapping_ids}),
            "as_of": as_of,
            "evidence_ids": evidence_ids,
            "payload_fingerprints": sorted({payload_fingerprint(p) for p in payloads}),
            "evidence_known_after_as_of": sorted(later.get(execution, ())),
            "lifecycle_assessment": {
                "status": status,
                "reason": reason,
                "transitions": transitions,
                "evidence_identity_conflicts": identity_conflicts,
                "lifecycle_conflicts": lifecycle_conflicts,
                "disputed_evidence_excluded_from_support": [c["evidence_id"]
                                                            for c in identity_conflicts],
            },
            "observed_attributes": {
                "process_execution_id": {"value": first.process_execution_id,
                                         "evidence_ids": evidence_ids},
                STARTED_AT: {k: transitions[STARTED_AT][k]
                             for k in ("value", "status", "evidence_ids", "corroborated")},
                COMPLETED_AT: {k: transitions[COMPLETED_AT][k]
                               for k in ("value", "status", "evidence_ids", "corroborated")},
            },
            "derived_attributes": _derived(status, transitions, supporting),
            "limitations": list(LIMITATIONS),
        })
    # Executions that have only not-yet-known observations do not exist yet at as_of.
    executions.sort(key=lambda e: (e["ea_reference"]["concept_id"], e["id"]))
    return executions, assessment


def execution_fingerprint(execution):
    """Content fingerprint of an execution representation, for references."""
    return content_fingerprint(execution)
