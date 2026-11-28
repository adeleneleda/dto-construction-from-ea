"""Record which repository source files execute functions when one purpose is constructed, operationalised, interpreted and assessed (Checkpoint 6C).

Used as invocation evidence for the reuse assessment: a component counts as
used by a purpose only if code in its files actually runs on that purpose's
path, not because it has a similar name or responsibility. Module-level code
executed on import is not counted, only function calls.

Usage (prints a JSON list of repository-relative paths):
    python -m evaluation.invocation_probe service-exposure
    python -m evaluation.invocation_probe process-performance
"""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDED = ("evaluation/", "tests/", ".venv/")

PURPOSES = {
    "service-exposure": {
        "construction": {"purpose_profile": "purpose_profiles/service_exposure.yml",
                         "traversal_rules": "traversal-rules.yml",
                         "anchor": {"id": "id-46909"}},
        "binding": "bindings/service-monitor.yml",
        "events": "synthetic-logs/test-01-single-degradation.jsonl",
        "as_of": "2026-10-30T11:01:00Z",
        "policy": None,
    },
    "process-performance": {
        "construction": {"purpose_profile": "purpose_profiles/process_performance.yml",
                         "traversal_rules": "traversal-rules-process-performance.yml",
                         "anchor": {"id": "id-46608"}},
        "binding": "bindings/process-lifecycle.yml",
        "events": "synthetic-logs/process-lifecycle-main.jsonl",
        "as_of": "2026-10-30T18:00:00Z",
        "policy": "performance_policies/process-performance-thresholds.yml",
    },
}


def probe(purpose):
    from experiments.conditions import construct_condition
    from ingest_events import read_events
    from interpreters.performance_policy import load_policy
    from runtime.operationalisation import assess_operationalisation
    from runtime.orchestration import interpret_at, load_construction, operationalise

    p = PURPOSES[purpose]
    # Reading the JSONL fixture (ingest_events.read_events, shared by every runner)
    # happens before profiling: it is input loading, not the operational path.
    events = read_events(p["events"])
    called = set()

    def profiler(frame, event, arg):
        if event == "call" and frame.f_code.co_name != "<module>":
            called.add(frame.f_code.co_filename)

    with tempfile.TemporaryDirectory() as tmp:
        sys.setprofile(profiler)
        try:
            construct_condition("ArchiSurance.archimate", p["construction"], tmp, purpose)
            scope, skeleton, graph = load_construction(Path(tmp) / f"{purpose}-selected-scope.json",
                                                       Path(tmp) / f"{purpose}-dto-skeleton.json")
            policy = load_policy(p["policy"]) if p["policy"] else None
            runtime = operationalise(scope, skeleton, p["binding"], events)
            representation, run = interpret_at(runtime, skeleton, graph, p["as_of"], policy)
            assess_operationalisation(skeleton, runtime, representation, p["as_of"])
        finally:
            sys.setprofile(None)
    if run["status"] != "completed":
        raise SystemExit(f"{purpose}: interpretation {run['status']}")
    files = set()
    for name in called:
        if name.startswith("<"):        # frozen or generated code, not a repository file
            continue
        try:
            rel = Path(name).resolve().relative_to(ROOT).as_posix()
        except ValueError:
            continue
        if not rel.startswith(EXCLUDED):
            files.add(rel)
    return sorted(files)


if __name__ == "__main__":
    print(json.dumps(probe(sys.argv[1])))
