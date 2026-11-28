"""Service health interpreter: business processes potentially exposed to a
degraded application service.

A health_status assertion about a ServiceInstance is read against the EA
graph: when its value is one the DTO's behavior triggers on, every
BusinessProcess the referenced ApplicationService directly serves is a
'potentially_exposed' finding. Findings cite the state assertion, its
evidence and the EA relationship behind them. They never assert actual
disruption, and only direct serving relationships are followed.
"""

from dataclasses import dataclass, field

from archimate.model import ApplicationService, BusinessProcess
from runtime.evidence import parse_timestamp
from runtime.state import StateHistory

INTERPRETER = "service_health"
INTERPRETER_VERSION = "1.0"
ATTRIBUTE = "health_status"
RELATIONSHIP_TYPE = "ServingRelationship"

UNRESOLVED = "unresolved"
CURRENT, HISTORICAL = "current", "historical"


class InterpretationError(ValueError):
    """The interpreter cannot be applied to these inputs."""


@dataclass
class InterpretationRecord:
    id: str
    interpreter: str
    interpreter_version: str
    type: str                                  # the behavior's interpretation, or UNRESOLVED
    subject_id: str                            # the service instance
    subject_ea_id: str
    target_ea_id: str | None
    supporting_relationship_id: str | None
    supporting_state_assertion_id: str         # the assertion that was interpreted
    supporting_evidence_ids: list[str]
    actual_disruption: str                     # always 'unknown': exposure is not disruption
    effective_at: str
    known_since: str
    limitations: list[str] = field(default_factory=list)
    reason: str | None = None                  # why an UNRESOLVED record was not interpreted
    competing_assertion_ids: list[str] = field(default_factory=list)   # all in the contradiction
    # Set by interpret_history, and only meaningful at its as_of:
    as_of: str | None = None
    status: str | None = None                  # CURRENT or HISTORICAL at as_of
    superseded_by: str | None = None           # next assertion in effect, when unambiguous


def _contradiction_of(state_assertion, contradictions):
    """The unresolved contradiction the assertion is part of, or None."""
    for contradiction in contradictions:
        ids = [a["id"] for a in contradiction["assertions"]]
        if state_assertion.id in ids:
            return contradiction
    return None


def interpret(service_instance, state_assertion, ea_graph, behavior, state_contradictions=()):
    """The interpretation records one health_status assertion supports.

    behavior is the DTO skeleton's behavior section (interpreter, on_state,
    interpretation, limitations). Returns [] when the value does not trigger
    the behavior, one UNRESOLVED record when the assertion is contradicted,
    and otherwise one finding per directly served business process.

    An UNRESOLVED record cites only this assertion's evidence; interpret_history
    adds the evidence of the competing assertions."""
    if behavior.get("interpreter") != INTERPRETER:
        raise InterpretationError(
            f"Behavior names interpreter '{behavior.get('interpreter')}', not '{INTERPRETER}'")

    # 1. Resolve the architectural identity.
    ea_id = service_instance.ea_reference.concept_id
    try:
        ea_element = ea_graph.get_element(ea_id)
    except KeyError as e:
        raise InterpretationError(f"{service_instance.id}: {e.args[0]}") from None
    if not isinstance(ea_element, ApplicationService):
        raise InterpretationError(
            f"{service_instance.id} references {ea_id} ({type(ea_element).__name__}), "
            f"not an ApplicationService")

    # 2. Validate the state.
    if state_assertion.subject_id != service_instance.id:
        raise InterpretationError(
            f"Assertion {state_assertion.id} is about {state_assertion.subject_id}, "
            f"not {service_instance.id}")
    if state_assertion.attribute != ATTRIBUTE:
        raise InterpretationError(
            f"Assertion {state_assertion.id} is about '{state_assertion.attribute}', "
            f"not '{ATTRIBUTE}'")

    limitations = list(behavior.get("limitations") or ())

    # 3. A contradicted value is not authoritative either way.
    contradiction = _contradiction_of(state_assertion, state_contradictions)
    if contradiction is not None:
        return [InterpretationRecord(
            id=f"interpretation:{state_assertion.id}:{UNRESOLVED}",
            interpreter=INTERPRETER,
            interpreter_version=INTERPRETER_VERSION,
            type=UNRESOLVED,
            subject_id=service_instance.id,
            subject_ea_id=ea_id,
            target_ea_id=None,
            supporting_relationship_id=None,
            supporting_state_assertion_id=state_assertion.id,
            supporting_evidence_ids=list(state_assertion.evidence_ids),
            actual_disruption="unknown",
            effective_at=state_assertion.effective_at,
            # Known only once the last competing assertion arrived.
            known_since=max((a["known_since"] for a in contradiction["assertions"]),
                            key=parse_timestamp),
            limitations=limitations,
            reason="Contradictory service health",
            competing_assertion_ids=[a["id"] for a in contradiction["assertions"]],
        )]

    # 4. Only the configured values trigger the behavior.
    if state_assertion.value not in (behavior.get("on_state") or {}).get(ATTRIBUTE, ()):
        return []

    # 5. Directly served business processes, and 6. one finding for each.
    results = []
    for relationship in ea_graph.get_outgoing_relationships(ea_id, RELATIONSHIP_TYPE):
        target = ea_graph.get_element(relationship.target_id)
        if not isinstance(target, BusinessProcess):
            continue
        results.append(InterpretationRecord(
            id=f"interpretation:{state_assertion.id}:{target.id}",
            interpreter=INTERPRETER,
            interpreter_version=INTERPRETER_VERSION,
            type=behavior["interpretation"],
            subject_id=service_instance.id,
            subject_ea_id=ea_id,
            target_ea_id=target.id,
            supporting_relationship_id=relationship.id,
            supporting_state_assertion_id=state_assertion.id,
            supporting_evidence_ids=list(state_assertion.evidence_ids),
            actual_disruption="unknown",
            effective_at=state_assertion.effective_at,
            known_since=state_assertion.known_since,
            limitations=limitations,
        ))
    return results


def interpret_history(service_instance, history, ea_graph, behavior, as_of):
    """Interpret every health_status assertion known and in effect by as_of.

    Each record is CURRENT if its assertion is effective at the latest
    effective time at as_of, and HISTORICAL otherwise; past findings are kept
    after a recovery, not dropped. CURRENT says when the record applies, not
    that its value is authoritative: a contradiction at the latest time is
    CURRENT and UNRESOLVED. A contradiction yields one UNRESOLVED record,
    citing the evidence of all its assertions."""
    as_of_dt = parse_timestamp(as_of)
    eligible = [a for a in history.history(service_instance.id, ATTRIBUTE)
                if parse_timestamp(a.known_since) <= as_of_dt
                and parse_timestamp(a.effective_at) <= as_of_dt]
    if not eligible:
        return []
    by_id = {a.id: a for a in eligible}
    contradictions = StateHistory(eligible).contradictions()

    # Assertions by effective time, in order.
    by_time = {}
    for a in eligible:
        by_time.setdefault(parse_timestamp(a.effective_at), []).append(a)
    times = sorted(by_time)

    def successor(assertion):
        """The assertion at the next effective time, if it is the only one."""
        i = times.index(parse_timestamp(assertion.effective_at))
        following = by_time[times[i + 1]]
        return following[0].id if len(following) == 1 else None

    records, unresolved_seen = [], set()
    for assertion in eligible:
        for record in interpret(service_instance, assertion, ea_graph, behavior, contradictions):
            if record.type == UNRESOLVED:
                group = frozenset(record.competing_assertion_ids)
                if group in unresolved_seen:
                    continue
                unresolved_seen.add(group)
                record.supporting_evidence_ids = [
                    e for a in record.competing_assertion_ids for e in by_id[a].evidence_ids]
            record.as_of = as_of
            if parse_timestamp(assertion.effective_at) == times[-1]:
                record.status = CURRENT
            else:
                record.status = HISTORICAL
                record.superseded_by = successor(assertion)
            records.append(record)
    return records
