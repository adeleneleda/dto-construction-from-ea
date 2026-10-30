"""Find all nodes connected to a named node in an Archi (.archimate) model.

Usage:
    python find_connected_nodes.py model.archimate
    python find_connected_nodes.py model.archimate --name "Claims Administration"
    python find_connected_nodes.py model.archimate --depth 3   # follow up to 3 links
    python find_connected_nodes.py model.archimate --depth 0   # follow all links
"""

import argparse
import sys
import xml.etree.ElementTree as ET

XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"


def strip_prefix(xsi_type):
    """'archimate:BusinessActor' -> 'BusinessActor'."""
    return xsi_type.split(":", 1)[-1] if xsi_type else ""


def get_name(el):
    # Archi stores the name as an attribute; older versions used a <name> child.
    name = el.get("name")
    if name is None:
        child = el.find("name")
        name = child.text if child is not None else None
    return (name or "").strip()


def load_model(path):
    """Return (nodes, relationships) parsed from the .archimate file.

    nodes: id -> {"id", "name", "type"}
    relationships: list of {"id", "name", "type", "source", "target"}
    """
    root = ET.parse(path).getroot()
    nodes = {}
    relationships = []

    # Model concepts live in <element> tags inside folders; diagram objects are
    # <child> tags, so iterating over <element> skips diagram-only content.
    for el in root.iter("element"):
        el_type = strip_prefix(el.get(XSI_TYPE))
        if el_type.endswith("DiagramModel") or el_type == "SketchModel":
            continue
        record = {"id": el.get("id"), "name": get_name(el), "type": el_type}
        if el_type.endswith("Relationship"):
            record["source"] = el.get("source")
            record["target"] = el.get("target")
            relationships.append(record)
        nodes[record["id"]] = record

    return nodes, relationships


def get_node(nodes, node_id):
    return nodes.get(node_id, {"id": node_id, "name": "<unknown>", "type": "?"})


def find_connected(nodes, relationships, name, max_depth=1):
    """Breadth-first search outward from every node called `name`.

    Links are followed in both directions. max_depth=0 means no limit.
    Returns (starts, levels) where levels[d] maps node id -> list of the
    relationships linking that node to nodes found at level d - 1.
    """
    starts = [n for n in nodes.values()
              if n["name"] == name and not n["type"].endswith("Relationship")]

    neighbours = {}
    for rel in relationships:
        neighbours.setdefault(rel["source"], []).append((rel, rel["target"]))
        neighbours.setdefault(rel["target"], []).append((rel, rel["source"]))

    seen = {n["id"] for n in starts}
    frontier = set(seen)
    levels = []
    while frontier and (max_depth == 0 or len(levels) < max_depth):
        level = {}
        for node_id in frontier:
            for rel, other_id in neighbours.get(node_id, []):
                if other_id not in seen:
                    level.setdefault(other_id, []).append(rel)
        if not level:
            break
        levels.append(level)
        seen.update(level)
        frontier = set(level)

    return starts, levels


def describe_link(nodes, rel):
    """'Source --[Type "name"]--> Target', in the relationship's real direction."""
    label = rel["type"] + (f' "{rel["name"]}"' if rel["name"] else "")
    source = get_node(nodes, rel["source"])["name"]
    target = get_node(nodes, rel["target"])["name"]
    return f"{source} --[{label}]--> {target}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", help="path to the .archimate file")
    parser.add_argument("--name", default="Claims Administration",
                        help='name of the node to search from (default: "Claims Administration")')
    parser.add_argument("--depth", type=int, default=1,
                        help="how many links away to follow (default: 1, 0 = no limit)")
    args = parser.parse_args()
    if args.depth < 0:
        parser.error("--depth must be 0 or greater")

    nodes, relationships = load_model(args.file)
    starts, levels = find_connected(nodes, relationships, args.name, args.depth)

    if not starts:
        print(f'No node named "{args.name}" found in {args.file}', file=sys.stderr)
        sys.exit(1)

    for s in starts:
        print(f'Found "{s["name"]}" ({s["type"]}, id={s["id"]})')

    if not levels:
        print("\nNo connected nodes.")

    for depth, level in enumerate(levels, start=1):
        heading = "directly connected" if depth == 1 else f"{depth} links away"
        print(f"\nLevel {depth} ({heading}) - {len(level)} node(s):")
        for node_id in sorted(level, key=lambda i: get_node(nodes, i)["name"].lower()):
            node = get_node(nodes, node_id)
            print(f'  - {node["name"]} ({node["type"]})')
            for rel in level[node_id]:
                print(f"      via {describe_link(nodes, rel)}")

    total = sum(len(level) for level in levels)
    print(f"\n{total} connected node(s) in total.")


if __name__ == "__main__":
    main()
