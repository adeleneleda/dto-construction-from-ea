"""Tests for BindingValidator: bindings/service-monitor.yml against the
committed selected scope, DTO skeleton and purpose profile."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from runtime.binding import DEFAULT_BINDING, load_binding
from runtime.evidence import EventValidationError
from runtime.service_instance import EAReference
from runtime.validator import BindingValidationError, BindingValidator, EligibleEvent

ROOT = Path(__file__).resolve().parent.parent
SCOPE = json.loads((ROOT / "output/selected-scope.json").read_text(encoding="utf-8"))
SKELETON = json.loads((ROOT / "output/dto-skeleton.json").read_text(encoding="utf-8"))
EVENT = json.loads((ROOT / "synthetic-logs/service-health.jsonl").read_text().splitlines()[0])
MODEL_ID = "id-1af2944d-77b2-4f6a-b0ec-06cf89d9043e"


@pytest.fixture
def binding():
    return load_binding(DEFAULT_BINDING)


def with_identity(binding, **changes):
    return replace(binding, identity=replace(binding.identity, **changes))


def copy(data):
    return json.loads(json.dumps(data))


def test_sample_event_is_eligible(binding):
    eligible = BindingValidator(binding, SCOPE, SKELETON).validate_event(EVENT)
    assert eligible == EligibleEvent(
        event_id="evt-001",
        source_id="service-monitor",
        source_identity="claims-admin-prod",
        attribute="health_status",
        value="degraded",
        ea_reference=EAReference(
            model_id=MODEL_ID,
            model_sha256="91b8ee8191805c986cd469fa719cfd1e16a940aff4ebab4b51f9213cc103fa5c",
            concept_id="id-46909",
        ),
        ea_name="Claims Administration",
        binding_id="service-monitor-v1",
    )


# Binding checks

def test_unreviewed_binding_is_rejected(binding):
    with pytest.raises(BindingValidationError, match="review status 'proposed'"):
        BindingValidator(with_identity(binding, verification_status="proposed"), SCOPE, SKELETON)


def test_target_missing_from_scope_is_rejected(binding):
    with pytest.raises(BindingValidationError, match="not in the selected scope"):
        BindingValidator(with_identity(binding, target_ea_id="id-unknown"), SCOPE, SKELETON)


def test_target_of_wrong_type_is_rejected(binding):
    process = next(e["id"] for e in SCOPE["elements"] if e["type"] == "BusinessProcess")
    with pytest.raises(BindingValidationError, match="is a BusinessProcess, not a ApplicationService"):
        BindingValidator(with_identity(binding, target_ea_id=process), SCOPE, SKELETON)


def test_target_must_be_skeleton_anchor(binding):
    skeleton = copy(SKELETON)
    skeleton["anchor"]["ea_reference"]["concept_id"] = "id-other"
    with pytest.raises(BindingValidationError, match="not the DTO skeleton's anchor"):
        BindingValidator(binding, SCOPE, skeleton)


def test_target_must_be_required_by_skeleton(binding):
    skeleton = {**SKELETON, "operational_requirements": []}
    with pytest.raises(BindingValidationError, match="no ServiceInstance requirement"):
        BindingValidator(binding, SCOPE, skeleton)


def test_unknown_event_contract_is_rejected(binding):
    unknown = replace(binding, semantic=replace(binding.semantic, event_contract="snapshot"))
    with pytest.raises(BindingValidationError, match="unknown event contract 'snapshot'"):
        BindingValidator(unknown, SCOPE, SKELETON)


def test_binding_values_must_be_allowed_by_skeleton(binding):
    skeleton = copy(SKELETON)
    skeleton["attribute_schemas"][0]["attributes"][0]["allowed_values"] = ["healthy", "degraded"]
    with pytest.raises(BindingValidationError, match="unavailable"):
        BindingValidator(binding, SCOPE, skeleton)


@pytest.mark.parametrize("change", [{"model_id": "other-model"}, {"model_sha256": "0" * 64}])
def test_skeleton_from_other_model_is_rejected(binding, change):
    skeleton = {**SKELETON, "source": {**SKELETON["source"], **change}}
    with pytest.raises(BindingValidationError, match="different model"):
        BindingValidator(binding, SCOPE, skeleton)


def test_sha256_is_optional(binding):
    scope = {**SCOPE, "source": {**SCOPE["source"], "sha256": None}}
    skeleton = {**SKELETON, "source": {**SKELETON["source"], "model_sha256": None}}
    validator = BindingValidator(binding, scope, skeleton)
    assert validator.ea_reference == EAReference(MODEL_ID, None, "id-46909")


# Event checks

@pytest.mark.parametrize("change, message", [
    ({"source_id": "other-monitor"}, "Unexpected evidence source"),
    ({"service_id": "claims-admin-test"}, "Unresolved service identity"),
    ({"status": "on_fire"}, "Invalid health_status 'on_fire'"),
    ({"event_id": None}, "status_transition contract; missing \\['event_id'\\]"),
    ({"ingestion_time": ""}, "missing \\['ingestion_time'\\]"),
    ({"event_time": "yesterday"}, "Not an ISO 8601"),
    ({"event_time": "2026-10-30T11:00:00"}, "Timezone is required"),
])
def test_invalid_events_are_rejected(binding, change, message):
    validator = BindingValidator(binding, SCOPE, SKELETON)
    with pytest.raises(EventValidationError, match=message):
        validator.validate_event({**EVENT, **change})
