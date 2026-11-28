"""Shared test support for Checkpoint 3 (eligibility, proposals, validation).

Builds DTOs with the unchanged Checkpoint 1 pipeline and runs the
corrective feedback mechanism on given events. Expected values live in the
test modules, never here.
"""

import json
from dataclasses import asdict
from pathlib import Path

from experiments.conditions import run_condition
from feedback.config import load_feedback_config
from feedback.eligibility import assess_all
from feedback.proposals import generate_proposals
from interpreters.dependency_conformance import interpret_dependencies, load_resolution_context
from runtime.evidence import EvidenceStore
from runtime.invocation import InvocationValidator, load_observation_binding, register_all

ROOT = Path(__file__).resolve().parent.parent
EXP01 = ROOT / "output/experiments/exp-01-removed-serving-relationship"
ORIGINAL = ROOT / "ArchiSurance.archimate"
EXPERIMENTAL_MODEL = EXP01 / "experimental-ea-model.archimate"
FIXTURES = ROOT / "experiments/fixtures"
NEGATIVE_BINDING = ROOT / "bindings/process-tracing-negative-controls.yml"
AS_OF = "2026-10-30T11:01:00Z"

SERVICE, INVESTIGATE, VALIDATE = "id-46909", "id-46627", "id-46659"
SUBJECT = f"dependency_conformance:{SERVICE}:{INVESTIGATE}"
VALIDATE_SUBJECT = f"dependency_conformance:{SERVICE}:{VALIDATE}"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def event(event_id="invocation-001", process="investigate", execution="exec-1",
          event_time="2026-10-30T10:00:00Z", ingestion_time="2026-10-30T10:00:05Z", **changes):
    e = {"event_id": event_id, "event_type": "service_invocation",
         "source_id": "synthetic-process-tracing", "process_execution_id": execution,
         "process_definition_key": process, "service_instance_id": "claims-admin-prod",
         "event_time": event_time, "ingestion_time": ingestion_time}
    e.update(changes)
    return {k: v for k, v in e.items() if v is not None}


def evidence_id(event_id):
    return f"synthetic-process-tracing:{event_id}"


class DTO:
    """A constructed DTO (scope, skeleton) with its complete model."""

    def __init__(self, model, scope, skeleton, binding=None, feedback=None):
        self.model, self.scope, self.skeleton = model, scope, skeleton
        self.feedback = feedback or load_feedback_config()
        self.binding = binding or load_observation_binding()
        self.context = load_resolution_context(model, scope, skeleton)

    def with_binding(self, binding):
        return DTO(self.model, self.scope, self.skeleton, binding, self.feedback)

    def register(self, events):
        store = EvidenceStore()
        validator = InvocationValidator(self.binding, self.feedback, self.scope, self.skeleton)
        rejected, outcomes = register_all(events, validator, store)
        return store, rejected, outcomes

    def run(self, events, as_of=AS_OF):
        """Register, interpret, assess eligibility and generate proposals."""
        store, rejected, outcomes = self.register(events)
        records = store.versions()
        interpretations = [asdict(i) for i in interpret_dependencies(
            records, self.binding, self.feedback, self.scope, self.skeleton, self.context, as_of)]
        assessments = assess_all(interpretations, records, self.binding, self.feedback,
                                 self.scope, self.skeleton, self.context)
        registry, generation = generate_proposals(assessments, interpretations, self.feedback)
        return Run(self, store, records, rejected, outcomes, interpretations, assessments,
                   list(registry), generation, as_of)


class Run:
    def __init__(self, dto, store, records, rejected, outcomes, interpretations, assessments,
                 proposals, generation, as_of):
        self.dto, self.store, self.records = dto, store, records
        self.rejected, self.outcomes = rejected, outcomes
        self.interpretations, self.assessments = interpretations, assessments
        self.proposals, self.generation, self.as_of = proposals, generation, as_of

    def interpretation(self, subject=SUBJECT):
        return next(i for i in self.interpretations if i["subject_id"] == subject)

    def assessment(self, subject=SUBJECT):
        return next(a for a in self.assessments if a["subject_id"] == subject)

    def outcomes_by_subject(self):
        return {a["subject_id"]: a["outcome"] for a in self.assessments}


def build(model, rules, tmp_dir, prefix):
    """A DTO built by the Checkpoint 1 pipeline from model and traversal rules."""
    settings = {"traversal_rules": rules,
                "purpose_profile": ROOT / "purpose_profiles/service_exposure.yml",
                "anchor": {"id": SERVICE}, "binding": ROOT / "bindings/service-monitor.yml",
                "events": ROOT / "synthetic-logs/test-01-single-degradation.jsonl",
                "as_of": AS_OF}
    outputs = run_condition(model, settings, tmp_dir, prefix)
    return DTO(model, outputs["selected-scope"], outputs["dto-skeleton"])


def reference_dto():
    return DTO(ORIGINAL, load(ROOT / "output/selected-scope.json"),
               load(ROOT / "output/dto-skeleton-v1.1.json"))


def experimental_dto():
    return DTO(EXPERIMENTAL_MODEL, load(EXP01 / "experimental-selected-scope.json"),
               load(EXP01 / "experimental-dto-skeleton.json"))


# Two executions of Investigate, the observations of the main experiment.
INVESTIGATE_EVENTS = [
    event("invocation-001", execution="investigate-execution-001"),
    event("invocation-002", execution="investigate-execution-002",
          event_time="2026-10-30T10:20:00Z", ingestion_time="2026-10-30T10:20:04Z"),
]
# One source event, two incompatible accounts: Investigate or Validate.
CONFLICT = [
    event("invocation-101", execution="investigate-execution-101",
          event_time="2026-10-30T10:30:00Z", ingestion_time="2026-10-30T10:30:05Z"),
    event("invocation-101", process="validate", execution="validate-execution-101",
          event_time="2026-10-30T10:30:00Z", ingestion_time="2026-10-30T10:30:07Z"),
]
