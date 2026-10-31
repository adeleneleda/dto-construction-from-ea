"""Reconstruct a service's state at a valid time, as known at a known time.

Reads the state assertions written by ingest_events.py.

Usage:
    python query_state.py --valid-at 2026-10-30T11:20:00Z --known-at 2026-10-30T11:40:00Z
    python query_state.py --service service-monitor:claims-admin-prod --attribute health_status \\
        --valid-at 2026-10-30T11:20:00Z --known-at 2026-10-30T11:40:00Z --max-silence 900
"""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from ingest_events import DEFAULT_OUTPUT
from runtime.state import StateAssertion, StateHistory


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", default=DEFAULT_OUTPUT,
                        help=f"output of ingest_events.py (default: {DEFAULT_OUTPUT})")
    parser.add_argument("--service",
                        help="service instance ID (default: the only one in the input)")
    parser.add_argument("--attribute",
                        help="attribute to query (default: the service's only attribute)")
    parser.add_argument("--valid-at", required=True,
                        help="time the state should hold at (ISO 8601 with timezone)")
    parser.add_argument("--known-at",
                        help="use only what was known by this time (default: --valid-at)")
    parser.add_argument("--max-silence", type=float,
                        help="seconds without evidence after which the state counts as stale")
    args = parser.parse_args()

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    history = StateHistory(StateAssertion(**a) for a in data.get("state_assertions", []))

    service_id = args.service
    if service_id is None:
        services = [s["id"] for s in data.get("service_instances", [])]
        if len(services) != 1:
            parser.error(f"{len(services)} service instance(s) in {args.input}; pass --service")
        service_id = services[0]

    try:
        view = history.get_state(service_id, args.valid_at, args.known_at or args.valid_at,
                                 attribute=args.attribute, max_silence=args.max_silence)
    except ValueError as e:
        parser.exit(1, f"error: {e}\n")
    print(json.dumps(asdict(view), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
