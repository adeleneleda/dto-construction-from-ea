"""Tests for service instances and evidence, using bindings/service-monitor.yml
against the committed selected scope and DTO skeleton."""

import json
from pathlib import Path

import pytest

from ingest_events import ingest
from runtime.binding import DEFAULT_BINDING, load_binding
from runtime.evidence import (
    CONFLICT,
    CREATED,
    DUPLICATE,
    EventValidationError,
    EvidenceStore,
    create_evidence,
)
from runtime.service_instance import (
    EAReference,
    ServiceInstance,
    ServiceInstanceRegistry,
    UnverifiedIdentityError,
)
from runtime.validator import BindingValidator

ROOT = Path(__file__).resolve().parent.parent
SCOPE = json.loads((ROOT / "output/selected-scope.json").read_text(encoding="utf-8"))
SKELETON = json.loads((ROOT / "output/dto-skeleton.json").read_text(encoding="utf-8"))
EVENT = json.loads((ROOT / "synthetic-logs/service-health.jsonl").read_text().splitlines()[0])


@pytest.fixture
def binding():
    return load_binding(DEFAULT_BINDING)


@pytest.fixture
def validator(binding):
    return BindingValidator(binding, SCOPE, SKELETON)


@pytest.fixture
def ea_reference(validator):
    return validator.ea_reference


def run(events, binding, ea_reference):
    validator = BindingValidator(binding, SCOPE, SKELETON)
    registry, store = ServiceInstanceRegistry(), EvidenceStore()
    outcomes = [ingest(e, validator, registry, store)[2] for e in events]
    return registry, store, outcomes


def test_service_instance_resolved_from_inputs(binding, ea_reference):
    registry, _, _ = run([EVENT], binding, ea_reference)
    assert list(registry) == [ServiceInstance(
        id="service-monitor:claims-admin-prod",
        source_id="service-monitor",
        source_identity="claims-admin-prod",
        ea_reference=EAReference(
            model_id="id-1af2944d-77b2-4f6a-b0ec-06cf89d9043e",
            model_sha256="91b8ee8191805c986cd469fa719cfd1e16a940aff4ebab4b51f9213cc103fa5c",
            concept_id="id-46909",
        ),
        identity_binding_id="service-monitor-v1",
    )]


def test_evidence_record(binding, ea_reference):
    _, store, outcomes = run([EVENT], binding, ea_reference)
    assert outcomes == [CREATED]
    record = store.get("service-monitor", "evt-001")
    assert record.id == "service-monitor:evt-001"
    assert record.subject_id == "service-monitor:claims-admin-prod"
    assert (record.attribute, record.value) == ("health_status", "degraded")
    assert (record.event_time, record.ingestion_time) == ("2026-10-30T11:00:00Z",
                                                          "2026-10-30T11:01:00Z")
    assert record.binding_id == "service-monitor-v1"
    assert record.evidence_kind == "synthetic_telemetry_transition"
    assert record.raw_event == EVENT


def test_repeated_identity_shares_one_instance(binding, ea_reference):
    second = {**EVENT, "event_id": "evt-002", "status": "healthy"}
    registry, store, outcomes = run([EVENT, second], binding, ea_reference)
    assert outcomes == [CREATED, CREATED]
    assert len(registry) == 1
    assert {r.subject_id for r in store} == {"service-monitor:claims-admin-prod"}


def test_repeated_event_is_not_duplicated(binding, ea_reference):
    _, store, outcomes = run([EVENT, dict(EVENT)], binding, ea_reference)
    assert outcomes == [CREATED, DUPLICATE]
    assert len(store) == 1
    assert store.conflicts == []


def test_conflicting_payload_is_flagged(binding, ea_reference):
    conflicting = {**EVENT, "status": "unavailable"}
    _, store, outcomes = run([EVENT, conflicting], binding, ea_reference)
    assert outcomes == [CREATED, CONFLICT]
    assert store.get("service-monitor", "evt-001").value == "degraded"   # not replaced
    assert [c["incoming"].value for c in store.conflicts] == ["unavailable"]


@pytest.mark.parametrize("change, message", [
    ({"source_id": "other-monitor"}, "Unexpected evidence source"),
    ({"status": "on_fire"}, "Invalid health_status"),
    ({"status": None}, "missing \\['status'\\]"),
    ({"event_time": "yesterday"}, "Not an ISO 8601"),
    ({"event_time": "2026-10-30T11:00:00"}, "Timezone is required"),
    ({"service_id": "claims-admin-test"}, "Unresolved service identity"),
    ({"event_id": None}, "missing \\['event_id'\\]"),
    ({"ingestion_time": "2026-10-30T11:01:00+02:00"}, None),   # any timezone is fine
])
def test_invalid_events_are_rejected(binding, ea_reference, change, message):
    if message is None:
        run([{**EVENT, **change}], binding, ea_reference)
        return
    with pytest.raises(EventValidationError, match=message):
        run([{**EVENT, **change}], binding, ea_reference)


def test_evidence_needs_the_bound_identity(binding, ea_reference):
    registry = ServiceInstanceRegistry()
    service, _ = registry.get_or_create(binding, "claims-admin-prod", ea_reference)
    with pytest.raises(EventValidationError, match="Unresolved service identity"):
        create_evidence({**EVENT, "service_id": "claims-admin-test"}, service, binding)


def test_unbound_identity_is_rejected_by_registry(binding, ea_reference):
    with pytest.raises(UnverifiedIdentityError, match="claims-admin-test"):
        ServiceInstanceRegistry().get_or_create(binding, "claims-admin-test", ea_reference)


def test_invalid_event_creates_no_state(binding, ea_reference):
    registry, store = ServiceInstanceRegistry(), EvidenceStore()
    validator = BindingValidator(binding, SCOPE, SKELETON)
    with pytest.raises(EventValidationError, match="Unresolved service identity"):
        ingest({**EVENT, "service_id": "claims-admin-test"}, validator, registry, store)
    assert (len(registry), len(store)) == (0, 0)
