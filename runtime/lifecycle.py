"""Process lifecycle observations: the contract, binding and boundary validation (Checkpoint 6B).

A lifecycle observation reports that one execution of an operational process
definition started or completed at a given time:

    {"event_id": "process-event-001", "event_type": "process_started",
     "source_id": "synthetic-process-monitor", "process_definition_key": "investigate",
     "process_execution_id": "execution-001",
     "event_time": "2026-10-30T09:00:00Z", "ingestion_time": "2026-10-30T09:00:05Z"}

Required (the process_lifecycle contract plus the fields the binding names):
  event_id                observation identity, unique per source
  event_type              process_started or process_completed
  source_id               operational source identity
  process_definition_key  operational process-definition identity
  process_execution_id    execution identity, local to source and definition
  event_time              effective time: when the lifecycle transition happened
  ingestion_time          knowledge time: when the observation became known, as
                          reported by the source
Both times are ISO 8601 with a timezone (runtime.evidence.parse_timestamp).
Durations are computed from event times only.

Three identities are kept apart:
  evidence identity     source_id:event_id (as runtime.evidence.EvidenceStore)
  execution identity    execution_id(source, definition key, execution id)
  architectural identity  the BusinessProcess the definition key resolves to

Rejections are distinguished:
  invalid              the event does not satisfy the contract or the binding
  unresolved_identity  the definition key has no mapping, maps outside the
                       selected scope, or is ambiguous; this does not mean the
                       observation is irrelevant, only that it cannot be
                       associated with an architectural process
  not_relevant         the key resolves to an element for which the skeleton
                       declares no ProcessExecution requirement (e.g. the
                       composite anchor)

Reused: timestamp parsing and EventValidationError (runtime.evidence), the
evidence store and its duplicate/conflict detection, identity mappings and
resolution (runtime.identity), the model check and reviewed statuses
(runtime.validator), and the not-relevant error (runtime.invocation). Only
the lifecycle contract and its binding are new.
"""

from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import quote

import yaml

from fingerprint import content_fingerprint, sha256_of
from runtime.evidence import EVIDENCE_KINDS, SYNTHETIC_STATUS, EventValidationError, parse_timestamp
from runtime.identity import RESOLVED, IdentityMapping, resolve_identity
from runtime.invocation import REJECTED_INVALID, REJECTED_NOT_RELEVANT, IrrelevantObservationError
from runtime.validator import REVIEWED_STATUSES, BindingValidationError, check_same_model

BINDING_DIR = Path(__file__).resolve().parent.parent / "bindings"
DEFAULT_LIFECYCLE_BINDING = BINDING_DIR / "process-lifecycle.yml"

PROCESS_STARTED, PROCESS_COMPLETED = "process_started", "process_completed"
# Event contracts: fields required besides those the binding names.
LIFECYCLE_CONTRACTS = {
    "process_lifecycle": ("event_id", "source_id"),
}
# The lifecycle event types the runtime can correlate, and the observed
# attribute each must supply. A binding may not declare others.
SUPPORTED_EVENT_TYPES = {PROCESS_STARTED: "started_at", PROCESS_COMPLETED: "completed_at"}
CROSS_SOURCE_UNSUPPORTED = "unsupported"

REJECTED_UNRESOLVED_IDENTITY = "unresolved_identity"
RESOLUTION_CONTEXT = "selected scope"
EXECUTION_PREFIX = "process-execution"


class UnresolvedIdentityObservationError(EventValidationError):
    """A valid observation whose process-definition identity cannot be resolved."""

    def __init__(self, message, resolution):
        super().__init__(message)
        self.resolution = resolution


def execution_id(source_id, definition_key, process_execution_id):
    """The execution identity: each part percent-encoded, so the composite is
    unambiguous whatever characters the parts contain. The same execution id
    under another definition key or source is a different execution."""
    parts = (source_id, definition_key, process_execution_id)
    return "/".join([EXECUTION_PREFIX, *(quote(str(p), safe="") for p in parts)])


@dataclass(frozen=True)
class LifecycleEventType:
    name: str
    target_attribute: str
    semantics: str


@dataclass(frozen=True)
class LifecycleBinding:
    id: str
    purpose_profile_id: str
    purpose_profile_version: str
    operational_type: str
    source_id: str
    source_type: str
    event_contract: str
    type_field: str
    event_types: dict                  # name -> LifecycleEventType
    semantics_verification_status: str
    identity_role: str
    identity_field: str
    execution_id_field: str
    execution_target_attribute: str
    correlation_key: tuple
    cross_source_correlation: str
    identity_mappings: tuple           # IdentityMapping
    event_time_field: str
    ingestion_time_field: str
    file: str | None = None
    file_sha256: str | None = None
    fingerprint: str | None = None     # content fingerprint of the parsed YAML


def _require(mapping, key, where):
    if not isinstance(mapping, dict) or key not in mapping:
        raise ValueError(f"{where}: missing '{key}'")
    return mapping[key]


def load_lifecycle_binding(path=DEFAULT_LIFECYCLE_BINDING):
    """Read and check a lifecycle binding YAML file (structure only; its fit
    with a construction is checked by LifecycleValidator)."""
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    where = str(path)
    profile = _require(raw, "purpose_profile", where)
    source = _require(raw, "source", where)
    observation = _require(raw, "observation", where)
    identities = _require(raw, "identities", where)
    correlation = _require(raw, "execution_correlation", where)
    temporal = _require(raw, "temporal_binding", where)

    if not isinstance(identities, dict) or len(identities) != 1:
        raise ValueError(f"{where}: identities must declare exactly one role "
                         "(the process-definition identity)")
    ((role, spec),) = identities.items()
    event_types = {
        name: LifecycleEventType(
            name=name,
            target_attribute=_require(spec, "target_attribute", f"{where}: event_types.{name}"),
            semantics=str(_require(spec, "semantics", f"{where}: event_types.{name}")).strip())
        for name, spec in (_require(observation, "event_types", f"{where}: observation")
                           or {}).items()}
    if not event_types:
        raise ValueError(f"{where}: observation.event_types is empty")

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
    if any(m.role != role for m in mappings):
        raise ValueError(f"{where}: identity mappings for undeclared roles "
                         f"{sorted({m.role for m in mappings} - {role})}")

    return LifecycleBinding(
        id=_require(raw, "id", where),
        purpose_profile_id=_require(profile, "id", f"{where}: purpose_profile"),
        purpose_profile_version=str(_require(profile, "version", f"{where}: purpose_profile")),
        operational_type=_require(raw, "operational_type", where),
        source_id=_require(source, "id", f"{where}: source"),
        source_type=_require(source, "type", f"{where}: source"),
        event_contract=_require(observation, "event_contract", f"{where}: observation"),
        type_field=_require(observation, "type_field", f"{where}: observation"),
        event_types=event_types,
        semantics_verification_status=_require(observation, "semantics_verification_status",
                                               f"{where}: observation"),
        identity_role=role,
        identity_field=_require(spec, "source_field", f"{where}: identities.{role}"),
        execution_id_field=_require(correlation, "execution_id_field",
                                    f"{where}: execution_correlation"),
        execution_target_attribute=_require(correlation, "target_attribute",
                                            f"{where}: execution_correlation"),
        correlation_key=tuple(_require(correlation, "key", f"{where}: execution_correlation")),
        cross_source_correlation=_require(correlation, "cross_source_correlation",
                                          f"{where}: execution_correlation"),
        identity_mappings=mappings,
        event_time_field=_require(temporal, "event_time_field", f"{where}: temporal_binding"),
        ingestion_time_field=_require(temporal, "ingestion_time_field",
                                      f"{where}: temporal_binding"),
        file=Path(path).name,
        file_sha256=sha256_of(path),
        fingerprint=content_fingerprint(raw),
    )


@dataclass
class LifecycleObservation:
    """An accepted lifecycle observation, as stored in the evidence store."""
    id: str                            # evidence identity: source_id:event_id
    source_id: str
    source_event_id: str
    event_type: str
    target_attribute: str              # the observed attribute it supplies
    process_definition_key: str
    process_execution_id: str
    execution_id: str
    ea_id: str                         # resolved BusinessProcess
    ea_name: str
    mapping_ids: list[str]
    event_time: str
    ingestion_time: str
    binding_id: str
    evidence_kind: str
    raw_event: dict = field(default_factory=dict)


class LifecycleValidator:
    """Checks a lifecycle binding against the selected scope and the DTO
    skeleton once (raising BindingValidationError); validate_event() then
    checks each incoming observation. report() records what was checked."""

    def __init__(self, binding, scope_data, skeleton):
        self.binding = binding
        self.scope_data = scope_data
        self.skeleton = skeleton
        self.elements = {e["id"]: {"type": e["type"], "name": e["name"]}
                         for e in scope_data.get("elements", [])}
        self.checks = []
        self.applicable = self._validate_binding()      # ea_id -> operational requirement
        self.evidence_kind = self._evidence_kind()

    def _check(self, name, passed, detail):
        self.checks.append({"check": name, "passed": passed, "detail": detail})
        if not passed:
            raise BindingValidationError(f"Binding {self.binding.id}: {detail}")

    def _attribute(self, name):
        return next((a for s in self.skeleton.get("attribute_schemas", [])
                     if s["target_type"] == self.binding.operational_type
                     for a in s["attributes"] if a["name"] == name), None)

    def _validate_binding(self):
        b, skeleton = self.binding, self.skeleton
        profile = skeleton.get("purpose_profile", {})
        self._check("purpose profile",
                    (profile.get("id"), profile.get("version")) ==
                    (b.purpose_profile_id, b.purpose_profile_version),
                    f"written for {b.purpose_profile_id} v{b.purpose_profile_version}; the "
                    f"skeleton was built with {profile.get('id')} v{profile.get('version')}")
        try:
            model_id, _ = check_same_model(self.scope_data, skeleton)
        except BindingValidationError as e:
            self._check("same model", False, str(e))
        self._check("same model", True, f"scope and skeleton describe model {model_id}")

        requirements = {r["ea_reference"]["concept_id"]: r
                        for r in skeleton.get("operational_requirements", [])
                        if r["type"] == b.operational_type}
        self._check("operational type", bool(requirements),
                    f"the skeleton declares {len(requirements)} {b.operational_type} "
                    "requirement(s)")
        self._check("event contract", b.event_contract in LIFECYCLE_CONTRACTS,
                    f"event contract '{b.event_contract}'"
                    + ("" if b.event_contract in LIFECYCLE_CONTRACTS else " is unknown"))

        unsupported = sorted(set(b.event_types) - set(SUPPORTED_EVENT_TYPES))
        self._check("event types", not unsupported,
                    f"event types {sorted(b.event_types)}"
                    + (f"; unsupported: {unsupported}" if unsupported else ""))
        for name, event_type in sorted(b.event_types.items()):
            attribute = self._attribute(event_type.target_attribute)
            self._check(f"{name} semantics",
                        event_type.target_attribute == SUPPORTED_EVENT_TYPES[name]
                        and attribute is not None and attribute.get("kind") == "observed"
                        and attribute.get("datatype") == "timestamp",
                        f"{name} supplies {b.operational_type}.{event_type.target_attribute}, "
                        "which must be the skeleton's observed timestamp "
                        f"{SUPPORTED_EVENT_TYPES[name]}")
        identity_attribute = self._attribute(b.execution_target_attribute)
        self._check("execution identity",
                    identity_attribute is not None and identity_attribute.get("kind") == "identity",
                    f"{b.execution_id_field} supplies {b.operational_type}."
                    f"{b.execution_target_attribute} (identity attribute)")
        self._check("correlation key",
                    list(b.correlation_key) == ["source_id", b.identity_field, b.execution_id_field]
                    and b.cross_source_correlation == CROSS_SOURCE_UNSUPPORTED,
                    f"executions are keyed by {list(b.correlation_key)}; cross-source "
                    f"correlation: {b.cross_source_correlation}")
        unreviewed = [m.id for m in b.identity_mappings
                      if m.verification_status not in REVIEWED_STATUSES]
        self._check("identity mappings reviewed", not unreviewed,
                    f"{len(b.identity_mappings)} mapping(s)"
                    + (f"; not reviewed: {unreviewed}" if unreviewed else ", all reviewed"))
        self._check("event semantics reviewed",
                    b.semantics_verification_status in REVIEWED_STATUSES,
                    f"semantics status '{b.semantics_verification_status}'")
        return requirements

    def _evidence_kind(self):
        key = (self.binding.source_type, self.binding.event_contract)
        if key not in EVIDENCE_KINDS:
            raise BindingValidationError(f"Binding {self.binding.id}: no evidence kind for {key}")
        synthetic = SYNTHETIC_STATUS in {m.verification_status for m in
                                         self.binding.identity_mappings} | {
            self.binding.semantics_verification_status}
        return ("synthetic_" if synthetic else "") + EVIDENCE_KINDS[key]

    def mapping_applicability(self):
        """Each mapping, how its key resolves and whether its element is applicable."""
        b, result = self.binding, []
        for m in sorted(b.identity_mappings, key=lambda m: (m.source_value, m.id)):
            r = resolve_identity(b.identity_role, m.source_value, b.identity_mappings,
                                 self.elements, RESOLUTION_CONTEXT)
            result.append({
                "mapping_id": m.id, "source_value": m.source_value, "target_ea_id": m.target_ea_id,
                "target_ea_name": (self.elements.get(m.target_ea_id) or {}).get("name"),
                "in_selected_scope": m.target_ea_id in self.elements,
                "key_resolution": r.status,
                "applicable": r.status == RESOLVED and m.target_ea_id in self.applicable,
                "operational_requirement": (
                    {"type": b.operational_type,
                     "applies_via": self.applicable[m.target_ea_id].get("applies_via")}
                    if m.target_ea_id in self.applicable else None),
            })
        return result

    def report(self):
        b = self.binding
        return {
            "binding_id": b.id,
            "binding_file": b.file,
            "binding_sha256": b.file_sha256,
            "binding_fingerprint": b.fingerprint,
            "status": "valid",
            "construction_id": self.skeleton.get("construction_id"),
            "skeleton_fingerprint": content_fingerprint(self.skeleton),
            "checks": self.checks,
            "source": {"id": b.source_id, "type": b.source_type},
            "event_types": {n: asdict(t) for n, t in sorted(b.event_types.items())},
            "execution_correlation": {"key": list(b.correlation_key),
                                      "cross_source_correlation": b.cross_source_correlation},
            "evidence_kind": self.evidence_kind,
            "identity_mappings": self.mapping_applicability(),
            "applicable_processes": sorted(self.applicable),
        }

    def validate_event(self, event):
        """Return the LifecycleObservation, or raise EventValidationError
        (UnresolvedIdentityObservationError or IrrelevantObservationError when
        the event is valid but cannot be associated with an applicable process)."""
        b = self.binding
        # 1. Every field the contract and binding require is present.
        required = (*LIFECYCLE_CONTRACTS[b.event_contract], b.type_field, b.identity_field,
                    b.execution_id_field, b.event_time_field, b.ingestion_time_field)
        missing = [name for name in required if event.get(name) in (None, "")]
        if missing:
            raise EventValidationError(
                f"Event does not follow the {b.event_contract} contract; missing {missing}")
        event_id = event["event_id"]

        # 2. The bound source; other sources are not correlated with it.
        if event["source_id"] != b.source_id:
            raise EventValidationError(
                f"Unsupported source '{event['source_id']}' in event {event_id} (binding {b.id} "
                f"supports '{b.source_id}'; cross-source correlation is not supported)")

        # 3. A supported lifecycle event type.
        event_type = event[b.type_field]
        if event_type not in b.event_types:
            raise EventValidationError(
                f"Event {event_id} is a '{event_type}' observation; binding {b.id} supports "
                f"{sorted(b.event_types)}")

        # 4. Both times are ISO 8601 with a timezone.
        parse_timestamp(event[b.event_time_field])
        parse_timestamp(event[b.ingestion_time_field])

        # 5. The process-definition identity resolves to exactly one element of the scope ...
        key = str(event[b.identity_field])
        resolution = resolve_identity(b.identity_role, key, b.identity_mappings, self.elements,
                                      RESOLUTION_CONTEXT)
        if resolution.status != RESOLVED:
            raise UnresolvedIdentityObservationError(
                f"Event {event_id}: {resolution.status} process definition: {resolution.reason}",
                resolution)
        # 6. ... for which the skeleton declares a ProcessExecution requirement.
        if resolution.ea_id not in self.applicable:
            raise IrrelevantObservationError(
                f"Event {event_id}: process definition '{key}' resolves to {resolution.ea_id} "
                f"({resolution.ea_name}), for which the DTO skeleton declares no "
                f"{b.operational_type} requirement")

        source_id, execution = event["source_id"], str(event[b.execution_id_field])
        return LifecycleObservation(
            id=f"{source_id}:{event_id}",
            source_id=source_id,
            source_event_id=event_id,
            event_type=event_type,
            target_attribute=b.event_types[event_type].target_attribute,
            process_definition_key=key,
            process_execution_id=execution,
            execution_id=execution_id(source_id, key, execution),
            ea_id=resolution.ea_id,
            ea_name=resolution.ea_name,
            mapping_ids=list(resolution.mapping_ids),
            event_time=event[b.event_time_field],
            ingestion_time=event[b.ingestion_time_field],
            binding_id=b.id,
            evidence_kind=self.evidence_kind,
            raw_event=dict(event),
        )


# Finer classification of identity-related rejections (Checkpoint 6C). The
# rejection categories above are unchanged; this refines them from the
# recorded identity resolution without re-resolving anything. "Outside the
# selected scope" says only that the mapped target is not among the selected
# elements: whether it exists in the complete EA model is not verified here.
IDENTITY_NO_MAPPING = "unresolved_identity_no_mapping"
IDENTITY_AMBIGUOUS = "ambiguous_identity"
IDENTITY_OUTSIDE_SCOPE = "mapped_target_outside_selected_scope"
IDENTITY_NO_REQUIREMENT = "in_scope_target_without_operational_requirement"


def classify_identity_rejection(rejection):
    """The identity classification of a rejection record from
    register_lifecycle_events, or None when the rejection is not about identity
    (invalid observations)."""
    if rejection["rejection"] == REJECTED_NOT_RELEVANT:
        return IDENTITY_NO_REQUIREMENT
    if rejection["rejection"] != REJECTED_UNRESOLVED_IDENTITY:
        return None
    resolution = rejection["identity_resolution"]
    if resolution["status"] == "ambiguous":
        return IDENTITY_AMBIGUOUS
    if not resolution["mapping_ids"]:
        return IDENTITY_NO_MAPPING
    if resolution["candidates"] and not any(c["in_resolution_context"]
                                            for c in resolution["candidates"]):
        return IDENTITY_OUTSIDE_SCOPE
    raise ValueError(f"Unclassifiable identity rejection: {resolution}")


def register_lifecycle_events(events, validator, store):
    """Validate each event at the boundary and register the accepted ones in
    store (runtime.evidence.EvidenceStore: identical repeats are duplicates,
    a different payload under the same evidence identity is a conflict, and
    every distinct payload is kept). Returns (rejected, outcomes)."""
    rejected, outcomes = [], []
    for event in events:
        try:
            record = validator.validate_event(event)
        except EventValidationError as e:
            rejection = (REJECTED_UNRESOLVED_IDENTITY
                         if isinstance(e, UnresolvedIdentityObservationError)
                         else REJECTED_NOT_RELEVANT if isinstance(e, IrrelevantObservationError)
                         else REJECTED_INVALID)
            resolution = getattr(e, "resolution", None)
            rejected.append({"event_id": event.get("event_id"), "source_id": event.get("source_id"),
                             "rejection": rejection, "error": str(e),
                             **({"identity_resolution": asdict(resolution)} if resolution else {}),
                             "raw_event": event})
            continue
        outcomes.append({"evidence_id": record.id, "execution_id": record.execution_id,
                         "outcome": store.add(record)})
    return rejected, outcomes
