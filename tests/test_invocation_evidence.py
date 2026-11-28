"""Tests for service invocation evidence: binding checks, event validation,
relevance, registration, duplicates and provenance (runtime.invocation).

Uses bindings/process-tracing.yml against the reference DTO (ArchiSurance,
standard traversal rules, service_exposure v1.1) and the exp-01 experimental
DTO, in which Investigate (id-46627) is not in the selected scope.
"""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from feedback.config import load_feedback_config
from ingest_events import ingest
from runtime.binding import DEFAULT_BINDING, load_binding
from runtime.evidence import CONFLICT, CREATED, DUPLICATE, EventValidationError, EvidenceStore
from runtime.invocation import (
    REJECTED_INVALID,
    REJECTED_NOT_RELEVANT,
    InvocationValidator,
    IrrelevantObservationError,
    load_observation_binding,
    register_all,
    register_invocation,
)
from runtime.service_instance import ServiceInstanceRegistry
from runtime.state import StateHistory
from runtime.validator import BindingValidationError, BindingValidator

ROOT = Path(__file__).resolve().parent.parent
EXP01 = ROOT / "output/experiments/exp-01-removed-serving-relationship"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


REFERENCE_SCOPE = load(ROOT / "output/selected-scope.json")
REFERENCE_SKELETON = load(ROOT / "output/dto-skeleton-v1.1.json")
EXPERIMENTAL_SCOPE = load(EXP01 / "experimental-selected-scope.json")
EXPERIMENTAL_SKELETON = load(EXP01 / "experimental-dto-skeleton.json")
NEGATIVE_BINDING = ROOT / "bindings/process-tracing-negative-controls.yml"

EVENT = {
    "event_id": "invocation-001",
    "event_type": "service_invocation",
    "source_id": "synthetic-process-tracing",
    "process_execution_id": "investigate-execution-001",
    "process_definition_key": "investigate",
    "service_instance_id": "claims-admin-prod",
    "event_time": "2026-10-30T10:00:00Z",
    "ingestion_time": "2026-10-30T10:00:05Z",
}


@pytest.fixture
def feedback():
    return load_feedback_config()


@pytest.fixture
def binding():
    return load_observation_binding()


@pytest.fixture
def validator(binding, feedback):
    return InvocationValidator(binding, feedback, REFERENCE_SCOPE, REFERENCE_SKELETON)


# --- Valid observations and provenance ------------------------------------

def test_valid_observation_becomes_evidence_with_provenance(validator):
    record = validator.validate_event(EVENT)
    assert record.id == "synthetic-process-tracing:invocation-001"
    assert (record.source_id, record.source_event_id) == ("synthetic-process-tracing",
                                                          "invocation-001")
    assert record.observation_type == "service_invocation"
    assert record.operational_identities == {"service": "claims-admin-prod",
                                             "process": "investigate"}
    assert record.correlation == {"process_execution_id": "investigate-execution-001"}
    assert (record.event_time, record.ingestion_time) == ("2026-10-30T10:00:00Z",
                                                          "2026-10-30T10:00:05Z")
    assert record.binding_id == "process-tracing-v1"
    assert record.evidence_kind == "synthetic_process_trace_interaction"
    assert record.raw_event == EVENT and record.raw_event is not EVENT


def test_observation_declares_no_relationship(validator):
    # Only identities, correlation and times: nothing about EA relationships.
    record = validator.validate_event(EVENT)
    text = json.dumps(record.__dict__).lower()
    assert "serving" not in text and "relationship" not in text and "missing" not in text


def test_process_outside_selected_scope_is_accepted(binding, feedback):
    assert "id-46627" not in {e["id"] for e in EXPERIMENTAL_SCOPE["elements"]}
    validator = InvocationValidator(binding, feedback, EXPERIMENTAL_SCOPE, EXPERIMENTAL_SKELETON)
    record = validator.validate_event(EVENT)
    assert record.operational_identities["process"] == "investigate"


def test_execution_id_is_optional_for_acceptance(validator):
    event = {k: v for k, v in EVENT.items() if k != "process_execution_id"}
    assert validator.validate_event(event).correlation == {"process_execution_id": None}


# --- Invalid and irrelevant observations ----------------------------------

@pytest.mark.parametrize("change, message", [
    ({"service_instance_id": None}, r"missing \['service_instance_id'\]"),
    ({"process_definition_key": ""}, r"missing \['process_definition_key'\]"),
    ({"event_id": None}, r"missing \['event_id'\]"),
    ({"event_type": None}, r"missing \['event_type'\]"),
    ({"source_id": "unbound-tracer"}, "Unexpected evidence source"),
    ({"event_type": "service_health"}, "not 'service_invocation'"),
    ({"event_time": "2026-10-30T10:00:00"}, "Timezone is required"),
    ({"ingestion_time": "soon"}, "Not an ISO 8601"),
])
def test_invalid_observations_are_rejected(validator, change, message):
    with pytest.raises(EventValidationError, match=message) as info:
        validator.validate_event({**EVENT, **change})
    assert not isinstance(info.value, IrrelevantObservationError)


@pytest.mark.parametrize("service", ["printing-prod", "fraud-scoring-prod"])
def test_observations_of_other_services_are_not_relevant(feedback, service):
    # printing-prod is mapped (to Printing), fraud-scoring-prod is not mapped:
    # neither maps to the DTO anchor, so neither is in its observation scope.
    validator = InvocationValidator(load_observation_binding(NEGATIVE_BINDING), feedback,
                                    REFERENCE_SCOPE, REFERENCE_SKELETON)
    with pytest.raises(IrrelevantObservationError, match="not mapped to the DTO anchor id-46909"):
        validator.validate_event({**EVENT, "service_instance_id": service})


def test_register_all_separates_rejections(validator):
    store = EvidenceStore()
    rejected, outcomes = register_all(
        [EVENT, {**EVENT, "event_id": "x", "service_instance_id": "printing-prod"},
         {**EVENT, "event_id": "y", "event_time": "nope"}], validator, store)
    assert [(r["event_id"], r["rejection"]) for r in rejected] == [
        ("x", REJECTED_NOT_RELEVANT), ("y", REJECTED_INVALID)]
    assert rejected[0]["raw_event"]["service_instance_id"] == "printing-prod"
    assert outcomes == [{"evidence_id": "synthetic-process-tracing:invocation-001",
                         "outcome": CREATED}]
    assert len(store) == 1


def test_rejected_observation_is_not_registered(validator):
    store = EvidenceStore()
    with pytest.raises(EventValidationError):
        register_invocation({**EVENT, "source_id": "other"}, validator, store)
    assert len(store) == 0


# --- Duplicates -----------------------------------------------------------

def test_duplicate_observation_is_registered_once(validator):
    store = EvidenceStore()
    outcomes = [register_invocation(dict(EVENT), validator, store)[1] for _ in range(2)]
    assert outcomes == [CREATED, DUPLICATE]
    assert len(store) == 1


def test_conflicting_payload_keeps_the_first(validator):
    store = EvidenceStore()
    register_invocation(EVENT, validator, store)
    _, outcome = register_invocation({**EVENT, "process_definition_key": "validate"},
                                     validator, store)
    assert outcome == CONFLICT
    (record,) = store
    assert record.operational_identities["process"] == "investigate"
    assert len(store.conflicts) == 1


# --- Separation from service health state ---------------------------------

def test_invocation_is_not_health_evidence():
    health = BindingValidator(load_binding(DEFAULT_BINDING), REFERENCE_SCOPE, REFERENCE_SKELETON)
    with pytest.raises(EventValidationError):
        health.validate_event(EVENT)


def test_invocations_leave_health_state_unchanged(validator):
    health = BindingValidator(load_binding(DEFAULT_BINDING), REFERENCE_SCOPE, REFERENCE_SKELETON)
    registry, store, history = ServiceInstanceRegistry(), EvidenceStore(), StateHistory()
    ingest({"event_id": "evt-001", "source_id": "service-monitor",
            "service_id": "claims-admin-prod", "status": "degraded",
            "event_time": "2026-10-30T11:00:00Z", "ingestion_time": "2026-10-30T11:01:00Z"},
           health, registry, store, history)
    before = [a.__dict__.copy() for a in history]
    invocations = EvidenceStore()
    register_invocation(EVENT, validator, invocations)
    assert [a.__dict__ for a in history] == before
    assert (len(registry), len(store), len(history)) == (1, 1, 1)


# --- Binding checks -------------------------------------------------------

def test_unreviewed_mapping_is_rejected(binding, feedback):
    mappings = tuple(replace(m, verification_status="proposed") if m.role == "process" else m
                     for m in binding.identity_mappings)
    with pytest.raises(BindingValidationError, match="not reviewed"):
        InvocationValidator(replace(binding, identity_mappings=mappings), feedback,
                            REFERENCE_SCOPE, REFERENCE_SKELETON)


def test_binding_without_anchor_mapping_is_rejected(binding, feedback):
    mappings = tuple(m for m in binding.identity_mappings if m.role != "service")
    with pytest.raises(BindingValidationError, match="maps no service identity to the DTO anchor"):
        InvocationValidator(replace(binding, identity_mappings=mappings), feedback,
                            REFERENCE_SCOPE, REFERENCE_SKELETON)


def test_feedback_for_another_profile_version_is_rejected(binding, feedback):
    stale = load(ROOT / "output/dto-skeleton.json")   # built with service_exposure v1.0
    with pytest.raises(BindingValidationError, match="v1.1.*v1.0"):
        InvocationValidator(binding, feedback, REFERENCE_SCOPE, stale)


def test_binding_must_record_fields_the_rule_requires(binding, feedback):
    with pytest.raises(BindingValidationError, match="process_execution_id"):
        InvocationValidator(replace(binding, correlation_fields=()), feedback,
                            REFERENCE_SCOPE, REFERENCE_SKELETON)


def test_binding_for_another_observation_type_is_rejected(binding, feedback):
    with pytest.raises(BindingValidationError, match="'message_exchange' observations"):
        InvocationValidator(replace(binding, observation_type="message_exchange"), feedback,
                            REFERENCE_SCOPE, REFERENCE_SKELETON)


def test_scope_and_skeleton_from_different_models_are_rejected(binding, feedback):
    with pytest.raises(BindingValidationError, match="different model"):
        InvocationValidator(binding, feedback, EXPERIMENTAL_SCOPE, REFERENCE_SKELETON)
