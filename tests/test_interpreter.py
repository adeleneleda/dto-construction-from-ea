"""Tests for the service health interpreter, on the synthetic test logs.

Claims Administration (id-46909) directly serves three business processes:
Investigate (id-46627), Notify Additional Stakeholders (id-46643) and
Validate (id-46659).
"""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from archimate.model import EAGraph
from ingest_events import ingest, read_events
from tests.test_state import event
from interpreters.service_health import (
    CURRENT,
    HISTORICAL,
    UNRESOLVED,
    InterpretationError,
    interpret,
    interpret_history,
)
from runtime.binding import DEFAULT_BINDING, load_binding
from runtime.evidence import EvidenceStore
from runtime.service_instance import ServiceInstanceRegistry
from runtime.state import StateHistory
from runtime.validator import BindingValidator
from selection.scope_file import load_ea_graph

ROOT = Path(__file__).resolve().parent.parent
SCOPE_FILE = ROOT / "output/selected-scope.json"
SKELETON = json.loads((ROOT / "output/dto-skeleton.json").read_text(encoding="utf-8"))
BEHAVIOR = SKELETON["behavior"]
SERVED_PROCESSES = {"id-46627": "id-46934", "id-46643": "id-46986", "id-46659": "id-46975"}


@pytest.fixture(scope="module")
def graph():
    elements, relationships, _ = load_ea_graph(SCOPE_FILE)
    return EAGraph(elements, relationships)


def run(log):
    """(service instance, state history) after ingesting a synthetic log."""
    return run_events(read_events(ROOT / "synthetic-logs" / log))


def run_events(events):
    scope = json.loads(SCOPE_FILE.read_text(encoding="utf-8"))
    validator = BindingValidator(load_binding(DEFAULT_BINDING), scope, SKELETON)
    registry, store, history = ServiceInstanceRegistry(), EvidenceStore(), StateHistory()
    for e in events:
        ingest(e, validator, registry, store, history)
    (service,) = registry
    return service, history


def at(time):
    return f"2026-10-30T{time}Z"


def test_degradation_exposes_directly_served_processes(graph):
    service, history = run("test-01-single-degradation.jsonl")
    (assertion,) = history
    records = interpret(service, assertion, graph, BEHAVIOR)

    assert {r.target_ea_id: r.supporting_relationship_id for r in records} == SERVED_PROCESSES
    for r in records:
        assert r.type == "potentially_exposed"
        assert r.subject_ea_id == "id-46909"
        assert r.supporting_state_assertion_id == "state:service-monitor:evt-001"
        assert r.supporting_evidence_ids == ["service-monitor:evt-001"]
        assert r.actual_disruption == "unknown"
        assert (r.effective_at, r.known_since) == (at("11:00:00"), at("11:01:00"))
        assert "do_not_infer_actual_disruption" in r.limitations
        assert (r.interpreter, r.interpreter_version) == ("service_health", "1.0")


def test_unavailable_also_triggers(graph):
    service, history = run("test-01-single-degradation.jsonl")
    (assertion,) = history
    assert len(interpret(service, replace(assertion, value="unavailable"), graph, BEHAVIOR)) == 3


def test_healthy_produces_no_finding(graph):
    service, history = run("test-01-single-degradation.jsonl")
    (assertion,) = history
    assert interpret(service, replace(assertion, value="healthy"), graph, BEHAVIOR) == []


def test_component_and_functions_are_not_exposed(graph):
    service, history = run("test-01-single-degradation.jsonl")
    targets = {r.target_ea_id for r in interpret(service, next(iter(history)), graph, BEHAVIOR)}
    # Handle Claim, Claims Handling, Underwriting and the component are in scope
    # but not directly served processes.
    assert targets.isdisjoint({"id-46608", "id-46667", "id-46630", "id-46918"})


def test_contradiction_is_unresolved(graph):
    service, history = run("test-04-conflicting-status.jsonl")
    records = interpret_history(service, history, graph, BEHAVIOR, at("11:05:00"))
    assert len(records) == 1
    (record,) = records
    assert record.type == UNRESOLVED
    assert record.target_ea_id is None
    assert record.competing_assertion_ids == [
        "state:service-monitor:evt-001", "state:service-monitor:evt-002"]
    assert record.supporting_evidence_ids == [
        "service-monitor:evt-001", "service-monitor:evt-002"]
    assert record.status == CURRENT
    assert record.superseded_by is None


def test_before_contradiction_is_known_degradation_is_interpreted(graph):
    service, history = run("test-04-conflicting-status.jsonl")
    records = interpret_history(service, history, graph, BEHAVIOR, at("11:01:00"))
    assert {r.target_ea_id for r in records} == set(SERVED_PROCESSES)
    assert {r.type for r in records} == {"potentially_exposed"}
    assert {r.status for r in records} == {CURRENT}
    assert {r.supporting_evidence_ids[0] for r in records} == {"service-monitor:evt-001"}


def test_contradiction_is_known_when_its_last_assertion_arrives(graph):
    service, history = run("test-04-conflicting-status.jsonl")
    (record,) = interpret_history(service, history, graph, BEHAVIOR, at("11:02:00"))
    assert record.type == UNRESOLVED
    assert record.effective_at == at("11:00:00")
    assert record.known_since == at("11:02:00")
    assert record.as_of == at("11:02:00")


def test_recovery_keeps_findings_as_historical(graph):
    service, history = run("test-03-degradation-recovery.jsonl")

    during = interpret_history(service, history, graph, BEHAVIOR, at("11:10:00"))
    assert {r.status for r in during} == {CURRENT}

    after = interpret_history(service, history, graph, BEHAVIOR, at("11:20:00"))
    assert [r.id for r in after] == [r.id for r in during]
    for r in after:
        assert r.status == HISTORICAL
        assert r.superseded_by == "state:service-monitor:evt-002"


def test_repeated_degradation_findings_are_all_current(graph):
    service, history = run("test-02-repeated-degradation.jsonl")
    records = interpret_history(service, history, graph, BEHAVIOR, at("11:05:00"))
    assert len(records) == 6
    assert {r.status for r in records} == {CURRENT}


def test_assertion_about_another_subject_is_rejected(graph):
    service, history = run("test-01-single-degradation.jsonl")
    (assertion,) = history
    with pytest.raises(InterpretationError, match="is about other"):
        interpret(service, replace(assertion, subject_id="other"), graph, BEHAVIOR)


def test_unexpected_attribute_is_rejected(graph):
    service, history = run("test-01-single-degradation.jsonl")
    (assertion,) = history
    with pytest.raises(InterpretationError, match="'latency'"):
        interpret(service, replace(assertion, attribute="latency"), graph, BEHAVIOR)


def test_incompatible_ea_element_is_rejected(graph):
    service, history = run("test-01-single-degradation.jsonl")
    service = replace(service, ea_reference=replace(service.ea_reference, concept_id="id-46918"))
    with pytest.raises(InterpretationError, match="not an ApplicationService"):
        interpret(service, next(iter(history)), graph, BEHAVIOR)


def test_other_interpreter_is_rejected(graph):
    service, history = run("test-01-single-degradation.jsonl")
    with pytest.raises(InterpretationError, match="not 'service_health'"):
        interpret(service, next(iter(history)), graph, {**BEHAVIOR, "interpreter": "other"})


def test_superseded_by_is_the_next_transition(graph):
    service, history = run_events([
        event("evt-001", "degraded", "11:00:00", "11:01:00"),
        event("evt-002", "healthy", "11:18:00", "11:19:00"),
        event("evt-003", "degraded", "11:30:00", "11:31:00"),
        event("evt-004", "healthy", "11:45:00", "11:46:00"),
    ])
    records = interpret_history(service, history, graph, BEHAVIOR, at("12:00:00"))
    assert {(r.supporting_state_assertion_id, r.status, r.superseded_by) for r in records} == {
        ("state:service-monitor:evt-001", HISTORICAL, "state:service-monitor:evt-002"),
        ("state:service-monitor:evt-003", HISTORICAL, "state:service-monitor:evt-004"),
    }
    assert {r.as_of for r in records} == {at("12:00:00")}


def test_superseded_by_is_left_out_when_ambiguous(graph):
    service, history = run_events([
        event("evt-001", "degraded", "11:00:00", "11:01:00"),
        event("evt-002", "healthy", "11:18:00", "11:19:00"),
        event("evt-003", "degraded", "11:18:00", "11:20:00"),
    ])
    records = interpret_history(service, history, graph, BEHAVIOR, at("11:30:00"))
    historical = [r for r in records if r.status == HISTORICAL]
    assert len(historical) == 3
    assert {r.superseded_by for r in historical} == {None}


def test_future_effective_assertion_is_not_interpreted_yet(graph):
    # Known at 11:02 but only effective from 11:30.
    service, history = run_events([
        event("evt-001", "degraded", "11:00:00", "11:01:00"),
        event("evt-002", "unavailable", "11:30:00", "11:02:00"),
    ])
    records = interpret_history(service, history, graph, BEHAVIOR, at("11:10:00"))
    assert {r.supporting_state_assertion_id for r in records} == {"state:service-monitor:evt-001"}
    assert {r.status for r in records} == {CURRENT}
