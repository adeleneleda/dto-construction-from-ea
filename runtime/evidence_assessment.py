"""Conflict-aware evidence assessment: which evidence identities are disputed at a given time.

An evidence identity is (source ID, source event ID), as in
runtime.evidence.EvidenceStore. The store keeps the first payload it
received for an identity and flags every different payload as a conflict.
For architectural feedback, the first payload must not be authoritative:
the source has given inconsistent accounts of the same event, and neither
account is preferred. This module therefore looks at every distinct payload
(EvidenceStore.versions()) and assesses each identity at a time `as_of`:

  undisputed  exactly one distinct payload is known at as_of
  disputed    two or more distinct payloads are known at as_of

Identical repeats are one payload, so they add no support. A payload is
known at as_of when the payload's own ingestion time and event time are not
later than as_of (the rule the interpreters already use). Payloads that
become known only after as_of are listed but do not count. A historical
assessment therefore does not see conflicts discovered later. A later
assessment (e.g. revalidating a proposal) does see them.

The result depends only on the set of payloads and as_of, never on the
order of arrival. Conflicts are not resolved here, and no payload is ever
dropped: disputed payloads and their fingerprints stay in the assessment
for provenance.

known_since and disputed_since use the same rule as counting (known_at: the
later of ingestion and event time), so they never precede the time from
which a payload counts.

Limitation: the store does not record its own arrival time, so "known at"
uses the times each payload reports. A source that misreports its ingestion
time can therefore move a conflict earlier or later in time.
"""

from dataclasses import asdict, dataclass, field

from fingerprint import content_fingerprint
from runtime.evidence import parse_timestamp

UNDISPUTED, DISPUTED = "undisputed", "disputed"


def payload_fingerprint(record):
    """Content fingerprint of the payload exactly as the source reported it."""
    return content_fingerprint(record.raw_event)


def known_at(record):
    """When a payload starts to count: its ingestion time, or its event time if
    that is later (an observation is never counted before the event it
    reports). Both times are as the source reported them."""
    return max(parse_timestamp(record.ingestion_time), parse_timestamp(record.event_time))


def known_at_text(record):
    """known_at() as the payload's own timestamp string."""
    ingestion, event = parse_timestamp(record.ingestion_time), parse_timestamp(record.event_time)
    return record.event_time if event > ingestion else record.ingestion_time


def is_known(record, as_of_dt):
    return known_at(record) <= as_of_dt


@dataclass
class EvidenceIdentity:
    evidence_id: str
    status: str                              # UNDISPUTED or DISPUTED
    payload_fingerprints: list[str]          # distinct payloads known at as_of, sorted
    known_since: str                         # earliest known_at() of those payloads
    disputed_since: str | None = None        # known_at() of the second distinct payload
    payloads_known_after_as_of: list[str] = field(default_factory=list)


@dataclass
class EvidenceAssessment:
    as_of: str
    identities: dict                         # evidence ID -> EvidenceIdentity
    records: list                            # every known payload, in canonical order

    def status(self, evidence_id):
        identity = self.identities.get(evidence_id)
        return identity.status if identity else None

    def disputed_ids(self):
        return sorted(i for i, e in self.identities.items() if e.status == DISPUTED)

    def undisputed_records(self):
        return [r for r in self.records if self.status(r.id) == UNDISPUTED]

    def records_for(self, evidence_id):
        return [r for r in self.records if r.id == evidence_id]

    def to_dict(self):
        return {
            "as_of": self.as_of,
            "policy": "An evidence identity with more than one distinct payload known at as_of "
                      "is disputed; no payload is preferred, and disputed evidence cannot "
                      "support corrective feedback. Identical repeats count once.",
            "undisputed_evidence_ids": sorted(i for i, e in self.identities.items()
                                              if e.status == UNDISPUTED),
            "disputed_evidence_ids": self.disputed_ids(),
            "identities": [asdict(self.identities[i]) for i in sorted(self.identities)],
            "payloads": [{"evidence_id": r.id, "payload_fingerprint": payload_fingerprint(r),
                          "status": self.status(r.id), "raw_event": r.raw_event}
                         for r in self.records],
        }


def assess_evidence(records, as_of):
    """Assess every evidence identity among records (any payload versions,
    duplicates allowed) as known at as_of."""
    as_of_dt = parse_timestamp(as_of)
    by_id = {}
    for record in records:
        by_id.setdefault(record.id, {}).setdefault(payload_fingerprint(record), record)

    identities, known_records = {}, []
    for evidence_id, payloads in by_id.items():
        known = {fp: r for fp, r in payloads.items() if is_known(r, as_of_dt)}
        later = sorted(fp for fp in payloads if fp not in known)
        if not known:
            continue
        by_time = sorted(known.values(), key=lambda r: (known_at(r), payload_fingerprint(r)))
        identities[evidence_id] = EvidenceIdentity(
            evidence_id=evidence_id,
            status=DISPUTED if len(known) > 1 else UNDISPUTED,
            payload_fingerprints=sorted(known),
            known_since=known_at_text(by_time[0]),
            disputed_since=known_at_text(by_time[1]) if len(known) > 1 else None,
            payloads_known_after_as_of=later,
        )
        known_records += known.values()

    known_records.sort(key=lambda r: (parse_timestamp(r.event_time), r.id, payload_fingerprint(r)))
    return EvidenceAssessment(as_of=as_of, identities=identities, records=known_records)
