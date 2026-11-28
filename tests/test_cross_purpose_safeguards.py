"""Tests for the Checkpoint 6C safeguards: interpretation-time consistency, duplicate
execution records at the interpreter boundary, historical replay semantics and the
identity rejection classification.

Expected values are stated by hand (durations in minutes x 60).
"""

import copy

import pytest

from interpreters.process_performance import InterpretationError, interpret_performance
from runtime.lifecycle import (
    IDENTITY_AMBIGUOUS, IDENTITY_NO_MAPPING, IDENTITY_NO_REQUIREMENT, IDENTITY_OUTSIDE_SCOPE,
    classify_identity_rejection,
)
from runtime.orchestration import interpret_at, operationalise
from tests.test_process_performance_operationalisation import (
    BINDING, INVESTIGATE, NEG_BINDING, by_exe, ev, pp, policy,  # noqa: F401 (fixtures)
)

START_ONLY_AT, LATER = "2026-10-30T11:00:00Z", "2026-10-30T12:00:00Z"
EVENTS = [ev("e1", "started", "investigate", "x-1", "10:00:00"),
          ev("e2", "completed", "investigate", "x-1", "11:30:00"),
          ev("e3", "started", "investigate", "x-2", "09:00:00"),
          ev("e4", "completed", "investigate", "x-2", "09:30:00")]


def _executions(pp, events, as_of):
    scope, skeleton, graph = pp
    runtime = operationalise(scope, skeleton, BINDING, events)
    return runtime, runtime.establish(as_of)["process_executions"]


def _summary(findings_and_summaries, ea_id=INVESTIGATE):
    return next(s for s in findings_and_summaries[1] if s.process_ea_id == ea_id)


# --- 6.1 Interpretation-time consistency ---------------------------------------------

def test_later_representation_is_not_reinterpreted_at_an_earlier_time(pp, policy):
    """Executions established at 12:00 (x-1 complete, 90 min) requested as of 11:00,
    when x-1's completion was not yet known: rejected, not reinterpreted."""
    _, skeleton, graph = pp
    _, at_noon = _executions(pp, EVENTS, LATER)
    assert by_exe(at_noon)["x-1"]["derived_attributes"]["duration_seconds"]["value"] == 5400
    with pytest.raises(InterpretationError, match="established at 2026-10-30T12:00:00Z"):
        interpret_performance(skeleton, graph, at_noon, policy, START_ONLY_AT)


def test_same_instant_in_another_notation_is_accepted(pp, policy):
    _, skeleton, graph = pp
    _, executions = _executions(pp, EVENTS, LATER)
    interpret_performance(skeleton, graph, executions, policy, "2026-10-30T13:00:00+01:00")


def test_re_established_earlier_representation_gives_the_earlier_conclusion(pp, policy):
    _, skeleton, graph = pp
    _, at_eleven = _executions(pp, EVENTS, START_ONLY_AT)
    summary = _summary(interpret_performance(skeleton, graph, at_eleven, policy, START_ONLY_AT))
    assert summary.executions["complete"] == 1 and summary.executions["running_or_incomplete"] == 1
    assert summary.duration["mean_seconds"] == 1800


# --- 6.2 Duplicate execution records ---------------------------------------------------

def test_identical_execution_records_contribute_once(pp, policy):
    _, skeleton, graph = pp
    _, executions = _executions(pp, EVENTS, LATER)
    once = interpret_performance(skeleton, graph, executions, policy, LATER)
    twice = interpret_performance(skeleton, graph, executions + copy.deepcopy(executions),
                                  policy, LATER)
    assert once == twice
    summary = _summary(twice)
    assert summary.executions["known"] == 2 and summary.exceedance["denominator"] == 2
    assert summary.duration["mean_seconds"] == (5400 + 1800) / 2
    assert len(twice[0]) == 2


def test_conflicting_records_with_one_execution_identity_are_rejected(pp, policy):
    _, skeleton, graph = pp
    _, executions = _executions(pp, EVENTS, LATER)
    forged = copy.deepcopy(executions[0])
    forged["derived_attributes"]["duration_seconds"]["value"] = 60.0
    with pytest.raises(InterpretationError, match="Inconsistent records for execution"):
        interpret_performance(skeleton, graph, executions + [forged], policy, LATER)


def test_duplicate_observations_are_handled_by_registration(pp):
    runtime, executions = _executions(pp, EVENTS + [EVENTS[1]], LATER)
    assert [o["outcome"] for o in runtime.outcomes].count("duplicate") == 1
    assert by_exe(executions)["x-1"]["observed_attributes"]["completed_at"]["evidence_ids"] == \
        [f"synthetic-process-monitor:e2"]


# --- 6.3 Historical replay -------------------------------------------------------------

def _analytical(executions, result):
    """The analytical content: everything except retrospective metadata and the
    record identifiers and fingerprints derived from it."""
    view = []
    for e in executions:
        e = {k: v for k, v in e.items() if k != "evidence_known_after_as_of"}
        view.append(e)
    records = []
    for r in result["records"]:
        d = {k: v for k, v in vars(r).items()
             if k not in ("id", "execution_fingerprint", "contributing_finding_ids")}
        records.append(d)
    return view, records


def test_later_evidence_does_not_change_historical_conclusions(pp, policy):
    """At 11:00 with only the evidence known by then, and at 11:00 replayed after the
    completion of x-1 has been registered: the same analytical conclusions. The
    retrospective metadata (evidence_known_after_as_of) and the identifiers derived
    from it legitimately differ."""
    scope, skeleton, graph = pp
    known_then = [e for e in EVENTS if e["ingestion_time"] <= START_ONLY_AT]
    then = operationalise(scope, skeleton, BINDING, known_then)
    later = operationalise(scope, skeleton, BINDING, EVENTS)
    rep_then, run_then = interpret_at(then, skeleton, graph, START_ONLY_AT, policy)
    rep_later, run_later = interpret_at(later, skeleton, graph, START_ONLY_AT, policy)
    assert _analytical(rep_then["process_executions"], run_then) == \
        _analytical(rep_later["process_executions"], run_later)
    x1 = by_exe(rep_later["process_executions"])["x-1"]
    assert x1["evidence_known_after_as_of"] == ["synthetic-process-monitor:e2"]
    assert by_exe(rep_then["process_executions"])["x-1"]["evidence_known_after_as_of"] == []
    assert x1["lifecycle_assessment"]["status"] == "incomplete"


# --- 6.4 Identity rejection classification --------------------------------------------

@pytest.mark.parametrize("key, expected", [
    ("archive-claim", IDENTITY_NO_MAPPING),
    ("review", IDENTITY_AMBIGUOUS),
    ("issue-new-policy", IDENTITY_OUTSIDE_SCOPE),
    ("handle-claim", IDENTITY_NO_REQUIREMENT),
])
def test_identity_rejections_are_classified(pp, key, expected):
    scope, skeleton, _ = pp
    runtime = operationalise(scope, skeleton, NEG_BINDING,
                             [ev("k", "started", key, "y-1", "10:00:00")])
    (rejection,) = runtime.rejected
    assert classify_identity_rejection(rejection) == expected


def test_invalid_observations_have_no_identity_classification(pp):
    scope, skeleton, _ = pp
    runtime = operationalise(scope, skeleton, BINDING,
                             [ev("k", "paused", "investigate", "y-1", "10:00:00")])
    (rejection,) = runtime.rejected
    assert rejection["rejection"] == "invalid" and classify_identity_rejection(rejection) is None
