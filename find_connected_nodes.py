"""Find the nodes connected to a starting node in an Archi (.archimate) model.

By default every link is followed, one level deep. Pass --traversal-rule to
follow only the links allowed by a traversal rules file instead.

Usage:
    python find_connected_nodes.py archisurance.archimate                    # direct neighbours
    python find_connected_nodes.py archisurance.archimate --depth 3          # follow up to 3 links
    python find_connected_nodes.py archisurance.archimate --depth 0          # follow all links
    python find_connected_nodes.py archisurance.archimate --name "Claims Administration"
    python find_connected_nodes.py archisurance.archimate --traversal-rule   # use traversal-rules.yml
    python find_connected_nodes.py archisurance.archimate --traversal-rule my-rules.yml
    python find_connected_nodes.py archisurance.archimate --traversal-rule --json   # also write output/selected-scope.json
    python find_connected_nodes.py archisurance.archimate --traversal-rule --json scope.json
"""

import argparse
import json
import sys
from pathlib import Path

from archimate.archi_file import get_node, load_model
from selection.rules import DEFAULT_RULES, load_rules
from selection.scope_file import DEFAULT_SCOPE, build_scope_json
from selection.traversal import traverse

DEFAULT_NAME = "Claims Administration"


def describe_link(nodes, rel, rule=None):
    """'Source --[Type "name"]--> Target (rule)', in the relationship's real direction."""
    label = rel["type"] + (f' "{rel["name"]}"' if rel["name"] else "")
    source = get_node(nodes, rel["source"])["name"]
    target = get_node(nodes, rel["target"])["name"]
    via_rule = f"  ({rule['id']})" if rule and rule["id"] else ""
    return f"{source} --[{label}]--> {target}{via_rule}"


def print_nodes(nodes, found):
    """found: node id -> list of (relationship, rule) or of bare relationships."""
    for node_id in sorted(found, key=lambda i: get_node(nodes, i)["name"].lower()):
        node = get_node(nodes, node_id)
        print(f'  - {node["name"]} ({node["type"]})')
        for link in found[node_id]:
            rel, rule = link if isinstance(link, tuple) else (link, None)
            print(f"      via {describe_link(nodes, rel, rule)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", help="path to the .archimate file")
    parser.add_argument("--name",
                        help="name of the node to start from (default: the rules file's "
                             f'start_element, or "{DEFAULT_NAME}")')
    parser.add_argument("--traversal-rule", type=Path, nargs="?", const=DEFAULT_RULES,
                        metavar="FILE",
                        help="only follow links allowed by this YAML rules file "
                             f"(no FILE given: {DEFAULT_RULES.name})")
    parser.add_argument("--depth", type=int,
                        help="maximum number of links away to go, 0 = no limit "
                             "(default: 1, or no limit with --traversal-rule)")
    parser.add_argument("--json", nargs="?", const=DEFAULT_SCOPE, metavar="FILE",
                        help=f"also write the selected scope as JSON (no FILE given: {DEFAULT_SCOPE})")
    args = parser.parse_args()
    if args.depth is not None and args.depth < 0:
        parser.error("--depth must be 0 or greater")

    config, rules = {}, None
    if args.traversal_rule:
        try:
            config, rules = load_rules(args.traversal_rule)
        except ValueError as e:
            sys.exit(str(e))
    depth = args.depth if args.depth is not None else (0 if rules is not None else 1)

    model, nodes, relationships = load_model(args.file)

    start_id = config.get("start_element")
    if args.name or not start_id:
        name = args.name or DEFAULT_NAME
        starts = [n for n in nodes.values()
                  if n["name"] == name and not n["type"].endswith("Relationship")]
        not_found = f'No node named "{name}" found in {args.file}'
    else:
        starts = [nodes[start_id]] if start_id in nodes else []
        not_found = f"start_element {start_id} from {args.traversal_rule} not found in {args.file}"
    if not starts:
        print(not_found, file=sys.stderr)
        sys.exit(1)
    if args.json and len(starts) > 1:
        ids = ", ".join(s["id"] for s in starts)
        sys.exit(f"--json needs a single start element, but {len(starts)} share that name "
                 f"({ids}); set start_element in the rules file instead")

    if rules is None:
        print("Following every link (no traversal rules)")
    else:
        purpose = f" (purpose: {config['purpose']})" if config.get("purpose") else ""
        print(f"Using {len(rules)} traversal rule(s) from {args.traversal_rule}{purpose}")
    for s in starts:
        print(f'Start: "{s["name"]}" ({s["type"]}, id={s["id"]})')

    traversal = traverse(nodes, relationships, [s["id"] for s in starts], rules, depth)

    if not traversal.levels:
        print("\nNo connected nodes.")

    for step, level in enumerate(traversal.levels, start=1):
        heading = "directly connected" if step == 1 else f"{step} links away"
        print(f"\nLevel {step} ({heading}) - {len(level)} node(s):")
        print_nodes(nodes, level)

    if traversal.optional:
        print(f"\nOptional - {len(traversal.optional)} node(s), not included in the scope:")
        print_nodes(nodes, traversal.optional)

    if traversal.excluded:
        print(f"\nExcluded - {len(traversal.excluded)} neighbour(s) no rule matched, "
              "not included in the scope:")
        print_nodes(nodes, traversal.excluded)

    total = sum(len(level) for level in traversal.levels)
    print(f"\n{total} connected node(s) in total.")

    if args.json:
        scope = build_scope_json(model, nodes, traversal, args.file, starts[0]["id"],
                                 config, args.traversal_rule, depth)
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(scope, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"Wrote {len(scope['elements'])} element(s) and "
              f"{len(scope['relationships'])} relationship(s) to {args.json}")


if __name__ == "__main__":
    main()
