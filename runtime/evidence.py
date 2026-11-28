"""Evidence records: validated observations from a bound runtime source.

Each record states one attribute value for one service instance, with the
event it came from, so later interpretation can be traced back to the source.
"""

import json
from dataclasses import dataclass
from datetime import datetime

# (source type, event contract) -> evidence kind; identities only reviewed for
# synthetic tests yield 'synthetic_' evidence.
EVIDENCE_KINDS = {
    ("telemetry", "status_transition"): "telemetry_transition",
    ("process_tracing", "interaction_observation"): "process_trace_interaction",
    ("process_monitoring", "process_lifecycle"): "process_lifecycle_observation",
}
SYNTHETIC_STATUS = "reviewed_for_synthetic_test"

CREATED, DUPLICATE, CONFLICT = "created", "duplicate", "conflict"


class EventValidationError(ValueError):
    """An incoming event does not satisfy its binding or the DTO skeleton."""


@dataclass
class EvidenceRecord:
    id: str
    source_id: str
    source_event_id: str
    subject_id: str
    attribute: str
    value: str
    event_time: str
    ingestion_time: str
    binding_id: str
    evidence_kind: str
    raw_event: dict


def _field(event, name):
    value = event.get(name)
    if value in (None, ""):
        raise EventValidationError(f"Event is missing '{name}'")
    return value


def parse_timestamp(value):
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        raise EventValidationError(f"Not an ISO 8601 time: {value!r}")
    if timestamp.tzinfo is None:
        raise EventValidationError(f"Timezone is required: {value!r}")
    return timestamp


def evidence_kind(binding):
    key = (binding.source.type, binding.semantic.event_contract)
    if key not in EVIDENCE_KINDS:
        raise EventValidationError(f"Binding {binding.id}: no evidence kind for {key}")
    prefix = "synthetic_" if binding.identity.verification_status == SYNTHETIC_STATUS else ""
    return prefix + EVIDENCE_KINDS[key]


def create_evidence(event, service, binding):
    """Validate an event against its binding and return the evidence record
    it supports for the given service instance."""
    identity = binding.identity
    semantics = binding.semantic
    temporal = binding.temporal

    # 1. The event comes from the bound source.
    source_id = _field(event, "source_id")
    if source_id != binding.source.id:
        raise EventValidationError(
            f"Unexpected evidence source '{source_id}' (binding {binding.id} "
            f"expects '{binding.source.id}')")
    event_id = _field(event, "event_id")

    # 2. It is about the identity the binding verifies.
    source_identity = _field(event, identity.source_field)
    if source_identity != identity.source_value:
        raise EventValidationError(
            f"Unresolved service identity '{source_identity}' in event {event_id}")

    # 3. The value is one the binding allows.
    attribute = semantics.target_attribute
    value = _field(event, semantics.source_field)
    if value not in semantics.allowed_values:
        raise EventValidationError(
            f"Invalid {attribute} '{value}' in event {event_id}; "
            f"expected one of {semantics.allowed_values}")

    # 4. Both times are ISO 8601 with a timezone.
    event_time = _field(event, temporal.event_time_field)
    ingestion_time = _field(event, temporal.ingestion_time_field)
    parse_timestamp(event_time)
    parse_timestamp(ingestion_time)

    return EvidenceRecord(
        id=f"{source_id}:{event_id}",
        source_id=source_id,
        source_event_id=event_id,
        subject_id=service.id,
        attribute=attribute,
        value=value,
        event_time=event_time,
        ingestion_time=ingestion_time,
        binding_id=binding.id,
        evidence_kind=evidence_kind(binding),
        raw_event=event.copy(),
    )


class EvidenceStore:
    """Evidence records deduplicated by (source ID, source event ID).

    A repeated event is ignored; an event reusing a key with a different
    payload is flagged in `conflicts` and does not replace the stored record."""

    def __init__(self):
        self._records = {}
        self.conflicts = []

    def __len__(self):
        return len(self._records)

    def __iter__(self):
        return iter(self._records.values())

    def get(self, source_id, source_event_id):
        return self._records.get((source_id, source_event_id))

    def add(self, record):
        """Store a record; return CREATED, DUPLICATE, or CONFLICT."""
        key = (record.source_id, record.source_event_id)
        existing = self._records.get(key)
        if existing is None:
            self._records[key] = record
            return CREATED
        if existing.raw_event == record.raw_event:
            return DUPLICATE
        self.conflicts.append({"key": key, "stored": existing, "incoming": record})
        return CONFLICT

    def versions(self):
        """Every distinct payload received, as records: the stored one for each
        key and each conflicting one, identical repeats once. Which payload
        arrived first carries no weight here; see runtime.evidence_assessment."""
        seen, result = set(), []
        for record in [*self._records.values(), *(c["incoming"] for c in self.conflicts)]:
            marker = (record.source_id, record.source_event_id,
                      json.dumps(record.raw_event, sort_keys=True))
            if marker not in seen:
                seen.add(marker)
                result.append(record)
        return result
