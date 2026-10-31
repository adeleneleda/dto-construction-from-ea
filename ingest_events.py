"""Ingest runtime events as evidence and state assertions for the service instances a DTO skeleton requires.

Usage:
    python ingest_events.py
    python ingest_events.py --validate-only     # only check eligibility, store nothing
    python ingest_events.py synthetic-logs/service-health.jsonl \\
        --binding bindings/service-monitor.yml \\
        --scope output/selected-scope.json --skeleton output/dto-skeleton.json
"""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from runtime.binding import DEFAULT_BINDING, load_binding
from runtime.evidence import CREATED, EvidenceStore, create_evidence
from runtime.service_instance import ServiceInstanceRegistry
from runtime.state import StateHistory, create_state_assertion
from runtime.validator import BindingValidator
from selection.scope_file import DEFAULT_SCOPE

DEFAULT_EVENTS = "synthetic-logs/service-health.jsonl"
DEFAULT_SKELETON = "output/dto-skeleton.json"
DEFAULT_OUTPUT = "output/evidence.json"


def read_events(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def ingest(event, validator, registry, store, history=None):
    """Validate one event at the boundary, then record it; return
    (service instance, evidence record, store outcome). An invalid event
    raises before any instance or evidence is created. New evidence also
    adds a state assertion to history, if given; duplicates and conflicts
    add none."""
    eligible = validator.validate_event(event)
    service, _ = registry.get_or_create(validator.binding, eligible.source_identity,
                                        eligible.ea_reference)
    record = create_evidence(event, service, validator.binding)
    outcome = store.add(record)
    if history is not None and outcome == CREATED:
        history.add(create_state_assertion(record, validator.binding.semantic.event_contract))
    return service, record, outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("events", nargs="?", default=DEFAULT_EVENTS,
                        help=f"JSON Lines event file (default: {DEFAULT_EVENTS})")
    parser.add_argument("--binding", default=DEFAULT_BINDING,
                        help=f"source binding YAML (default: bindings/{DEFAULT_BINDING.name})")
    parser.add_argument("--scope", default=DEFAULT_SCOPE,
                        help=f"selected-scope JSON (default: {DEFAULT_SCOPE})")
    parser.add_argument("--skeleton", default=DEFAULT_SKELETON,
                        help=f"DTO skeleton JSON (default: {DEFAULT_SKELETON})")
    parser.add_argument("--validate-only", action="store_true",
                        help="only report which events are eligible; create no instances or evidence")
    parser.add_argument("--output", default=DEFAULT_OUTPUT,
                        help=f"where to write the instances and evidence (default: {DEFAULT_OUTPUT})")
    args = parser.parse_args()

    binding = load_binding(args.binding)
    scope_data = json.loads(Path(args.scope).read_text(encoding="utf-8"))
    skeleton = json.loads(Path(args.skeleton).read_text(encoding="utf-8"))
    try:
        validator = BindingValidator(binding, scope_data, skeleton)
    except ValueError as e:
        parser.exit(1, f"error: invalid binding {binding.id}: {e}\n")

    if args.validate_only:
        rejected = 0
        for event in read_events(args.events):
            try:
                eligible = validator.validate_event(event)
            except ValueError as e:
                rejected += 1
                print(f"rejected: {e}")
                continue
            print(f"eligible: {eligible.event_id} ({eligible.source_identity}, "
                  f"{eligible.attribute}={eligible.value}) -> {eligible.ea_reference.concept_id} "
                  f"{eligible.ea_name} under binding {eligible.binding_id}")
        print(f"{rejected} rejected event(s); no operational state updated")
        return

    registry, store, history = ServiceInstanceRegistry(), EvidenceStore(), StateHistory()
    rejected = []
    for event in read_events(args.events):
        try:
            _, record, outcome = ingest(event, validator, registry, store, history)
        except ValueError as e:
            rejected.append({"error": str(e), "raw_event": event})
            print(f"rejected: {e}")
            continue
        print(f"{outcome}: {record.id}")

    result = {
        "binding_id": binding.id,
        "events": Path(args.events).name,
        "service_instances": [asdict(service) for service in registry],
        "evidence": [asdict(record) for record in store],
        "state_assertions": [asdict(assertion) for assertion in history],
        "state_contradictions": history.contradictions(),
        "conflicts": [{"id": c["incoming"].id,
                       "stored_event": c["stored"].raw_event,
                       "incoming_event": c["incoming"].raw_event}
                      for c in store.conflicts],
        "rejected": rejected,
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"Wrote {len(registry)} service instance(s), {len(store)} evidence record(s), "
          f"{len(history)} state assertion(s), "
          f"{len(history.contradictions())} state contradiction(s), "
          f"{len(store.conflicts)} conflict(s), {len(rejected)} rejected event(s) "
          f"to {args.output}")


if __name__ == "__main__":
    main()
