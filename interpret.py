"""Interpret a service's health history against the EA graph: which business processes are potentially exposed.

Reads the state assertions written by ingest_events.py, the selected scope and
the DTO skeleton's behavior.

Usage:
    python interpret.py
    python interpret.py --input output/evidence.json --as-of 2026-10-30T11:20:00Z \\
        --scope output/selected-scope.json --skeleton output/dto-skeleton.json
"""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from archimate.model import EAGraph
from ingest_events import DEFAULT_OUTPUT as DEFAULT_INPUT, DEFAULT_SKELETON
from interpreters.registry import COMPLETED, dispatch
from interpreters.service_health import CURRENT
from runtime.evidence import parse_timestamp
from runtime.service_instance import EAReference, ServiceInstance
from runtime.state import StateAssertion, StateHistory
from selection.scope_file import DEFAULT_SCOPE, load_ea_graph

DEFAULT_OUTPUT = "output/interpretations.json"


def load_service_instance(item):
    return ServiceInstance(**{**item, "ea_reference": EAReference(**item["ea_reference"])})


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", default=DEFAULT_INPUT,
                        help=f"output of ingest_events.py (default: {DEFAULT_INPUT})")
    parser.add_argument("--scope", default=DEFAULT_SCOPE,
                        help=f"selected-scope JSON (default: {DEFAULT_SCOPE})")
    parser.add_argument("--skeleton", default=DEFAULT_SKELETON,
                        help=f"DTO skeleton JSON (default: {DEFAULT_SKELETON})")
    parser.add_argument("--as-of",
                        help="interpret what was known by this time, and mark findings current "
                             "or historical at it (default: the latest known_since in the input)")
    parser.add_argument("--output", default=DEFAULT_OUTPUT,
                        help=f"where to write the interpretation records (default: {DEFAULT_OUTPUT})")
    args = parser.parse_args()

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    skeleton = json.loads(Path(args.skeleton).read_text(encoding="utf-8"))
    elements, relationships, scope_data = load_ea_graph(args.scope)
    graph = EAGraph(elements, relationships)
    history = StateHistory(StateAssertion(**a) for a in data.get("state_assertions", []))
    if not len(history):
        parser.exit(1, f"error: no state assertions in {args.input}\n")
    as_of = args.as_of or max((a.known_since for a in history), key=parse_timestamp)

    services = []
    for item in data.get("service_instances", []):
        service = load_service_instance(item)
        reference = service.ea_reference
        if reference.model_id != scope_data["source"]["model_id"] or (
                reference.model_sha256 not in (None, scope_data["source"]["sha256"])):
            parser.exit(1, f"error: {service.id} references another EA model than {args.scope}\n")
        services.append(service)
    # The interpreter the skeleton declares, through the explicit registry.
    try:
        run = dispatch(skeleton, graph, {"service_instances": services, "state_history": history},
                       as_of)
    except ValueError as e:
        parser.exit(1, f"error: {e}\n")
    if run["status"] != COMPLETED:
        parser.exit(1, f"error: {run['status']}: {run['reason']}\n")
    records = run["records"]

    for record in records:
        target = (graph.get_element(record.target_ea_id).name if record.target_ea_id
                  else record.reason)
        print(f"{record.status}: {record.type} {target} "
              f"(assertion {record.supporting_state_assertion_id})")

    result = {
        "interpreter": run["interpreter"],
        "interpreter_version": run["interpreter_version"],
        "purpose_profile": skeleton["purpose_profile"]["id"],
        "purpose_profile_version": skeleton["purpose_profile"]["version"],
        "input": Path(args.input).name,
        "as_of": as_of,
        "interpretations": [asdict(record) for record in records],
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")
    current = sum(record.status == CURRENT for record in records)
    print(f"Wrote {len(records)} interpretation record(s), {current} current, "
          f"to {args.output}")


if __name__ == "__main__":
    main()
