"""Service invocation observations: validated evidence of an observed interaction.

A service invocation says that an execution of a business process was
observed invoking an operational service instance at a given time. It is
evidence, not state: unlike a health status it creates no state assertion
and no service instance, and it never declares an architectural
relationship. Operational identities are recorded as reported; they are
resolved to EA elements only at interpretation time
(interpreters.dependency_conformance), against the architectural resolution
context the feedback configuration declares.

Operational observation scope: an observation is accepted only when it
comes from the bound source, follows the binding's contract, has valid
timezone-aware times, and its relevance identity (the service) is mapped to
the DTO's anchor. Its process identity is not checked against the selected
scope: that is what corrective feedback needs to look beyond.
"""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from runtime.evidence import (
    EVIDENCE_KINDS,
    SYNTHETIC_STATUS,
    EventValidationError,
    parse_timestamp,
)
from runtime.identity import IdentityMapping
from runtime.validator import REVIEWED_STATUSES, BindingValidationError, check_same_model

BINDING_DIR = Path(__file__).resolve().parent.parent / "bindings"
DEFAULT_INVOCATION_BINDING = BINDING_DIR / "process-tracing.yml"

# Event contracts for observed interactions: fields required besides those
# the binding names (type, identity and temporal fields).
INVOCATION_CONTRACTS = {
    "interaction_observation": ("event_id", "source_id"),
}

ACCEPTED, REJECTED_INVALID, REJECTED_NOT_RELEVANT = "accepted", "invalid", "not_relevant"


class IrrelevantObservationError(EventValidationError):
    """A valid observation outside the DTO's operational observation scope."""


@dataclass(frozen=True)
class ObservationBinding:
    id: str
    source_id: str
    source_type: str
    observation_type: str
    event_contract: str
    type_field: str
    correlation_fields: tuple
    identity_fields: dict              # role -> event field
    identity_mappings: tuple           # IdentityMapping
    event_time_field: str
    ingestion_time_field: str


@dataclass
class InvocationRecord:
    id: str
    source_id: str
    source_event_id: str
    observation_type: str
    operational_identities: dict       # role -> operational identity, as reported
    correlation: dict                  # correlation field -> value, None when not reported
    event_time: str
    ingestion_time: str
    binding_id: str
    evidence_kind: str
    raw_event: dict = field(default_factory=dict)


def _require(mapping, key, where):
    if not isinstance(mapping, dict) or key not in mapping:
        raise ValueError(f"{where}: missing '{key}'")
    return mapping[key]


def load_observation_binding(path=DEFAULT_INVOCATION_BINDING):
    """Read and validate an observation binding YAML file."""
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    where = str(path)
    source = _require(raw, "source", where)
    observation = _require(raw, "observation", where)
    temporal = _require(raw, "temporal_binding", where)
    identities = _require(raw, "identities", where)

    mappings = tuple(
        IdentityMapping(
            id=_require(m, "id", f"{where}: identity_mappings"),
            role=_require(m, "role", f"{where}: identity_mappings"),
            source_value=str(_require(m, "source_value", f"{where}: identity_mappings")),
            target_ea_id=_require(m, "target_ea_id", f"{where}: identity_mappings"),
            verification_status=_require(m, "verification_status", f"{where}: identity_mappings"),
        )
        for m in raw.get("identity_mappings") or ())
    ids = [m.id for m in mappings]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{where}: duplicate identity mapping ids")
    unknown_roles = sorted({m.role for m in mappings} - set(identities))
    if unknown_roles:
        raise ValueError(f"{where}: identity mappings for undeclared roles {unknown_roles}")

    return ObservationBinding(
        id=_require(raw, "id", where),
        source_id=_require(source, "id", f"{where}: source"),
        source_type=_require(source, "type", f"{where}: source"),
        observation_type=_require(observation, "type", f"{where}: observation"),
        event_contract=_require(observation, "event_contract", f"{where}: observation"),
        type_field=_require(observation, "type_field", f"{where}: observation"),
        correlation_fields=tuple(observation.get("correlation_fields") or ()),
        identity_fields={role: _require(spec, "source_field", f"{where}: identities.{role}")
                         for role, spec in identities.items()},
        identity_mappings=mappings,
        event_time_field=_require(temporal, "event_time_field", f"{where}: temporal_binding"),
        ingestion_time_field=_require(temporal, "ingestion_time_field",
                                      f"{where}: temporal_binding"),
    )


class InvocationValidator:
    """Checks an observation binding against the feedback configuration,
    the selected scope and the DTO skeleton once; validate_event() then
    checks each incoming event and returns its evidence record."""

    def __init__(self, binding, feedback, scope_data, skeleton):
        self.binding = binding
        self.feedback = feedback
        self.scope_data = scope_data
        self.skeleton = skeleton
        self.anchor_id = self._validate_binding()
        self.evidence_kind = self._evidence_kind()

    def _validate_binding(self):
        binding, feedback, rule = self.binding, self.feedback, self.feedback.semantic_rule

        # 1. Every identity mapping has been reviewed.
        unreviewed = [m.id for m in binding.identity_mappings
                      if m.verification_status not in REVIEWED_STATUSES]
        if unreviewed:
            raise BindingValidationError(
                f"Binding {binding.id}: identity mappings {unreviewed} are not reviewed")

        # 2. The scope and skeleton describe the same model.
        check_same_model(self.scope_data, self.skeleton)

        # 3. The feedback configuration applies to the skeleton's purpose profile.
        profile = self.skeleton.get("purpose_profile", {})
        if (profile.get("id"), profile.get("version")) != (feedback.purpose_profile_id,
                                                           feedback.purpose_profile_version):
            raise BindingValidationError(
                f"Feedback configuration {feedback.id} applies to {feedback.purpose_profile_id} "
                f"v{feedback.purpose_profile_version}, but the DTO skeleton was built with "
                f"{profile.get('id')} v{profile.get('version')}")

        # 4. The binding supplies the observations the semantic rule reads.
        if binding.event_contract not in INVOCATION_CONTRACTS:
            raise BindingValidationError(
                f"Binding {binding.id}: unknown event contract '{binding.event_contract}'")
        if binding.observation_type != feedback.observation_type:
            raise BindingValidationError(
                f"Binding {binding.id} supplies '{binding.observation_type}' observations, "
                f"not '{feedback.observation_type}'")
        if set(binding.identity_fields) != set(rule.required_identities):
            raise BindingValidationError(
                f"Binding {binding.id} binds identity roles {sorted(binding.identity_fields)}, "
                f"but rule {rule.id} needs {sorted(rule.required_identities)}")
        missing = [f for f in rule.evidence_requirements.required_observation_fields
                   if f not in binding.correlation_fields]
        if missing:
            raise BindingValidationError(
                f"Rule {rule.id} requires {missing}, which binding {binding.id} does not record")

        # 5. Relevance: some mapping ties the relevance role to the DTO anchor,
        #    which is in the selected scope.
        anchor_id = self.skeleton.get("anchor", {}).get("ea_reference", {}).get("concept_id")
        if anchor_id not in {e["id"] for e in self.scope_data.get("elements", [])}:
            raise BindingValidationError(f"DTO anchor {anchor_id} is not in the selected scope")
        if not self._anchor_mappings(anchor_id):
            raise BindingValidationError(
                f"Binding {binding.id} maps no {feedback.relevance_role} identity to the DTO "
                f"anchor {anchor_id}")
        return anchor_id

    def _anchor_mappings(self, anchor_id, value=None):
        return [m for m in self.binding.identity_mappings
                if m.role == self.feedback.relevance_role and m.target_ea_id == anchor_id
                and (value is None or m.source_value == value)]

    def _evidence_kind(self):
        key = (self.binding.source_type, self.binding.event_contract)
        if key not in EVIDENCE_KINDS:
            raise BindingValidationError(f"Binding {self.binding.id}: no evidence kind for {key}")
        synthetic = any(m.verification_status == SYNTHETIC_STATUS
                        for m in self.binding.identity_mappings)
        return ("synthetic_" if synthetic else "") + EVIDENCE_KINDS[key]

    def validate_event(self, event):
        """Return the InvocationRecord, or raise EventValidationError
        (IrrelevantObservationError when valid but outside the observation scope)."""
        binding = self.binding

        # 1. Every field the contract and binding require is present.
        required = (*INVOCATION_CONTRACTS[binding.event_contract], binding.type_field,
                    *binding.identity_fields.values(), binding.event_time_field,
                    binding.ingestion_time_field)
        missing = [name for name in required if event.get(name) in (None, "")]
        if missing:
            raise EventValidationError(
                f"Event does not follow the {binding.event_contract} contract; missing {missing}")
        event_id = event["event_id"]

        # 2. It comes from the bound source, and is the bound observation type.
        if event["source_id"] != binding.source_id:
            raise EventValidationError(
                f"Unexpected evidence source '{event['source_id']}' in event {event_id} "
                f"(binding {binding.id} expects '{binding.source_id}')")
        if event[binding.type_field] != binding.observation_type:
            raise EventValidationError(
                f"Event {event_id} is a '{event[binding.type_field]}' observation, "
                f"not '{binding.observation_type}'")

        # 3. Both times are ISO 8601 with a timezone.
        parse_timestamp(event[binding.event_time_field])
        parse_timestamp(event[binding.ingestion_time_field])

        # 4. Relevance: the relevance identity is mapped to the DTO anchor.
        role = self.feedback.relevance_role
        value = str(event[binding.identity_fields[role]])
        if not self._anchor_mappings(self.anchor_id, value):
            raise IrrelevantObservationError(
                f"Event {event_id}: {role} identity '{value}' is not mapped to the DTO anchor "
                f"{self.anchor_id}; the observation is outside this DTO's observation scope")

        return InvocationRecord(
            id=f"{event['source_id']}:{event_id}",
            source_id=event["source_id"],
            source_event_id=event_id,
            observation_type=binding.observation_type,
            operational_identities={r: str(event[f]) for r, f in binding.identity_fields.items()},
            correlation={f: event.get(f) or None for f in binding.correlation_fields},
            event_time=event[binding.event_time_field],
            ingestion_time=event[binding.ingestion_time_field],
            binding_id=binding.id,
            evidence_kind=self.evidence_kind,
            raw_event=event.copy(),
        )


def register_invocation(event, validator, store):
    """Validate one event at the boundary, then register it in store (an
    runtime.evidence.EvidenceStore, which deduplicates by source and event
    ID). Returns (record, store outcome); raises before registering anything
    if the event is invalid or not relevant."""
    record = validator.validate_event(event)
    return record, store.add(record)


def register_all(events, validator, store):
    """Register every event; return the rejected ones as
    [{"event_id", "rejection", "error", "raw_event"}] and the outcomes of the
    accepted ones as [{"evidence_id", "outcome"}]."""
    rejected, outcomes = [], []
    for event in events:
        try:
            record, outcome = register_invocation(event, validator, store)
        except IrrelevantObservationError as e:
            rejected.append({"event_id": event.get("event_id"), "rejection": REJECTED_NOT_RELEVANT,
                             "error": str(e), "raw_event": event})
            continue
        except EventValidationError as e:
            rejected.append({"event_id": event.get("event_id"), "rejection": REJECTED_INVALID,
                             "error": str(e), "raw_event": event})
            continue
        outcomes.append({"evidence_id": record.id, "outcome": outcome})
    return rejected, outcomes
