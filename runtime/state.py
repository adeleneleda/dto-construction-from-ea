"""State assertions: what the DTO asserts about an operational subject, based
on evidence and the declared source semantics.

An EvidenceRecord says what a source reported; a StateAssertion says what
that report lets the DTO assert. Assertions are never overwritten: the
history keeps every one, with when it became effective (valid time) and when
the DTO learned of it (known time), so state can be reconstructed as it was
known at any moment, including late and out-of-order observations.
"""

from dataclasses import dataclass, field

from runtime.evidence import parse_timestamp

# Event contract -> basis of the assertions it supports. A status transition
# takes effect at its event time and holds until the next transition; other
# contracts (e.g. sampled observations) need their own interpretation.
BASES = {
    "status_transition": "source_reported_transition",
}

COVERED, BEFORE_FIRST_OBSERVATION, NOTHING_KNOWN = (
    "covered", "before_first_observation", "nothing_known")


class StateQueryError(ValueError):
    """A state query cannot be answered as asked."""


@dataclass
class StateAssertion:
    id: str
    subject_id: str
    attribute: str
    value: str
    basis: str
    effective_at: str
    known_since: str
    evidence_ids: list[str]


def create_state_assertion(evidence, event_contract="status_transition"):
    """The assertion a piece of evidence supports under its source's event contract."""
    if event_contract not in BASES:
        raise StateQueryError(f"No state assertion basis for event contract '{event_contract}'")
    return StateAssertion(
        id=f"state:{evidence.id}",
        subject_id=evidence.subject_id,
        attribute=evidence.attribute,
        value=evidence.value,
        basis=BASES[event_contract],
        effective_at=evidence.event_time,
        known_since=evidence.ingestion_time,
        evidence_ids=[evidence.id],
    )


@dataclass
class StateView:
    """The reconstructed state of one attribute at valid_at, as known at known_at.

    value is None when nothing was known. Freshness and coverage qualify the
    value: the last reported state is not proof of the actual condition.
    contradicted_by lists known assertions effective at the same time with a
    different value; value is then only the one learned last."""
    subject_id: str
    attribute: str
    valid_at: str
    known_at: str
    value: str | None
    coverage: str                        # COVERED, BEFORE_FIRST_OBSERVATION or NOTHING_KNOWN
    assertion_id: str | None = None
    basis: str | None = None
    effective_at: str | None = None
    evidence_ids: list[str] = field(default_factory=list)
    last_evidence_known_since: str | None = None
    seconds_since_last_evidence: float | None = None
    stale: bool | None = None            # None when no max_silence was given
    contradicted_by: list[str] = field(default_factory=list)


class StateHistory:
    """Append-only collection of state assertions with bitemporal queries."""

    def __init__(self, assertions=()):
        self._assertions = {}
        for assertion in assertions:
            self.add(assertion)

    def __len__(self):
        return len(self._assertions)

    def __iter__(self):
        return iter(self._assertions.values())

    def add(self, assertion):
        """Keep an assertion; return False if the same assertion is already kept.
        Raises if a different assertion reuses its ID."""
        existing = self._assertions.get(assertion.id)
        if existing is not None:
            if existing != assertion:
                raise StateQueryError(f"Assertion {assertion.id} already kept with other content")
            return False
        self._assertions[assertion.id] = assertion
        return True

    def history(self, subject_id, attribute=None):
        """The subject's assertions, ordered by effective time, then known time."""
        return sorted(
            (a for a in self if a.subject_id == subject_id
             and (attribute is None or a.attribute == attribute)),
            key=lambda a: (parse_timestamp(a.effective_at), parse_timestamp(a.known_since), a.id),
        )

    def get_state(self, service_id, valid_at, known_at, attribute=None, max_silence=None):
        """State of service_id at valid_at, using only assertions known by known_at.

        Under the status-transition contract the state at valid_at is the latest
        transition effective at or before it; ties go to the one learned last.
        attribute may be left out when the subject has only one. max_silence
        (seconds) marks the view stale when no evidence arrived for that long."""
        attribute = self._attribute(service_id, attribute)
        valid_dt, known_dt = parse_timestamp(valid_at), parse_timestamp(known_at)

        known = [a for a in self.history(service_id, attribute)
                 if parse_timestamp(a.known_since) <= known_dt]
        view = StateView(subject_id=service_id, attribute=attribute,
                         valid_at=valid_at, known_at=known_at,
                         value=None, coverage=NOTHING_KNOWN)
        if not known:
            return view

        last_known = max(known, key=lambda a: parse_timestamp(a.known_since))
        view.last_evidence_known_since = last_known.known_since
        view.seconds_since_last_evidence = (
            known_dt - parse_timestamp(last_known.known_since)).total_seconds()
        if max_silence is not None:
            view.stale = view.seconds_since_last_evidence > max_silence

        in_effect = [a for a in known if parse_timestamp(a.effective_at) <= valid_dt]
        if not in_effect:
            view.coverage = BEFORE_FIRST_OBSERVATION
            return view
        current = in_effect[-1]   # history() order: latest effective, then latest known
        view.value = current.value
        view.coverage = COVERED
        view.assertion_id = current.id
        view.basis = current.basis
        view.effective_at = current.effective_at
        view.evidence_ids = list(current.evidence_ids)
        effective_dt = parse_timestamp(current.effective_at)
        view.contradicted_by = [a.id for a in in_effect
                                if parse_timestamp(a.effective_at) == effective_dt
                                and a.value != current.value]
        return view

    def contradictions(self):
        """Assertions about the same subject and attribute, effective at the same
        time, with different values: a source reporting two states for one moment.
        Each is a dict with the shared key and the competing assertions."""
        groups = {}
        for a in self:
            key = (a.subject_id, a.attribute, parse_timestamp(a.effective_at))
            groups.setdefault(key, []).append(a)
        return [
            {
                "subject_id": subject_id,
                "attribute": attribute,
                "effective_at": group[0].effective_at,
                "assertions": [{"id": a.id, "value": a.value, "known_since": a.known_since}
                               for a in sorted(group, key=lambda a: (
                                   parse_timestamp(a.known_since), a.id))],
            }
            for (subject_id, attribute, _), group in sorted(groups.items())
            if len({a.value for a in group}) > 1
        ]

    def _attribute(self, subject_id, attribute):
        if attribute is not None:
            return attribute
        attributes = {a.attribute for a in self if a.subject_id == subject_id}
        if len(attributes) != 1:
            raise StateQueryError(
                f"{subject_id} has {len(attributes)} attribute(s) "
                f"{sorted(attributes)}; name one with attribute=")
        return attributes.pop()
