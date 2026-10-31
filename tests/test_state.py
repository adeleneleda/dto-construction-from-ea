"""Tests for state assertions and bitemporal state queries.

The history follows the Step D example for claims-admin-prod:

    event time  ingestion time  reported health
    10:00       10:00:30        healthy
    11:00       11:01           degraded
    11:18       11:36           healthy      (late)
"""

import json
from pathlib import Path

import pytest

from ingest_events import ingest
from runtime.binding import DEFAULT_BINDING, load_binding
from runtime.evidence import EvidenceStore
from runtime.service_instance import ServiceInstanceRegistry
from runtime.state import (
    BEFORE_FIRST_OBSERVATION,
    COVERED,
    NOTHING_KNOWN,
    StateAssertion,
    StateHistory,
    StateQueryError,
    create_state_assertion,
)
from runtime.validator import BindingValidator

ROOT = Path(__file__).resolve().parent.parent
SCOPE = json.loads((ROOT / "output/selected-scope.json").read_text(encoding="utf-8"))
SKELETON = json.loads((ROOT / "output/dto-skeleton.json").read_text(encoding="utf-8"))
SERVICE = "service-monitor:claims-admin-prod"


def event(event_id, status, event_time, ingestion_time):
    return {"event_id": event_id, "source_id": "service-monitor",
            "service_id": "claims-admin-prod", "status": status,
            "event_time": f"2026-10-30T{event_time}Z",
            "ingestion_time": f"2026-10-30T{ingestion_time}Z"}


EVENTS = [
    event("evt-000", "healthy", "10:00:00", "10:00:30"),
    event("evt-001", "degraded", "11:00:00", "11:01:00"),
    event("evt-002", "healthy", "11:18:00", "11:36:00"),
]


def at(time):
    return f"2026-10-30T{time}Z"


def ingest_all(events):
    validator = BindingValidator(load_binding(DEFAULT_BINDING), SCOPE, SKELETON)
    registry, store, history = ServiceInstanceRegistry(), EvidenceStore(), StateHistory()
    for e in events:
        ingest(e, validator, registry, store, history)
    return store, history


@pytest.fixture
def history():
    return ingest_all(EVENTS)[1]


def test_assertion_from_sample_evidence():
    store, history = ingest_all([EVENTS[1]])
    assert list(history) == [StateAssertion(
        id="state:service-monitor:evt-001",
        subject_id=SERVICE,
        attribute="health_status",
        value="degraded",
        basis="source_reported_transition",
        effective_at="2026-10-30T11:00:00Z",
        known_since="2026-10-30T11:01:00Z",
        evidence_ids=["service-monitor:evt-001"],
    )]


def test_history_is_kept_not_overwritten(history):
    assert [a.value for a in history.history(SERVICE)] == ["healthy", "degraded", "healthy"]


def test_duplicate_and_conflicting_events_add_no_assertion():
    _, history = ingest_all([EVENTS[1], dict(EVENTS[1]), {**EVENTS[1], "status": "unavailable"}])
    assert [a.value for a in history] == ["degraded"]


def test_unknown_event_contract_has_no_basis():
    store, _ = ingest_all([EVENTS[1]])
    with pytest.raises(StateQueryError, match="sampled_observation"):
        create_state_assertion(next(iter(store)), "sampled_observation")


@pytest.mark.parametrize("valid_at, known_at, value", [
    ("11:20:00", "11:20:00", "degraded"),   # the 11:18 recovery has not arrived yet
    ("11:20:00", "11:40:00", "healthy"),    # ... and has by 11:40
    ("11:10:00", "11:40:00", "degraded"),   # late recovery does not rewrite earlier state
    ("10:30:00", "11:40:00", "healthy"),
    ("11:00:30", "11:00:45", "healthy"),    # degraded since 11:00, but not known until 11:01
])
def test_bitemporal_state(history, valid_at, known_at, value):
    view = history.get_state(service_id=SERVICE, valid_at=at(valid_at), known_at=at(known_at))
    assert (view.value, view.coverage) == (value, COVERED)


def test_view_cites_its_evidence(history):
    view = history.get_state(SERVICE, at("11:20:00"), at("11:40:00"))
    assert view.assertion_id == "state:service-monitor:evt-002"
    assert view.evidence_ids == ["service-monitor:evt-002"]
    assert (view.basis, view.effective_at) == ("source_reported_transition", at("11:18:00"))


def test_before_first_observation(history):
    view = history.get_state(SERVICE, at("09:00:00"), at("11:40:00"))
    assert (view.value, view.coverage) == (None, BEFORE_FIRST_OBSERVATION)


def test_nothing_known_yet(history):
    view = history.get_state(SERVICE, at("10:00:10"), at("10:00:10"))
    assert (view.value, view.coverage) == (None, NOTHING_KNOWN)
    assert view.last_evidence_known_since is None


def test_freshness(history):
    view = history.get_state(SERVICE, at("11:20:00"), at("11:20:00"), max_silence=900)
    assert view.last_evidence_known_since == at("11:01:00")
    assert view.seconds_since_last_evidence == 19 * 60
    assert view.stale is True
    fresh = history.get_state(SERVICE, at("11:40:00"), at("11:40:00"), max_silence=900)
    assert (fresh.seconds_since_last_evidence, fresh.stale) == (4 * 60, False)
    assert history.get_state(SERVICE, at("11:40:00"), at("11:40:00")).stale is None


def test_correction_with_same_effective_time_wins_once_known():
    correction = event("evt-001b", "unavailable", "11:00:00", "11:05:00")
    _, history = ingest_all([*EVENTS, correction])
    assert history.get_state(SERVICE, at("11:10:00"), at("11:02:00")).value == "degraded"
    view = history.get_state(SERVICE, at("11:10:00"), at("11:06:00"))
    assert view.value == "unavailable"
    assert view.contradicted_by == ["state:service-monitor:evt-001"]


def test_no_contradiction_in_consistent_history(history):
    assert history.contradictions() == []
    assert history.get_state(SERVICE, at("11:20:00"), at("11:40:00")).contradicted_by == []


def test_same_time_different_status_is_a_contradiction():
    conflicting = event("evt-002", "healthy", "11:00:00", "11:02:00")
    _, history = ingest_all([EVENTS[1], conflicting])
    assert history.contradictions() == [{
        "subject_id": SERVICE,
        "attribute": "health_status",
        "effective_at": at("11:00:00"),
        "assertions": [
            {"id": "state:service-monitor:evt-001", "value": "degraded",
             "known_since": at("11:01:00")},
            {"id": "state:service-monitor:evt-002", "value": "healthy",
             "known_since": at("11:02:00")},
        ],
    }]
    # Before the second report arrives there is nothing to contradict.
    assert history.get_state(SERVICE, at("11:10:00"), at("11:01:30")).contradicted_by == []
    view = history.get_state(SERVICE, at("11:10:00"), at("11:05:00"))
    assert (view.value, view.contradicted_by) == ("healthy", ["state:service-monitor:evt-001"])


def test_same_time_same_status_is_not_a_contradiction():
    corroborating = event("evt-002", "degraded", "11:00:00", "11:02:00")
    _, history = ingest_all([EVENTS[1], corroborating])
    assert history.contradictions() == []


def test_attribute_must_be_named_when_ambiguous(history):
    history.add(StateAssertion("state:x", SERVICE, "latency_class", "high",
                               "source_reported_transition", at("11:00:00"), at("11:01:00"),
                               ["x"]))
    with pytest.raises(StateQueryError, match="name one"):
        history.get_state(SERVICE, at("11:20:00"), at("11:40:00"))
    assert history.get_state(SERVICE, at("11:20:00"), at("11:40:00"),
                             attribute="latency_class").value == "high"
