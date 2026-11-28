"""Explicit interpreter registry: resolve the analytical capability a DTO skeleton declares (Checkpoint 6A).

A skeleton declares its interpreter in behavior.interpreter. dispatch()
resolves that identifier against this registry and invokes the registered
implementation through its interface. Nothing is loaded dynamically, and no
other interpreter is ever substituted: an unknown identifier, an interpreter
that is declared but not implemented, or one of a different kind gives an
explicit result instead of interpretations.

Two kinds are kept apart:
  operational  purpose-specific interpretation of the DTO's operational state
               (service health; process performance, not yet implemented)
  feedback     corrective architectural feedback interpretation of observations
               against the EA (dependency conformance). It is listed for
               completeness but has its own inputs (evidence, binding, feedback
               configuration, resolution context) and is invoked by the
               feedback pipeline, not through operational dispatch.

Operational interface: run(skeleton, graph, runtime, as_of) -> list of
interpretation records (dataclasses), where runtime holds the operational
representation the interpreter needs (for service health: the service
instance registry and state history).
"""

from dataclasses import dataclass
from typing import Callable

from interpreters import dependency_conformance, service_health

OPERATIONAL, FEEDBACK = "operational", "feedback"
COMPLETED = "completed"
NOT_IMPLEMENTED = "not_implemented"
UNKNOWN_INTERPRETER = "unknown_interpreter"
WRONG_KIND = "not_an_operational_interpreter"


@dataclass(frozen=True)
class InterpreterEntry:
    id: str
    kind: str
    version: str | None
    run: Callable | None             # None: declared, not implemented
    description: str


def _service_health(skeleton, graph, runtime, as_of):
    records = []
    for service in runtime["service_instances"]:
        records += service_health.interpret_history(service, runtime["state_history"], graph,
                                                    skeleton["behavior"], as_of)
    return records


REGISTRY = {
    entry.id: entry for entry in (
        InterpreterEntry(service_health.INTERPRETER, OPERATIONAL,
                         service_health.INTERPRETER_VERSION, _service_health,
                         "Business processes potentially exposed to a degraded application "
                         "service."),
        InterpreterEntry("process_performance", OPERATIONAL, None, None,
                         "Durations of completed process executions compared with explicitly "
                         "configured thresholds (planned for Checkpoint 6B)."),
        InterpreterEntry(dependency_conformance.INTERPRETER, FEEDBACK,
                         dependency_conformance.INTERPRETER_VERSION, None,
                         "Observed service invocations compared with architectural "
                         "relationships (corrective feedback; invoked by the feedback "
                         "pipeline)."),
    )
}


def resolve(interpreter_id):
    """The registry entry, or None."""
    return REGISTRY.get(interpreter_id)


def dispatch(skeleton, graph, runtime, as_of):
    """Run the operational interpreter the skeleton declares.

    Returns {interpreter, status, interpreter_version, records, reason}.
    status is COMPLETED only when the declared interpreter is registered,
    operational and implemented, and it ran."""
    declared = (skeleton.get("behavior") or {}).get("interpreter")
    entry = resolve(declared)

    def result(status, reason=None, records=(), version=None):
        return {"interpreter": declared, "status": status, "interpreter_version": version,
                "records": list(records), "reason": reason}

    if entry is None:
        return result(UNKNOWN_INTERPRETER,
                      f"No interpreter '{declared}' is registered; registered: {sorted(REGISTRY)}.")
    if entry.kind != OPERATIONAL:
        return result(WRONG_KIND, f"'{declared}' is a {entry.kind} interpreter and is not run "
                                  f"through operational dispatch.")
    if entry.run is None:
        return result(NOT_IMPLEMENTED, f"The '{declared}' capability is declared but not "
                                       f"implemented; no interpretation was performed.")
    return result(COMPLETED, records=entry.run(skeleton, graph, runtime, as_of),
                  version=entry.version)
