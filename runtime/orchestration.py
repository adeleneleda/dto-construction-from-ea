"""Shared operationalisation path for any constructed DTO (Activities 3 and 4, Checkpoint 6B).

The same steps run for every purpose:

  1. load and check the construction (scope and skeleton of the same model)
  2. choose the runtime for the skeleton's operational entity type, which
     loads and validates its binding
  3. validate and register observations (EvidenceStore: duplicates, conflicts)
  4. resolve operational identities (inside the runtime's validator)
  5. establish the purpose-specific representation at an explicit as_of
  6. dispatch the interpreter the skeleton declares (interpreters.registry)
  7. return traceable interpretation records

Steps 2-5 are purpose-specific and are kept with the operational entity type
they support: ServiceInstanceRuntime wraps the existing Checkpoint 1 path
(BindingValidator, ingest, StateHistory) unchanged; ProcessExecutionRuntime
uses the lifecycle contract and correlation. Both reuse the generic evidence
store, timestamp parsing, identity resolution and provenance conventions.
This is an explicit table, not a plugin mechanism. The corrective feedback
pipeline is not routed through it.
"""

import json
from dataclasses import asdict
from pathlib import Path

from archimate.model import EAGraph
from fingerprint import content_fingerprint
from ingest_events import ingest
from interpreters.registry import dispatch
from runtime.binding import load_binding
from runtime.evidence import EvidenceStore
from runtime.invocation import REJECTED_INVALID
from runtime.lifecycle import LifecycleValidator, load_lifecycle_binding, register_lifecycle_events
from runtime.process_execution import establish_executions
from runtime.service_instance import ServiceInstanceRegistry
from runtime.state import StateHistory
from runtime.validator import BindingValidator, check_same_model
from selection.scope_file import load_ea_graph


class UnsupportedRuntimeError(ValueError):
    """No runtime supports the skeleton's operational entity type."""


class ServiceInstanceRuntime:
    """ServiceInstance health monitoring (service_exposure): the Checkpoint 1 path."""
    operational_type = "ServiceInstance"

    def __init__(self, binding_path, scope_data, skeleton):
        self.binding = load_binding(binding_path)
        self.validator = BindingValidator(self.binding, scope_data, skeleton)
        self.registry, self.store, self.history = (ServiceInstanceRegistry(), EvidenceStore(),
                                                   StateHistory())
        self.rejected, self.outcomes = [], []

    def register(self, events):
        for event in events:
            try:
                _, record, outcome = ingest(event, self.validator, self.registry, self.store,
                                            self.history)
            except ValueError as e:
                self.rejected.append({"event_id": event.get("event_id"),
                                      "rejection": REJECTED_INVALID, "error": str(e),
                                      "raw_event": event})
                continue
            self.outcomes.append({"evidence_id": record.id, "outcome": outcome})

    def establish(self, as_of, policy=None):
        return {"service_instances": list(self.registry), "state_history": self.history}

    def evidence_records(self):
        return self.store.versions()


class ProcessExecutionRuntime:
    """ProcessExecution lifecycle monitoring (process_performance)."""
    operational_type = "ProcessExecution"

    def __init__(self, binding_path, scope_data, skeleton):
        self.binding = load_lifecycle_binding(binding_path)
        self.validator = LifecycleValidator(self.binding, scope_data, skeleton)
        self.store = EvidenceStore()
        self.rejected, self.outcomes = [], []
        source = scope_data["source"]
        self.context = {
            "construction_id": skeleton.get("construction_id"),
            "skeleton_fingerprint": content_fingerprint(skeleton),
            "model_id": source.get("model_id"), "model_sha256": source.get("sha256"),
            "requirements": self.validator.applicable,
        }

    def register(self, events):
        rejected, outcomes = register_lifecycle_events(events, self.validator, self.store)
        self.rejected += rejected
        self.outcomes += outcomes

    def establish(self, as_of, policy=None):
        executions, assessment = establish_executions(self.store.versions(), as_of, self.context)
        return {"process_executions": executions, "performance_policy": policy,
                "evidence_assessment": assessment}

    def evidence_records(self):
        return self.store.versions()


RUNTIMES = {r.operational_type: r for r in (ServiceInstanceRuntime, ProcessExecutionRuntime)}


def load_construction(scope_path, skeleton_path):
    """(scope_data, skeleton, graph) after checking they describe the same model."""
    elements, relationships, scope_data = load_ea_graph(scope_path)
    skeleton = json.loads(Path(skeleton_path).read_text(encoding="utf-8"))
    check_same_model(scope_data, skeleton)
    return scope_data, skeleton, EAGraph(elements, relationships)


def runtime_class(skeleton):
    """The runtime for the skeleton's single operational entity type."""
    types = sorted({r["type"] for r in skeleton.get("operational_requirements", [])})
    if len(types) != 1:
        raise UnsupportedRuntimeError(
            f"Skeleton {skeleton.get('construction_id')} declares operational types {types}; "
            "exactly one is supported")
    if types[0] not in RUNTIMES:
        raise UnsupportedRuntimeError(
            f"No runtime supports operational type '{types[0]}'; supported: {sorted(RUNTIMES)}")
    return RUNTIMES[types[0]]


def operationalise(scope_data, skeleton, binding_path, events):
    """Steps 2-4: the runtime with its binding validated and events registered."""
    runtime = runtime_class(skeleton)(binding_path, scope_data, skeleton)
    runtime.register(events)
    return runtime


def interpret_at(runtime, skeleton, graph, as_of, policy=None):
    """Steps 5-7: (representation, dispatch result) at as_of."""
    representation = runtime.establish(as_of, policy)
    return representation, dispatch(skeleton, graph, representation, as_of)


def records_as_dicts(run):
    return [asdict(r) for r in run["records"]]
