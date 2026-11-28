"""Tests for the dependency conformance interpreter.

Expected classifications follow from the semantic rule and the models:
- reference (ArchiSurance, standard rules): Serving id-46934 from Claims
  Administration (id-46909) to Investigate (id-46627) is selected
- experimental (exp-01 model): id-46934 is in neither scope nor model
- scoping control (ArchiSurance, rules without TR2): id-46934 is in the
  model but not selected
"""

import copy
import inspect
import json
from dataclasses import replace
from pathlib import Path

import pytest

import feedback.config
import interpreters.dependency_conformance as dc
import runtime.identity
import runtime.invocation
from experiments.conditions import run_condition
from feedback.config import load_feedback_config
from fingerprint import sha256_of
from interpreters.dependency_conformance import (
    AMBIGUOUS_IDENTITY,
    DOCUMENTED_DEPENDENCY,
    INSUFFICIENT_EVIDENCE,
    OUTSIDE_SELECTED_SCOPE,
    POTENTIAL_MISSING_RELATIONSHIP,
    UNRESOLVED_IDENTITY,
    UNSUPPORTED_RELATIONSHIP_PATTERN,
    ResolutionContextError,
    interpret_dependencies,
    load_resolution_context,
)
from runtime.identity import IdentityMapping
from runtime.invocation import InvocationValidator, load_observation_binding

ROOT = Path(__file__).resolve().parent.parent
EXP01 = ROOT / "output/experiments/exp-01-removed-serving-relationship"
ORIGINAL = ROOT / "ArchiSurance.archimate"
EXPERIMENTAL_MODEL = EXP01 / "experimental-ea-model.archimate"
NEGATIVE_BINDING = ROOT / "bindings/process-tracing-negative-controls.yml"
AS_OF = "2026-10-30T11:01:00Z"

SERVICE, INVESTIGATE, VALIDATE = "id-46909", "id-46627", "id-46659"
SERVING_TO_INVESTIGATE = "id-46934"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def event(event_id="invocation-001", process="investigate", execution="exec-1", **changes):
    e = {"event_id": event_id, "event_type": "service_invocation",
         "source_id": "synthetic-process-tracing", "process_execution_id": execution,
         "process_definition_key": process, "service_instance_id": "claims-admin-prod",
         "event_time": "2026-10-30T10:00:00Z", "ingestion_time": "2026-10-30T10:00:05Z"}
    e.update(changes)
    return {k: v for k, v in e.items() if v is not None}


class DTO:
    """A constructed DTO (scope, skeleton) with its complete model."""

    def __init__(self, model, scope, skeleton, binding=None):
        self.model, self.scope, self.skeleton = model, scope, skeleton
        self.feedback = load_feedback_config()
        self.binding = binding or load_observation_binding()
        self.validator = InvocationValidator(self.binding, self.feedback, scope, skeleton)
        self.context = load_resolution_context(model, scope, skeleton)

    def interpret(self, events, as_of=AS_OF, feedback=None):
        records = [self.validator.validate_event(e) for e in events]
        return interpret_dependencies(records, self.binding, feedback or self.feedback,
                                      self.scope, self.skeleton, self.context, as_of)

    def one(self, events, **kwargs):
        (result,) = self.interpret(events, **kwargs)
        return result


@pytest.fixture(scope="module")
def reference():
    return DTO(ORIGINAL, load(ROOT / "output/selected-scope.json"),
               load(ROOT / "output/dto-skeleton-v1.1.json"))


@pytest.fixture(scope="module")
def experimental():
    return DTO(EXPERIMENTAL_MODEL, load(EXP01 / "experimental-selected-scope.json"),
               load(EXP01 / "experimental-dto-skeleton.json"))


@pytest.fixture(scope="module")
def scoping_control(tmp_path_factory):
    out = tmp_path_factory.mktemp("scoping-control")
    settings = {"traversal_rules": ROOT / "experiments/traversal-rules-scoping-control.yml",
                "purpose_profile": ROOT / "purpose_profiles/service_exposure.yml",
                "anchor": {"id": SERVICE}, "binding": ROOT / "bindings/service-monitor.yml",
                "events": ROOT / "synthetic-logs/test-01-single-degradation.jsonl",
                "as_of": AS_OF}
    outputs = run_condition(ORIGINAL, settings, out, "scoping-control")
    return DTO(ORIGINAL, outputs["selected-scope"], outputs["dto-skeleton"])


# --- The three relationship classifications --------------------------------

def test_documented_dependency_in_selected_scope(reference):
    result = reference.one([event()])
    assert result.classification == DOCUMENTED_DEPENDENCY
    assert result.architectural_subjects == {"service_ea_id": SERVICE,
                                             "process_ea_id": INVESTIGATE}
    assert result.scope_membership == {"service_in_selected_scope": True,
                                       "process_in_selected_scope": True}
    a = result.relationship_assessment
    assert (a["present_in_selected_scope"], a["present_in_originating_ea"]) == (True, True)
    assert a["selected_scope_relationship_ids"] == [SERVING_TO_INVESTIGATE]
    assert a["originating_ea_relationship_ids"] == [SERVING_TO_INVESTIGATE]


def test_documented_dependency_outside_selected_scope(scoping_control):
    assert INVESTIGATE not in {e["id"] for e in scoping_control.scope["elements"]}
    result = scoping_control.one([event()])
    assert result.classification == OUTSIDE_SELECTED_SCOPE
    assert result.scope_membership == {"service_in_selected_scope": True,
                                       "process_in_selected_scope": False}
    a = result.relationship_assessment
    assert (a["present_in_selected_scope"], a["present_in_originating_ea"]) == (False, True)
    assert a["originating_ea_relationship_ids"] == [SERVING_TO_INVESTIGATE]
    assert "not necessarily a modelling error" in result.rationale


def test_potential_missing_relationship_in_complete_model(experimental):
    result = experimental.one([event()])
    assert result.classification == POTENTIAL_MISSING_RELATIONSHIP
    assert result.architectural_subjects == {"service_ea_id": SERVICE,
                                             "process_ea_id": INVESTIGATE}
    assert result.scope_membership == {"service_in_selected_scope": True,
                                       "process_in_selected_scope": False}
    a = result.relationship_assessment
    assert (a["present_in_selected_scope"], a["present_in_originating_ea"]) == (False, False)
    assert a["originating_ea_relationship_ids"] == []
    assert [p["originating_ea_paths"] for p in a["alternative_patterns"]] == [[], []]
    assert result.originating_ea_model["sha256"] == sha256_of(EXPERIMENTAL_MODEL)
    assert "does not establish that the EA model is incorrect" in result.rationale
    assert "Semantic review is required before architectural modification." in result.limitations


def test_unaffected_dependency_stays_documented_in_experimental(experimental):
    result = experimental.one([event(process="validate")])
    assert result.classification == DOCUMENTED_DEPENDENCY
    assert result.relationship_assessment["selected_scope_relationship_ids"] == ["id-46975"]


# --- Classifications that withhold a relationship conclusion ---------------

def test_insufficient_evidence_without_process_execution(experimental):
    result = experimental.one([event(execution=None)])
    assert result.classification == INSUFFICIENT_EVIDENCE
    assert result.relationship_assessment is None
    assert result.supporting_evidence_ids == []
    assert result.insufficient_evidence == [
        {"evidence_id": "synthetic-process-tracing:invocation-001",
         "reason": "does not report process_execution_id"}]


def test_minimum_distinct_executions(experimental):
    rule = experimental.feedback.semantic_rule
    stricter = replace(experimental.feedback, semantic_rule=replace(
        rule, evidence_requirements=replace(rule.evidence_requirements,
                                            min_distinct_process_executions=2)))
    same_execution = [event("a", execution="exec-1"), event("b", execution="exec-1")]
    assert experimental.one(same_execution, feedback=stricter).classification == \
        INSUFFICIENT_EVIDENCE
    two_executions = [event("a", execution="exec-1"), event("b", execution="exec-2")]
    assert experimental.one(two_executions, feedback=stricter).classification == \
        POTENTIAL_MISSING_RELATIONSHIP


def test_unresolved_identity(experimental):
    result = experimental.one([event(process="assess-fraud-risk")])
    assert result.classification == UNRESOLVED_IDENTITY
    assert result.relationship_assessment is None
    assert result.architectural_subjects == {"service_ea_id": SERVICE, "process_ea_id": None}
    assert result.operational_identities["process"] == ["assess-fraud-risk"]
    assert result.unresolved_conditions == [
        "No identity mapping for process identity 'assess-fraud-risk'"]


def test_ambiguous_identity(experimental):
    dto = DTO(experimental.model, experimental.scope, experimental.skeleton,
              load_observation_binding(NEGATIVE_BINDING))
    result = dto.one([event(process="claim-review")])
    assert result.classification == AMBIGUOUS_IDENTITY
    assert result.relationship_assessment is None
    assert [c["ea_id"] for c in result.identity_resolution["process"][0]["candidates"]] == [
        INVESTIGATE, VALIDATE]


def test_unsupported_element_type(experimental):
    dto = DTO(experimental.model, experimental.scope, experimental.skeleton,
              load_observation_binding(NEGATIVE_BINDING))
    result = dto.one([event(process="claims-handling")])
    assert result.classification == UNSUPPORTED_RELATIONSHIP_PATTERN
    assert result.relationship_assessment is None
    assert "is a BusinessFunction" in result.unresolved_conditions[0]


def test_unsupported_observation_type(experimental):
    record = experimental.validator.validate_event(event())
    record.observation_type = "message_exchange"
    (result,) = interpret_dependencies([record], experimental.binding, experimental.feedback,
                                       experimental.scope, experimental.skeleton,
                                       experimental.context, AS_OF)
    assert result.classification == UNSUPPORTED_RELATIONSHIP_PATTERN
    assert result.relationship_assessment is None
    assert "message_exchange" in result.unresolved_conditions[0]


# --- Direction, duplicates, traceability, time ------------------------------

MINI_MODEL = """<?xml version="1.0" encoding="UTF-8"?>
<archimate:model xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:archimate="http://www.archimatetool.com/archimate" name="mini" id="m">
  <folder name="Elements" id="f1" type="business">
    <element xsi:type="archimate:ApplicationService" name="S" id="s"/>
    <element xsi:type="archimate:BusinessProcess" name="P" id="p"/>
  </folder>
  <folder name="Relations" id="f2" type="relations">
    <element xsi:type="archimate:ServingRelationship" id="reverse" source="p" target="s"/>
  </folder>
</archimate:model>
"""


def test_relationship_direction_is_respected(tmp_path):
    model = tmp_path / "mini.archimate"
    model.write_text(MINI_MODEL, encoding="utf-8")
    source = {"model_id": "m", "sha256": sha256_of(model)}
    scope = {"source": source, "elements": [{"id": "s", "type": "ApplicationService",
                                             "name": "S"}], "relationships": []}
    skeleton = {"construction_id": "mini",
                "source": {"model_id": "m", "model_sha256": source["sha256"]},
                "purpose_profile": {"id": "service_exposure", "version": "1.1"},
                "anchor": {"ea_reference": {"model_id": "m", "concept_id": "s"}}}
    binding = replace(load_observation_binding(), identity_mappings=(
        IdentityMapping("ms", "service", "claims-admin-prod", "s", "verified"),
        IdentityMapping("mp", "process", "investigate", "p", "verified")))
    result = DTO(model, scope, skeleton, binding).one([event()])
    # A Serving from the process to the service is not the candidate.
    assert result.classification == POTENTIAL_MISSING_RELATIONSHIP
    assert result.relationship_assessment["reverse_direction_relationship_ids"] == ["reverse"]
    assert "opposite direction" in result.rationale


def test_duplicate_observations_give_one_finding(experimental):
    record = experimental.validator.validate_event(event())
    results = interpret_dependencies([record, copy.deepcopy(record)], experimental.binding,
                                     experimental.feedback, experimental.scope,
                                     experimental.skeleton, experimental.context, AS_OF)
    assert len(results) == 1
    assert results[0].supporting_evidence_ids == ["synthetic-process-tracing:invocation-001"]


def test_distinct_observations_remain_traceable(experimental):
    result = experimental.one([
        event("invocation-002", execution="exec-2", event_time="2026-10-30T10:20:00Z",
              ingestion_time="2026-10-30T10:20:04Z"),
        event("invocation-001", execution="exec-1")])
    assert result.supporting_evidence_ids == ["synthetic-process-tracing:invocation-001",
                                              "synthetic-process-tracing:invocation-002"]
    assert result.process_execution_ids == ["exec-1", "exec-2"]
    assert (result.first_observed_at, result.last_observed_at, result.known_since) == (
        "2026-10-30T10:00:00Z", "2026-10-30T10:20:00Z", "2026-10-30T10:20:04Z")


def test_only_evidence_known_by_as_of_is_interpreted(experimental):
    later = event("late", execution="exec-9", event_time="2026-10-30T12:00:00Z",
                  ingestion_time="2026-10-30T12:00:05Z")
    result = experimental.one([event(), later])
    assert result.supporting_evidence_ids == ["synthetic-process-tracing:invocation-001"]
    assert experimental.interpret([later]) == []


def test_identifiers_are_stable(experimental, reference):
    assert experimental.one([event()]).id == reference.one([event()]).id == \
        f"dependency_conformance:{SERVICE}:{INVESTIGATE}"


# --- Originating model version --------------------------------------------

def test_mismatched_model_is_rejected(experimental):
    # A DTO built from the experimental model must not be compared with the reference model.
    with pytest.raises(ResolutionContextError, match="not the model the DTO was constructed from"):
        load_resolution_context(ORIGINAL, experimental.scope, experimental.skeleton)


def test_mismatched_context_is_rejected_by_the_interpreter(experimental, reference):
    record = experimental.validator.validate_event(event())
    with pytest.raises(ResolutionContextError):
        interpret_dependencies([record], experimental.binding, experimental.feedback,
                               experimental.scope, experimental.skeleton, reference.context,
                               AS_OF)


# --- Nothing is modified, nothing is special-cased --------------------------

def test_interpretation_modifies_nothing(experimental):
    scope, skeleton = copy.deepcopy(experimental.scope), copy.deepcopy(experimental.skeleton)
    model_sha = sha256_of(EXPERIMENTAL_MODEL)
    experimental.interpret([event(), event("x", process="validate")])
    assert experimental.scope == scope and experimental.skeleton == skeleton
    assert sha256_of(EXPERIMENTAL_MODEL) == model_sha
    assert INVESTIGATE not in {e["id"] for e in experimental.scope["elements"]}


@pytest.mark.parametrize("module", [dc, runtime.invocation, runtime.identity, feedback.config])
def test_mechanism_has_no_scenario_specific_logic(module):
    source = inspect.getsource(module)
    for term in ("id-46", "Claims Administration", "Investigate", "claims-admin", "ground_truth",
                 "expected_outcomes", "exp-01", "exp-02"):
        assert term not in source, f"{module.__name__} mentions {term}"


def test_no_numeric_confidence(experimental):
    result = experimental.one([event()])
    assert not any("confidence" in key or "score" in key for key in result.__dict__)
