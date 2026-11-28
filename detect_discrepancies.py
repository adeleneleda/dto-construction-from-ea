"""Register service invocation observations and interpret them for potential architectural discrepancies.

Reads the invocation events, the observation binding, the feedback
configuration (with its semantic rule), the DTO's selected scope and
skeleton, and the complete EA model the DTO was constructed from. Writes
the accepted and rejected observations and the dependency conformance
interpretations. Nothing it reads is modified.

Usage:
    python detect_discrepancies.py
    python detect_discrepancies.py synthetic-logs/service-invocation.jsonl \\
        --binding bindings/process-tracing.yml \\
        --feedback purpose_profiles/service_exposure.feedback.yml \\
        --scope output/selected-scope.json --skeleton output/dto-skeleton-v1.1.json \\
        --model ArchiSurance.archimate --as-of 2026-10-30T11:01:00Z
"""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from feedback.config import DEFAULT_FEEDBACK, load_feedback_config
from ingest_events import read_events
from interpreters.dependency_conformance import (
    interpret_dependencies,
    interpretation_report,
    load_resolution_context,
)
from runtime.evidence import EvidenceStore, parse_timestamp
from runtime.invocation import (
    DEFAULT_INVOCATION_BINDING,
    InvocationValidator,
    load_observation_binding,
    register_all,
)
from selection.scope_file import DEFAULT_SCOPE

DEFAULT_EVENTS = "synthetic-logs/service-invocation.jsonl"
# output/dto-skeleton.json predates purpose profile v1.1, which the feedback
# configuration applies to.
DEFAULT_SKELETON = "output/dto-skeleton-v1.1.json"
DEFAULT_MODEL = "ArchiSurance.archimate"
DEFAULT_OUTPUT = "output/dependency-interpretations.json"


def evidence_report(binding, events_name, store, rejected, outcomes):
    """The accepted, duplicate, conflicting and rejected observations."""
    return {
        "binding_id": binding.id,
        "observation_type": binding.observation_type,
        "events": events_name,
        "accepted": [asdict(record) for record in store],
        "registration": outcomes,
        "conflicts": [{"id": c["incoming"].id, "stored_event": c["stored"].raw_event,
                       "incoming_event": c["incoming"].raw_event} for c in store.conflicts],
        "rejected": rejected,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("events", nargs="?", default=DEFAULT_EVENTS,
                        help=f"JSON Lines invocation events (default: {DEFAULT_EVENTS})")
    parser.add_argument("--binding", default=DEFAULT_INVOCATION_BINDING,
                        help="observation binding YAML (default: bindings/process-tracing.yml)")
    parser.add_argument("--feedback", default=DEFAULT_FEEDBACK,
                        help="feedback configuration YAML "
                             "(default: purpose_profiles/service_exposure.feedback.yml)")
    parser.add_argument("--scope", default=DEFAULT_SCOPE,
                        help=f"selected-scope JSON (default: {DEFAULT_SCOPE})")
    parser.add_argument("--skeleton", default=DEFAULT_SKELETON,
                        help=f"DTO skeleton JSON (default: {DEFAULT_SKELETON})")
    parser.add_argument("--model", default=DEFAULT_MODEL,
                        help="complete EA model the DTO was constructed from "
                             f"(default: {DEFAULT_MODEL}); its sha256 must match the scope's")
    parser.add_argument("--as-of",
                        help="interpret what was known by this time "
                             "(default: the latest ingestion time of the accepted observations)")
    parser.add_argument("--output", default=DEFAULT_OUTPUT,
                        help=f"where to write the result (default: {DEFAULT_OUTPUT})")
    args = parser.parse_args()

    feedback = load_feedback_config(args.feedback)
    binding = load_observation_binding(args.binding)
    scope = json.loads(Path(args.scope).read_text(encoding="utf-8"))
    skeleton = json.loads(Path(args.skeleton).read_text(encoding="utf-8"))
    try:
        validator = InvocationValidator(binding, feedback, scope, skeleton)
        context = load_resolution_context(args.model, scope, skeleton)
    except ValueError as e:
        parser.exit(1, f"error: {e}\n")

    store = EvidenceStore()
    rejected, outcomes = register_all(read_events(args.events), validator, store)
    for item in outcomes:
        print(f"{item['outcome']}: {item['evidence_id']}")
    for item in rejected:
        print(f"rejected ({item['rejection']}): {item['error']}")
    if not len(store):
        parser.exit(1, "error: no accepted observations to interpret\n")

    as_of = args.as_of or max((r.ingestion_time for r in store), key=parse_timestamp)
    interpretations = interpret_dependencies(store.versions(), binding, feedback, scope, skeleton,
                                             context, as_of)
    for i in interpretations:
        print(f"{i.classification}: {i.id} ({len(i.supporting_evidence_ids)} supporting)")

    result = {
        "observations": evidence_report(binding, Path(args.events).name, store, rejected, outcomes),
        "dependency_interpretations": interpretation_report(
            interpretations, feedback, skeleton, context, as_of, Path(args.events).name),
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"Wrote {len(store)} accepted and {len(rejected)} rejected observation(s), "
          f"{len(interpretations)} interpretation(s) to {args.output}")


if __name__ == "__main__":
    main()
