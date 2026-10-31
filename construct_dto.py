"""Construct a DTO skeleton from a selected EA scope and a purpose profile.

Usage:
    python construct_dto.py
    python construct_dto.py --profile purpose_profiles/service_exposure.yml \\
        --scope output/selected-scope.json --construction-id q2-service-exposure
"""

import argparse
import json
from pathlib import Path

from archimate.model import EAGraph
from construction.constructor import construct, describe_inputs
from construction.profile import DEFAULT_PROFILE, load_profile
from selection.scope_file import DEFAULT_SCOPE, load_ea_graph

DEFAULT_OUTPUT = "output/dto-skeleton.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default=DEFAULT_PROFILE,
                        help=f"purpose profile YAML (default: purpose_profiles/{DEFAULT_PROFILE.name})")
    parser.add_argument("--scope", default=DEFAULT_SCOPE,
                        help=f"selected-scope JSON from find_connected_nodes.py (default: {DEFAULT_SCOPE})")
    parser.add_argument("--anchor",
                        help="ID of the anchor element (default: the scope's start element)")
    parser.add_argument("--construction-id",
                        help="ID for this construction (default: the profile id, e.g. service-exposure)")
    parser.add_argument("--output", default=DEFAULT_OUTPUT,
                        help=f"where to write the skeleton (default: {DEFAULT_OUTPUT})")
    args = parser.parse_args()

    profile = load_profile(args.profile)
    elements, relationships, data = load_ea_graph(args.scope)
    graph = EAGraph(elements, relationships)

    anchor_id = args.anchor or data.get("selection", {}).get("start_element_id")
    if not anchor_id:
        parser.error("no --anchor given and the scope has no selection.start_element_id")
    construction_id = args.construction_id or profile.id.replace("_", "-")

    inputs = describe_inputs(args.scope, data, args.profile)
    try:
        skeleton = construct(graph, data.get("source", {}), anchor_id, profile,
                             construction_id, inputs)
    except ValueError as e:
        parser.exit(1, f"error: {e}\n")

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(skeleton, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"Wrote DTO skeleton {construction_id} ({profile.id} v{profile.version}, "
          f"anchor {anchor_id}) to {args.output}")
    gaps = skeleton["information_gaps"]
    if gaps:
        print(f"{len(gaps)} information gap(s): "
              + ", ".join(f"{g['id']} {g['kind']}" for g in gaps))


if __name__ == "__main__":
    main()
