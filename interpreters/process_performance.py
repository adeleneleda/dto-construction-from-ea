"""Process performance interpreter: which constituent processes exhibit prolonged execution durations (Checkpoint 6B).

Reads ProcessExecution representations (runtime.process_execution) of one
process_performance DTO at an as_of, and an explicitly configured
performance policy (interpreters.performance_policy). Produces:

  execution findings  one per execution with a complete lifecycle: its
                      duration, the applicable threshold and whether the
                      duration strictly exceeds it, with the supporting
                      start and completion evidence
  process summaries   one per BusinessProcess with a ProcessExecution
                      requirement in the skeleton, whether or not any
                      execution was observed

Only complete lifecycles are completed-duration observations; they are the
denominator of the mean duration and of the exceedance proportion. Running,
unresolved, inconsistent and disputed executions are counted and listed with
their reason, never included in duration statistics. When no execution is
eligible, the mean and the proportion are 'insufficient_data', never zero.
When no threshold applies, threshold assessment is 'unavailable'. No
observed execution means no evidence, not evidence that none occurred.

Input safeguards (Checkpoint 6C): executions established at another as_of
are rejected; identical repeated execution records count once and
conflicting records under one execution identity are rejected (see _check).

Out of scope: causes of delays, forecasting, simulation, sequence or
conformance checking, case-level correlation and anomaly detection.
"""

from dataclasses import dataclass, field

from fingerprint import content_fingerprint
from interpreters.performance_policy import STRICTLY_GREATER_THAN, UNAVAILABLE, check_policy_applies
from runtime.evidence import parse_timestamp
from runtime.process_execution import (
    COMPLETE, COMPLETED_AT, DISPUTED_LIFECYCLE, INCOMPLETE, INCONSISTENT, OPERATIONAL_TYPE,
    STARTED_AT, UNRESOLVED, execution_fingerprint,
)

INTERPRETER = "process_performance"
INTERPRETER_VERSION = "1.0"
WITHIN_THRESHOLD, THRESHOLD_UNAVAILABLE = "within_threshold", "threshold_unavailable"
AVAILABLE, INSUFFICIENT_DATA = "available", "insufficient_data"
OBSERVED, NO_OBSERVED_EXECUTIONS = "observed", "no_observed_executions"


class InterpretationError(ValueError):
    """The interpreter cannot be applied to these inputs."""


@dataclass
class ExecutionPerformanceFinding:
    id: str
    record_type: str                     # 'execution_finding'
    interpreter: str
    interpreter_version: str
    type: str                            # the behavior's interpretation, WITHIN_THRESHOLD or THRESHOLD_UNAVAILABLE
    execution_id: str
    execution_key: dict
    execution_fingerprint: str
    process_ea_id: str
    process_name: str
    operational_requirement: dict
    duration_seconds: float
    unit: str
    threshold: dict                      # seconds, source and policy reference, or unavailable
    comparison: str
    exceeds_threshold: bool | None       # None when no threshold applies
    supporting_evidence: dict            # started_at / completed_at -> evidence ids
    derivation: dict
    construction: dict
    as_of: str
    limitations: list = field(default_factory=list)


@dataclass
class ProcessPerformanceSummary:
    id: str
    record_type: str                     # 'process_summary'
    interpreter: str
    interpreter_version: str
    process_ea_id: str
    process_name: str
    operational_requirement: dict
    executions: dict                     # counts by lifecycle assessment
    known_execution_ids: list
    duration: dict                       # mean over complete executions, or insufficient data
    threshold: dict
    exceedance: dict
    contributing_finding_ids: list
    excluded_executions: list            # [{execution_id, lifecycle_status, reason}]
    evidence_coverage: dict
    construction: dict
    as_of: str
    limitations: list = field(default_factory=list)


def _with_id(prefix, record):
    return {"id": f"{prefix}:{content_fingerprint(record)[:16]}", **record}


def _threshold(policy, ea_id):
    if policy is None:
        return {"status": UNAVAILABLE, "threshold_seconds": None, "source": None,
                "reason": "No performance policy was supplied; no default is assumed."}
    seconds, source = policy.threshold_for(ea_id)
    if seconds is None:
        return {"status": UNAVAILABLE, "threshold_seconds": None, "source": None,
                "reason": f"Policy {policy.id} configures no threshold for this process and "
                          "no default; no default is assumed.", **policy.reference()}
    return {"status": AVAILABLE, "threshold_seconds": seconds, "source": source,
            **policy.reference()}


def _check(skeleton, executions, policy, as_of):
    """The checked inputs: (requirements, skeleton fingerprint, executions,
    identical duplicates collapsed).

    Interpretation-time consistency (Checkpoint 6C): every execution must have
    been established at the requested as_of (the same instant). A
    representation established at a later time may hold evidence that was not
    yet known at an earlier as_of (e.g. a completion), so it is rejected rather
    than reinterpreted or filtered; re-establish the executions at as_of
    instead.

    Execution identity (Checkpoint 6C): each execution contributes at most
    once. Records repeated with identical content collapse to one; two
    different records under the same execution identity are rejected as
    inconsistent. This concerns runtime records supplied directly to the
    interpreter; duplicate operational observations are already handled by
    evidence registration (runtime.evidence.EvidenceStore)."""
    behavior = skeleton.get("behavior") or {}
    if behavior.get("interpreter") != INTERPRETER:
        raise InterpretationError(
            f"Behavior names interpreter '{behavior.get('interpreter')}', not '{INTERPRETER}'")
    fingerprint = content_fingerprint(skeleton)
    requirements = {r["ea_reference"]["concept_id"]: r
                    for r in skeleton.get("operational_requirements", [])
                    if r["type"] == OPERATIONAL_TYPE}
    if not requirements:
        raise InterpretationError(f"The skeleton declares no {OPERATIONAL_TYPE} requirement")
    as_of_dt = parse_timestamp(as_of)
    unique, seen = [], {}
    for e in executions:
        if e["construction"]["skeleton_fingerprint"] != fingerprint:
            raise InterpretationError(f"{e['id']} was established for another DTO construction")
        if e["ea_reference"]["concept_id"] not in requirements:
            raise InterpretationError(
                f"{e['id']} corresponds to {e['ea_reference']['concept_id']}, which has no "
                f"{OPERATIONAL_TYPE} requirement")
        if parse_timestamp(e["as_of"]) != as_of_dt:
            raise InterpretationError(
                f"{e['id']} was established at {e['as_of']}, not at the requested as_of {as_of}; "
                "a representation from another assessment time is not reinterpreted")
        content = execution_fingerprint(e)
        if e["id"] in seen:
            if seen[e["id"]] != content:
                raise InterpretationError(
                    f"Inconsistent records for execution {e['id']}: two different "
                    "representations under the same execution identity")
            continue
        seen[e["id"]] = content
        unique.append(e)
    if policy is not None:
        check_policy_applies(policy, skeleton)
    return requirements, fingerprint, unique


def interpret_performance(skeleton, graph, executions, policy, as_of):
    """(findings, summaries) for executions established at as_of."""
    requirements, fingerprint, executions = _check(skeleton, executions, policy, as_of)
    behavior = skeleton["behavior"]
    construction = {"construction_id": skeleton.get("construction_id"),
                    "skeleton_fingerprint": fingerprint}
    limitations = list(behavior.get("limitations", []))

    def name(ea_id):
        return graph.get_element(ea_id).name

    findings = []
    for e in executions:
        if e["lifecycle_assessment"]["status"] != COMPLETE:
            continue
        ea_id = e["ea_reference"]["concept_id"]
        duration = e["derived_attributes"]["duration_seconds"]["value"]
        threshold = _threshold(policy, ea_id)
        exceeds = None if threshold["status"] == UNAVAILABLE else \
            duration > threshold["threshold_seconds"]
        kind = (THRESHOLD_UNAVAILABLE if exceeds is None
                else behavior["interpretation"] if exceeds else WITHIN_THRESHOLD)
        record = {
            "record_type": "execution_finding", "interpreter": INTERPRETER,
            "interpreter_version": INTERPRETER_VERSION, "type": kind,
            "execution_id": e["id"], "execution_key": e["execution_key"],
            "execution_fingerprint": execution_fingerprint(e),
            "process_ea_id": ea_id, "process_name": name(ea_id),
            "operational_requirement": e["operational_requirement"],
            "duration_seconds": duration, "unit": "seconds", "threshold": threshold,
            "comparison": STRICTLY_GREATER_THAN, "exceeds_threshold": exceeds,
            "supporting_evidence": {
                STARTED_AT: e["observed_attributes"][STARTED_AT]["evidence_ids"],
                COMPLETED_AT: e["observed_attributes"][COMPLETED_AT]["evidence_ids"]},
            "derivation": {k: e["derived_attributes"]["duration_seconds"][k]
                           for k in ("rule", "derived_from", "unit")},
            "construction": construction, "as_of": as_of, "limitations": limitations,
        }
        findings.append(ExecutionPerformanceFinding(**_with_id("finding", record)))

    summaries = []
    for ea_id in sorted(requirements):
        mine = [e for e in executions if e["ea_reference"]["concept_id"] == ea_id]
        by_status = {s: [e for e in mine if e["lifecycle_assessment"]["status"] == s]
                     for s in (COMPLETE, INCOMPLETE, UNRESOLVED, INCONSISTENT, DISPUTED_LIFECYCLE)}
        eligible = [f for f in findings if f.process_ea_id == ea_id]
        threshold = _threshold(policy, ea_id)
        if eligible:
            durations = [f.duration_seconds for f in eligible]
            duration = {"status": AVAILABLE, "eligible_executions": len(eligible),
                        "mean_seconds": sum(durations) / len(durations),
                        "min_seconds": min(durations), "max_seconds": max(durations),
                        "contributing_execution_ids": [f.execution_id for f in eligible]}
        else:
            duration = {"status": INSUFFICIENT_DATA, "eligible_executions": 0,
                        "mean_seconds": None, "min_seconds": None, "max_seconds": None,
                        "contributing_execution_ids": [],
                        "reason": "No execution with a complete lifecycle is known at as_of."}
        if not eligible:
            exceedance = {"status": INSUFFICIENT_DATA, "count": None, "denominator": 0,
                          "proportion": None, "exceeding_execution_ids": [],
                          "reason": "No completed-duration observation to assess."}
        elif threshold["status"] == UNAVAILABLE:
            exceedance = {"status": UNAVAILABLE, "count": None, "denominator": len(eligible),
                          "proportion": None, "exceeding_execution_ids": [],
                          "reason": threshold["reason"]}
        else:
            over = [f for f in eligible if f.exceeds_threshold]
            exceedance = {"status": AVAILABLE, "count": len(over), "denominator": len(eligible),
                          "proportion": len(over) / len(eligible),
                          "proportion_fraction": f"{len(over)}/{len(eligible)}",
                          "exceeding_execution_ids": [f.execution_id for f in over]}
        observations = sorted({i for e in mine for i in e["evidence_ids"]})
        record = {
            "record_type": "process_summary", "interpreter": INTERPRETER,
            "interpreter_version": INTERPRETER_VERSION,
            "process_ea_id": ea_id, "process_name": name(ea_id),
            "operational_requirement": {"type": OPERATIONAL_TYPE,
                                        "applies_via": requirements[ea_id].get("applies_via")},
            "executions": {"known": len(mine), "complete": len(by_status[COMPLETE]),
                           "running_or_incomplete": len(by_status[INCOMPLETE]),
                           "unresolved": len(by_status[UNRESOLVED]),
                           "inconsistent": len(by_status[INCONSISTENT]),
                           "disputed": len(by_status[DISPUTED_LIFECYCLE])},
            "known_execution_ids": [e["id"] for e in mine],
            "duration": duration, "threshold": threshold, "exceedance": exceedance,
            "contributing_finding_ids": [f.id for f in eligible],
            "excluded_executions": [
                {"execution_id": e["id"], "lifecycle_status": e["lifecycle_assessment"]["status"],
                 "reason": e["lifecycle_assessment"]["reason"]}
                for e in mine if e["lifecycle_assessment"]["status"] != COMPLETE],
            "evidence_coverage": {
                "status": OBSERVED if mine else NO_OBSERVED_EXECUTIONS,
                "accepted_observations_known": len(observations),
                "note": ("Executions were observed at as_of." if mine else
                         "No execution of this process was observed at as_of. This is an "
                         "absence of evidence, not evidence that no execution occurred.")},
            "construction": construction, "as_of": as_of, "limitations": limitations,
        }
        summaries.append(ProcessPerformanceSummary(**_with_id("summary", record)))
    return findings, summaries
