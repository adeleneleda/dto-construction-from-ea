"""Tests for Checkpoint 6B: lifecycle observations, ProcessExecution correlation, the
process performance interpreter, the operationalisation assessment, the construction
safeguards and exp-06 reproducibility.

The DTO is the committed exp-05 process performance construction (Handle Claim and
its five constituents). Events are small inline fixtures; expected values are stated
here by hand, not computed with the functions under test.
"""

import copy
import itertools
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from archimate.model import BusinessProcess, EAGraph, EARelationship
from construction.constructor import CONSTRUCTION_SOURCES, construct, construction_implementation
from construction.profile import load_profile
from fingerprint import content_fingerprint, sha256_of
from interpreters.performance_policy import PolicyValidationError, check_policy_applies, \
    load_policy, parse_policy
from interpreters.process_performance import InterpretationError, interpret_performance
from interpreters.registry import COMPLETED, UNKNOWN_INTERPRETER, dispatch
from runtime.evidence import DUPLICATE, EventValidationError, EvidenceStore
from runtime.lifecycle import LifecycleValidator, execution_id, load_lifecycle_binding, \
    register_lifecycle_events
from runtime.operationalisation import assess_operationalisation
from runtime.orchestration import ProcessExecutionRuntime, ServiceInstanceRuntime, \
    UnsupportedRuntimeError, interpret_at, load_construction, operationalise, runtime_class
from runtime.validator import BindingValidationError

ROOT = Path(__file__).resolve().parent.parent
EXP05 = ROOT / "output/experiments/exp-05-process-performance-construction"
EXP06 = ROOT / "output/experiments/exp-06-process-performance-operationalisation"
BINDING = ROOT / "bindings/process-lifecycle.yml"
NEG_BINDING = ROOT / "bindings/process-lifecycle-negative-controls.yml"
POLICY = ROOT / "performance_policies/process-performance-thresholds.yml"
SRC = "synthetic-process-monitor"
PAY, INVESTIGATE, CAPTURE, NOTIFY, VALIDATE, HANDLE_CLAIM = (
    "id-46294", "id-46627", "id-46641", "id-46643", "id-46659", "id-46608")
LATE = "2026-12-31T00:00:00Z"


@pytest.fixture(scope="module")
def pp():
    return load_construction(EXP05 / "process-performance-selected-scope.json",
                             EXP05 / "process-performance-dto-skeleton.json")


@pytest.fixture(scope="module")
def policy():
    return load_policy(POLICY)


def ev(eid, kind, key, exe, t, ing=None, src=SRC, **extra):
    e = {"event_id": eid, "event_type": f"process_{kind}", "source_id": src,
         "process_definition_key": key, "process_execution_id": exe,
         "event_time": f"2026-10-30T{t}Z", "ingestion_time": f"2026-10-30T{ing or t}Z"}
    e.update(extra)
    return e


def run(pp, events, as_of=LATE, policy=None, binding=BINDING):
    scope, skeleton, graph = pp
    runtime = operationalise(scope, skeleton, binding, events)
    representation, result = interpret_at(runtime, skeleton, graph, as_of, policy)
    return runtime, representation["process_executions"], result


def by_exe(executions):
    return {e["execution_key"]["process_execution_id"]: e for e in executions}


def status(e):
    return e["lifecycle_assessment"]["status"]


def duration(e):
    return e["derived_attributes"]["duration_seconds"]["value"]


# --- Construction safeguards -----------------------------------------------------------

def test_repeated_context_relationships_give_one_requirement_per_element():
    profile = load_profile(ROOT / "purpose_profiles/process_performance.yml")
    elements = {i: BusinessProcess(i, i) for i in ("parent", "a", "b")}
    rels = {r: EARelationship(r, "CompositionRelationship", "parent", t)
            for r, t in (("r1", "a"), ("r2", "a"), ("r3", "b"))}
    skeleton = construct(EAGraph(elements, rels), {"model_id": "m"}, "parent", profile, "x")
    assert [(r["ea_reference"]["concept_id"], r["applies_via"])
            for r in skeleton["operational_requirements"]] == [
        ("a", {"context": "constituent_processes", "relationship_id": "r1",
               "relationship_ids": ["r1", "r2"]}),
        ("b", {"context": "constituent_processes", "relationship_id": "r3"})]
    assert [g.get("target") for g in skeleton["information_gaps"]
            if g["kind"] == "missing_identity_binding"] == ["a", "b"]
    # The context itself still lists every relationship.
    assert len(skeleton["architectural_context"]["constituent_processes"]) == 3


def test_construction_implementation_identifies_source_files():
    record = construction_implementation()
    assert set(record["source_sha256"]) == set(CONSTRUCTION_SOURCES)
    assert record["source_sha256"]["construction/constructor.py"] == \
        sha256_of(ROOT / "construction/constructor.py")
    assert record["sources_fingerprint"] == content_fingerprint(record["source_sha256"])
    assert record["constructor_version"] == "1.0"


# --- Binding and identity --------------------------------------------------------------

def test_valid_binding_maps_all_five_constituents(pp):
    scope, skeleton, _ = pp
    report = LifecycleValidator(load_lifecycle_binding(BINDING), scope, skeleton).report()
    assert report["applicable_processes"] == [PAY, INVESTIGATE, CAPTURE, NOTIFY, VALIDATE]
    assert all(m["applicable"] and m["key_resolution"] == "resolved"
               for m in report["identity_mappings"])
    assert all(c["passed"] for c in report["checks"])


def _binding_variant(tmp_path, change):
    raw = yaml.safe_load(BINDING.read_text())
    change(raw)
    path = tmp_path / "binding.yml"
    path.write_text(yaml.safe_dump(raw))
    return path


@pytest.mark.parametrize("change, message", [
    (lambda r: r["purpose_profile"].update(id="service_exposure"), "written for"),
    (lambda r: r["identity_mappings"][0].update(verification_status="proposed"), "not reviewed"),
    (lambda r: r["observation"].update(semantics_verification_status="draft"), "semantics status"),
    (lambda r: r["observation"]["event_types"].update(process_paused={
        "target_attribute": "started_at", "semantics": "x"}), "unsupported"),
    (lambda r: r["observation"]["event_types"]["process_started"].update(
        target_attribute="completed_at"), "process_started supplies"),
    (lambda r: r["execution_correlation"].update(cross_source_correlation="supported"),
     "cross-source"),
    (lambda r: r["observation"].update(event_contract="status_transition"), "unknown"),
    (lambda r: r.update(operational_type="ServiceInstance"), "requirement"),
])
def test_invalid_bindings_are_refused(pp, tmp_path, change, message):
    scope, skeleton, _ = pp
    with pytest.raises(BindingValidationError, match=message):
        LifecycleValidator(load_lifecycle_binding(_binding_variant(tmp_path, change)), scope,
                           skeleton)


@pytest.mark.parametrize("event, rejection, resolution", [
    (ev("x1", "started", "archive-claim", "e", "09:00:00"), "unresolved_identity", "unresolved"),
    (ev("x2", "started", "review", "e", "09:00:00"), "unresolved_identity", "ambiguous"),
    (ev("x3", "started", "issue-new-policy", "e", "09:00:00"), "unresolved_identity",
     "unresolved"),
    (ev("x4", "started", "handle-claim", "e", "09:00:00"), "not_relevant", None),
    (ev("x5", "started", "investigate", "e", "09:00:00", src="other-monitor"), "invalid", None),
    (ev("x6", "paused", "investigate", "e", "09:00:00"), "invalid", None),
    ({**ev("x7", "started", "investigate", "e", "09:00:00"), "process_execution_id": ""},
     "invalid", None),
    ({**ev("x8", "started", "investigate", "e", "09:00:00"), "event_time": "2026-10-30T09:00"},
     "invalid", None),
])
def test_rejections_distinguish_invalid_unresolved_and_irrelevant(pp, event, rejection,
                                                                 resolution):
    scope, skeleton, _ = pp
    validator = LifecycleValidator(load_lifecycle_binding(NEG_BINDING), scope, skeleton)
    store = EvidenceStore()
    rejected, outcomes = register_lifecycle_events([event], validator, store)
    assert outcomes == [] and len(store) == 0
    (r,) = rejected
    assert r["rejection"] == rejection
    assert r.get("identity_resolution", {}).get("status") == resolution


def test_unresolved_identity_is_not_called_irrelevant(pp):
    _, executions, _ = run(pp, [ev("x", "started", "archive-claim", "e", "09:00:00")],
                           binding=NEG_BINDING)
    assert executions == []


def test_execution_ids_are_isolated_by_definition_and_source():
    assert execution_id(SRC, "investigate", "execution-001") != \
        execution_id(SRC, "validate", "execution-001")
    assert execution_id("s1", "investigate", "e") != execution_id("s2", "investigate", "e")
    # Parts are encoded, so separators inside values cannot collide.
    assert execution_id("a/b", "c", "d") != execution_id("a", "b/c", "d")


def test_same_execution_id_under_two_definitions_gives_two_executions(pp):
    _, executions, _ = run(pp, [ev("1", "started", "investigate", "execution-001", "09:00:00"),
                                ev("2", "started", "validate", "execution-001", "09:00:00")])
    assert sorted(e["ea_reference"]["concept_id"] for e in executions) == [INVESTIGATE, VALIDATE]


# --- Lifecycle correlation ----------------------------------------------------------------

def test_start_and_completion_correlate_into_a_completed_execution(pp):
    _, executions, _ = run(pp, [ev("1", "started", "investigate", "e1", "09:00:00"),
                                ev("2", "completed", "investigate", "e1", "09:45:00")])
    (e,) = executions
    assert status(e) == "complete" and duration(e) == 2700.0
    assert e["derived_attributes"]["execution_status"]["value"] == "completed"
    assert e["ea_reference"]["concept_id"] == INVESTIGATE
    assert e["observed_attributes"]["started_at"]["evidence_ids"] == [f"{SRC}:1"]


def test_start_only_is_running_without_duration(pp):
    _, (e,), _ = run(pp, [ev("1", "started", "investigate", "e1", "09:00:00")])
    assert status(e) == "incomplete"
    assert e["derived_attributes"]["execution_status"]["value"] == "running"
    assert duration(e) is None


def test_multiple_executions_of_one_process(pp):
    _, executions, _ = run(pp, [ev("1", "started", "pay", "a", "09:00:00"),
                                ev("2", "completed", "pay", "a", "09:10:00"),
                                ev("3", "started", "pay", "b", "10:00:00"),
                                ev("4", "completed", "pay", "b", "10:30:00")])
    assert {k: duration(e) for k, e in by_exe(executions).items()} == {"a": 600.0, "b": 1800.0}


def test_identical_duplicate_counts_once(pp):
    start = ev("1", "started", "pay", "a", "09:00:00")
    runtime, executions, _ = run(pp, [start, dict(start), ev("2", "completed", "pay", "a",
                                                             "09:10:00")])
    assert [o["outcome"] for o in runtime.outcomes].count(DUPLICATE) == 1
    (e,) = executions
    assert e["evidence_ids"] == [f"{SRC}:1", f"{SRC}:2"]
    assert e["observed_attributes"]["started_at"]["corroborated"] is False


def test_distinct_observations_of_the_same_fact_corroborate(pp):
    _, (e,), _ = run(pp, [ev("1", "started", "pay", "a", "09:00:00"),
                          ev("2", "started", "pay", "a", "09:00:00", ing="09:01:00"),
                          ev("3", "completed", "pay", "a", "09:10:00")])
    assert status(e) == "complete" and duration(e) == 600.0
    assert e["observed_attributes"]["started_at"]["evidence_ids"] == [f"{SRC}:1", f"{SRC}:2"]
    assert e["observed_attributes"]["started_at"]["corroborated"] is True


def test_evidence_identity_conflict_is_disputed_and_retained(pp):
    runtime, (e,), _ = run(pp, [ev("1", "started", "pay", "a", "09:00:00"),
                                ev("1", "started", "pay", "a", "09:05:00"),
                                ev("2", "completed", "pay", "a", "10:00:00")])
    assert [o["outcome"] for o in runtime.outcomes] == ["created", "conflict", "created"]
    assert status(e) == "disputed" and duration(e) is None
    assert e["derived_attributes"]["execution_status"]["value"] is None
    (conflict,) = e["lifecycle_assessment"]["evidence_identity_conflicts"]
    assert conflict["evidence_id"] == f"{SRC}:1" and len(conflict["payload_fingerprints"]) == 2


def test_disputed_identity_cannot_establish_a_transition_alone(pp):
    # Two payloads under one identity agreeing on the event time, differing in ingestion time.
    _, (e,), _ = run(pp, [ev("1", "started", "pay", "a", "09:00:00"),
                          ev("1", "started", "pay", "a", "09:00:00", ing="09:02:00"),
                          ev("2", "completed", "pay", "a", "10:00:00")])
    assert e["lifecycle_assessment"]["transitions"]["started_at"]["status"] == "disputed_only"
    assert status(e) == "disputed" and duration(e) is None


def test_undisputed_evidence_establishes_a_transition_a_dispute_agrees_with(pp):
    _, (e,), _ = run(pp, [ev("1", "started", "pay", "a", "09:00:00"),
                          ev("1", "started", "pay", "a", "09:00:00", ing="09:02:00"),
                          ev("3", "started", "pay", "a", "09:00:00"),
                          ev("2", "completed", "pay", "a", "10:00:00")])
    assert status(e) == "complete" and duration(e) == 3600.0
    assert e["observed_attributes"]["started_at"]["evidence_ids"] == [f"{SRC}:3"]
    assert e["lifecycle_assessment"]["disputed_evidence_excluded_from_support"] == [f"{SRC}:1"]


@pytest.mark.parametrize("events, attribute", [
    ([ev("1", "started", "pay", "a", "09:00:00"), ev("2", "started", "pay", "a", "09:05:00"),
      ev("3", "completed", "pay", "a", "10:00:00")], "started_at"),
    ([ev("1", "started", "pay", "a", "09:00:00"), ev("2", "completed", "pay", "a", "10:00:00"),
      ev("3", "completed", "pay", "a", "10:10:00")], "completed_at"),
])
def test_conflicting_lifecycle_timestamps_are_disputed(pp, events, attribute):
    _, (e,), _ = run(pp, events)
    assert status(e) == "disputed" and duration(e) is None
    assert [c["attribute"] for c in e["lifecycle_assessment"]["lifecycle_conflicts"]] == [attribute]
    assert e["lifecycle_assessment"]["evidence_identity_conflicts"] == []


def test_completion_without_start_is_unresolved(pp):
    _, (e,), _ = run(pp, [ev("1", "completed", "pay", "a", "10:00:00")])
    assert status(e) == "unresolved"
    assert duration(e) is None and e["derived_attributes"]["execution_status"]["value"] is None


def test_completion_before_start_is_inconsistent(pp):
    _, (e,), _ = run(pp, [ev("1", "started", "pay", "a", "10:00:00"),
                          ev("2", "completed", "pay", "a", "09:30:00")])
    assert status(e) == "inconsistent" and duration(e) is None


def test_zero_duration_is_valid(pp):
    _, (e,), _ = run(pp, [ev("1", "started", "pay", "a", "10:00:00"),
                          ev("2", "completed", "pay", "a", "10:00:00")])
    assert status(e) == "complete" and duration(e) == 0.0


def test_duration_uses_event_times_not_ingestion_times(pp):
    _, (e,), _ = run(pp, [ev("1", "started", "pay", "a", "09:00:00", ing="11:00:00"),
                          ev("2", "completed", "pay", "a", "09:30:00", ing="09:31:00")])
    assert duration(e) == 1800.0


def test_out_of_order_completion_then_late_start(pp):
    scope, skeleton, graph = pp
    runtime = operationalise(scope, skeleton, BINDING, [
        ev("1", "completed", "pay", "a", "10:30:00", ing="10:30:05"),
        ev("2", "started", "pay", "a", "10:00:00", ing="11:00:00")])
    (early,) = interpret_at(runtime, skeleton, graph, "2026-10-30T10:45:00Z")[0][
        "process_executions"]
    assert status(early) == "unresolved" and early["evidence_known_after_as_of"] == [f"{SRC}:2"]
    (later,) = interpret_at(runtime, skeleton, graph, "2026-10-30T11:30:00Z")[0][
        "process_executions"]
    assert status(later) == "complete" and duration(later) == 1800.0


def test_late_conflict_updates_later_assessment_and_earlier_replays(pp):
    scope, skeleton, graph = pp
    runtime = operationalise(scope, skeleton, BINDING, [
        ev("1", "started", "pay", "a", "12:00:00"), ev("2", "completed", "pay", "a", "12:50:00"),
        ev("3", "completed", "pay", "a", "13:10:00", ing="14:00:00")])
    before = interpret_at(runtime, skeleton, graph, "2026-10-30T13:30:00Z")
    after = interpret_at(runtime, skeleton, graph, "2026-10-30T14:30:00Z")
    assert status(before[0]["process_executions"][0]) == "complete"
    assert status(after[0]["process_executions"][0]) == "disputed"
    replay = interpret_at(runtime, skeleton, graph, "2026-10-30T13:30:00Z")
    assert replay[0]["process_executions"] == before[0]["process_executions"]


def test_observation_not_yet_effective_is_excluded(pp):
    # Reported in advance: known only from its event time.
    _, executions, _ = run(pp, [ev("1", "started", "pay", "a", "20:00:00", ing="09:00:00")],
                           as_of="2026-10-30T12:00:00Z")
    assert executions == []


def test_results_do_not_depend_on_arrival_order(pp, policy):
    events = [ev("1", "started", "pay", "a", "09:00:00"),
              ev("2", "completed", "pay", "a", "09:10:00"),
              ev("2", "completed", "pay", "a", "09:20:00"),
              ev("3", "started", "validate", "a", "09:00:00"),
              ev("4", "completed", "validate", "a", "09:40:00")]
    results = set()
    for order in itertools.permutations(events):
        _, executions, result = run(pp, list(order), policy=policy)
        results.add(json.dumps([executions, [r.__dict__ for r in result["records"]]],
                               sort_keys=True))
    assert len(results) == 1


# --- Performance interpretation ---------------------------------------------------------

def test_dispatch_selects_the_declared_interpreter(pp, policy):
    _, _, result = run(pp, [], policy=policy)
    assert (result["status"], result["interpreter"]) == (COMPLETED, "process_performance")
    scope, skeleton, graph = pp
    other = {**skeleton, "behavior": {**skeleton["behavior"], "interpreter": "unknown"}}
    assert dispatch(other, graph, {"process_executions": [], "performance_policy": None},
                    LATE)["status"] == UNKNOWN_INTERPRETER


def _summaries(result):
    return {r.process_ea_id: r for r in result["records"] if r.record_type == "process_summary"}


def _findings(result):
    return {r.execution_key["process_execution_id"]: r for r in result["records"]
            if r.record_type == "execution_finding"}


def test_threshold_comparison_is_strict(pp, policy):
    # Investigate threshold: 3600 s (policy default).
    _, _, result = run(pp, [ev("1", "started", "investigate", "below", "09:00:00"),
                            ev("2", "completed", "investigate", "below", "09:59:59"),
                            ev("3", "started", "investigate", "equal", "09:00:00"),
                            ev("4", "completed", "investigate", "equal", "10:00:00"),
                            ev("5", "started", "investigate", "above", "09:00:00"),
                            ev("6", "completed", "investigate", "above", "10:00:01")],
                       policy=policy)
    findings = _findings(result)
    assert {k: (f.duration_seconds, f.exceeds_threshold, f.type) for k, f in findings.items()} == {
        "below": (3599.0, False, "within_threshold"),
        "equal": (3600.0, False, "within_threshold"),
        "above": (3601.0, True, "prolonged_execution")}
    assert all(f.threshold["threshold_seconds"] == 3600.0 and f.threshold["source"] == "default"
               for f in findings.values())


def test_aggregates_use_complete_executions_only(pp, policy):
    _, _, result = run(pp, [
        ev("1", "started", "investigate", "a", "09:00:00"),
        ev("2", "completed", "investigate", "a", "09:45:00"),      # 2700
        ev("3", "started", "investigate", "b", "10:00:00"),
        ev("4", "completed", "investigate", "b", "11:00:00"),      # 3600, at threshold
        ev("5", "started", "investigate", "c", "11:00:00"),
        ev("6", "completed", "investigate", "c", "12:30:00"),      # 5400, exceeds
        ev("7", "started", "investigate", "running", "16:00:00"),
        ev("8", "completed", "investigate", "orphan", "16:00:00"),
        ev("9", "started", "investigate", "disputed", "09:00:00"),
        ev("10", "started", "investigate", "disputed", "09:01:00"),
        ev("11", "completed", "investigate", "disputed", "18:00:00")], policy=policy)
    s = _summaries(result)[INVESTIGATE]
    assert s.executions == {"known": 6, "complete": 3, "running_or_incomplete": 1,
                            "unresolved": 1, "inconsistent": 0, "disputed": 1}
    assert s.duration["mean_seconds"] == 3900.0
    assert (s.exceedance["count"], s.exceedance["denominator"],
            s.exceedance["proportion_fraction"]) == (1, 3, "1/3")
    excluded = {x["execution_id"].rsplit("/", 1)[1]: x["lifecycle_status"]
                for x in s.excluded_executions}
    assert excluded == {"running": "incomplete", "orphan": "unresolved", "disputed": "disputed"}
    assert not {"running", "orphan", "disputed"} & {
        i.rsplit("/", 1)[1] for i in s.duration["contributing_execution_ids"]}


def test_no_completed_executions_reports_insufficient_data(pp, policy):
    _, _, result = run(pp, [ev("1", "started", "pay", "a", "09:00:00")], policy=policy)
    summaries = _summaries(result)
    for ea in (PAY, NOTIFY):
        s = summaries[ea]
        assert s.duration["status"] == "insufficient_data" and s.duration["mean_seconds"] is None
        assert s.exceedance["proportion"] is None and s.exceedance["count"] is None
    assert summaries[NOTIFY].evidence_coverage["status"] == "no_observed_executions"
    assert summaries[PAY].evidence_coverage["status"] == "observed"


def test_missing_policy_or_threshold_is_unavailable(pp):
    events = [ev("1", "started", "pay", "a", "09:00:00"),
              ev("2", "completed", "pay", "a", "09:10:00")]
    _, _, result = run(pp, events, policy=None)
    (finding,) = _findings(result).values()
    assert finding.type == "threshold_unavailable" and finding.exceeds_threshold is None
    assert _summaries(result)[PAY].exceedance["status"] == "unavailable"
    assert _summaries(result)[PAY].duration["mean_seconds"] == 600.0
    partial = parse_policy({"id": "p", "version": "1", "unit": "seconds",
                            "comparison": "strictly_greater_than",
                            "purpose_profile": {"id": "process_performance", "version": "1.0"},
                            "process_thresholds": [{"ea_id": VALIDATE, "threshold_seconds": 60}]})
    _, _, result = run(pp, events, policy=partial)
    assert _summaries(result)[PAY].threshold["status"] == "unavailable"
    assert _summaries(result)[VALIDATE].threshold["threshold_seconds"] == 60.0


def test_process_specific_threshold_takes_precedence(policy):
    assert policy.threshold_for(VALIDATE) == (1800.0, "process_specific")
    assert policy.threshold_for(INVESTIGATE) == (3600.0, "default")
    assert policy.fingerprint and policy.file_sha256 == sha256_of(POLICY)


@pytest.mark.parametrize("change", [
    {"default_threshold_seconds": -1}, {"default_threshold_seconds": "60"},
    {"default_threshold_seconds": True}, {"default_threshold_seconds": float("inf")},
    {"unit": "minutes"}, {"comparison": "greater_than_or_equal"},
    {"process_thresholds": [{"ea_id": PAY, "threshold_seconds": 1},
                            {"ea_id": PAY, "threshold_seconds": 2}]},
])
def test_invalid_policies_are_rejected(change):
    raw = {**yaml.safe_load(POLICY.read_text()), **change}
    with pytest.raises(PolicyValidationError):
        parse_policy(raw)


def test_policy_must_apply_to_the_dto(pp):
    _, skeleton, _ = pp
    raw = yaml.safe_load(POLICY.read_text())
    with pytest.raises(PolicyValidationError, match="no ProcessExecution requirement"):
        check_policy_applies(parse_policy({**raw, "process_thresholds": [
            {"ea_id": HANDLE_CLAIM, "threshold_seconds": 60}]}), skeleton)
    with pytest.raises(PolicyValidationError, match="applies to"):
        check_policy_applies(parse_policy({**raw, "purpose_profile": {
            "id": "service_exposure", "version": "1.1"}}), skeleton)


def test_executions_of_another_construction_are_refused(pp, policy):
    scope, skeleton, graph = pp
    _, executions, _ = run(pp, [ev("1", "started", "pay", "a", "09:00:00")])
    changed = copy.deepcopy(skeleton)
    changed["construction_id"] = "another"
    with pytest.raises(InterpretationError, match="another DTO construction"):
        interpret_performance(changed, graph, executions, policy, LATE)


def test_findings_reference_the_supporting_evidence(pp, policy):
    runtime, executions, result = run(pp, [ev("s", "started", "validate", "a", "09:00:00"),
                                           ev("c", "completed", "validate", "a", "09:40:00")],
                                      policy=policy)
    (finding,) = _findings(result).values()
    records = {r.id: r for r in runtime.store}
    (start,) = finding.supporting_evidence["started_at"]
    (completion,) = finding.supporting_evidence["completed_at"]
    assert records[start].event_type == "process_started"
    assert records[completion].event_type == "process_completed"
    assert {records[start].execution_id, records[completion].execution_id} == {
        finding.execution_id}
    assert records[start].ea_id == finding.process_ea_id == VALIDATE
    assert (finding.duration_seconds, finding.threshold["threshold_seconds"],
            finding.exceeds_threshold) == (2400.0, 1800.0, True)
    assert finding.execution_fingerprint == content_fingerprint(executions[0])
    assert finding.id in _summaries(result)[VALIDATE].contributing_finding_ids


# --- Shared orchestration -----------------------------------------------------------------

def test_runtime_is_chosen_by_operational_entity_type(pp):
    _, skeleton, _ = pp
    assert runtime_class(skeleton) is ProcessExecutionRuntime
    se = json.loads((EXP05 / "service-exposure-dto-skeleton.json").read_text())
    assert runtime_class(se) is ServiceInstanceRuntime
    other = {**skeleton, "operational_requirements": [
        {**r, "type": "CaseExecution"} for r in skeleton["operational_requirements"]]}
    with pytest.raises(UnsupportedRuntimeError):
        runtime_class(other)


# --- Operationalisation assessment ----------------------------------------------------------

def _gaps(assessment):
    return {g["requirement"]["id"]: g["assessment"] for g in
            assessment["information_gap_assessments"]}


def _assess(pp, events, as_of=LATE):
    scope, skeleton, graph = pp
    runtime = operationalise(scope, skeleton, BINDING, events)
    representation, _ = interpret_at(runtime, skeleton, graph, as_of)
    return assess_operationalisation(skeleton, runtime, representation, as_of)


def test_assessment_does_not_modify_the_skeleton(pp):
    _, skeleton, _ = pp
    before = copy.deepcopy(skeleton)
    assessment = _assess(pp, [ev("1", "started", "pay", "a", "09:00:00")])
    assert skeleton == before and assessment["skeleton_unchanged"]
    assert set(assessment["skeleton_gap_statuses"].values()) == {"unresolved"}


def test_valid_binding_without_evidence_is_not_satisfied(pp):
    assert set(_gaps(_assess(pp, [])).values()) == {"configured_validated_no_evidence_observed"}


def test_start_evidence_does_not_satisfy_completion_or_correlation(pp):
    gaps = _gaps(_assess(pp, [ev("1", "started", "pay", "a", "09:00:00")]))
    assert gaps == {
        "GAP01": "supported_by_observed_evidence",              # Pay identity
        "GAP02": "configured_validated_no_evidence_observed",
        "GAP03": "configured_validated_no_evidence_observed",
        "GAP04": "configured_validated_no_evidence_observed",
        "GAP05": "configured_validated_no_evidence_observed",
        "GAP06": "supported_by_observed_evidence",              # source
        "GAP07": "supported_by_observed_evidence",              # start semantics
        "GAP08": "configured_validated_no_evidence_observed",   # completion semantics
        "GAP09": "evidence_insufficient",                       # nothing correlated
    }


def test_successful_and_conflicting_correlation(pp):
    ok = _gaps(_assess(pp, [ev("1", "started", "pay", "a", "09:00:00"),
                            ev("2", "completed", "pay", "a", "09:10:00")]))
    assert ok["GAP09"] == "supported_by_observed_evidence"
    bad = _gaps(_assess(pp, [ev("1", "started", "pay", "a", "09:00:00"),
                             ev("2", "completed", "pay", "a", "09:10:00"),
                             ev("3", "completed", "pay", "a", "09:20:00")]))
    assert bad["GAP09"] == "evidence_conflicting"
    assert bad["GAP08"] == "evidence_conflicting"
    assert bad["GAP07"] == "supported_by_observed_evidence"


def test_derived_attribute_rule_is_distinguished_from_values(pp):
    assessment = _assess(pp, [ev("1", "started", "pay", "a", "09:00:00")])
    coverage = {c["requirement"]["operational_requirement"]["ea_reference"]["concept_id"]: c
                for c in assessment["operational_requirement_coverage"]}
    pay = coverage[PAY]["evidence"]["derived_attributes"]
    assert pay["duration_seconds"]["rule_available"] is True
    assert pay["duration_seconds"]["values_established"] == 0
    assert pay["execution_status"]["values_established"] == 1
    assert coverage[NOTIFY]["assessment"] == "configured_validated_no_evidence_observed"


def test_without_or_with_invalid_binding_requirements_stay_unresolved(pp):
    _, skeleton, _ = pp
    none = assess_operationalisation(skeleton, None, None, LATE)
    assert set(_gaps(none).values()) == {"unresolved_not_configured"}
    invalid = assess_operationalisation(skeleton, None, None, LATE, binding_error="refused",
                                        binding_reference={"binding_id": "b"})
    assert set(_gaps(invalid).values()) == {"unresolved_binding_not_validated"}
    assert all(g["requirement_unresolved"] for g in invalid["information_gap_assessments"])


def test_service_exposure_assessment_uses_the_same_representation():
    scope, skeleton, graph = load_construction(EXP05 / "service-exposure-selected-scope.json",
                                               EXP05 / "service-exposure-dto-skeleton.json")
    events = [json.loads(l) for l in
              (ROOT / "synthetic-logs/test-01-single-degradation.jsonl").read_text().splitlines()]
    as_of = "2026-10-30T11:01:00Z"
    runtime = operationalise(scope, skeleton, ROOT / "bindings/service-monitor.yml", events)
    representation, result = interpret_at(runtime, skeleton, graph, as_of)
    assert result["status"] == COMPLETED
    assessment = assess_operationalisation(skeleton, runtime, representation, as_of)
    assert _gaps(assessment) == {g: "supported_by_observed_evidence"
                                 for g in ("GAP01", "GAP02", "GAP03")}
    before = assess_operationalisation(skeleton, runtime, representation,
                                       "2026-10-30T10:00:00Z")
    assert set(_gaps(before).values()) == {"configured_validated_no_evidence_observed"}


# --- Experiment ------------------------------------------------------------------------

def test_exp06_is_reproducible(tmp_path):
    process = subprocess.run(
        [sys.executable, "run_process_performance_experiment.py",
         "experiments/exp-06-process-performance-operationalisation.yml",
         "--output-dir", str(tmp_path)], cwd=ROOT, capture_output=True, text=True)
    assert process.returncode == 0, process.stderr
    assert "58/58 expected outcome(s) met" in process.stdout
    committed = sorted(p.name for p in EXP06.iterdir())
    assert sorted(p.name for p in tmp_path.iterdir()) == committed
    for name in committed:
        if name != "experiment-manifest.json":
            assert (tmp_path / name).read_bytes() == (EXP06 / name).read_bytes(), name
    # The manifest's git state legitimately depends on when it is run; the source
    # fingerprints identify the evaluated implementation and must match.
    new = json.loads((tmp_path / "experiment-manifest.json").read_text())
    old = json.loads((EXP06 / "experiment-manifest.json").read_text())

    # exp-06 stays committed as the Checkpoint 6B record. Checkpoint 6C added input
    # safeguards to the interpreter and an identity classification helper to the
    # lifecycle module; every output is unchanged, and the only manifest difference is
    # the recorded fingerprint of exactly these files, which must match their sources.
    changed_in_6c = {"interpreters/process_performance.py", "runtime/lifecycle.py"}

    def stable(m):
        impl = {k: v for k, v in m["construction_implementation"].items()
                if k not in ("git_commit", "construction_sources_modified_since_commit")}
        groups = {g: {p: ({**r, "sha256": None} if p in changed_in_6c else r)
                      for p, r in files.items()} for g, files in m["reuse"]["groups"].items()}
        return {**m, "construction_implementation": impl, "reuse": {**m["reuse"],
                                                                     "groups": groups}}
    assert stable(new) == stable(old)
    differing = sorted(p for g, files in new["reuse"]["groups"].items() for p, r in files.items()
                       if r["sha256"] != old["reuse"]["groups"][g][p]["sha256"])
    assert set(differing) <= changed_in_6c
    for g, files in new["reuse"]["groups"].items():
        for p, r in files.items():
            assert r["sha256"] == sha256_of(ROOT / p), p
    for path, digest in old["construction_implementation"]["source_sha256"].items():
        assert sha256_of(ROOT / path) == digest, path
