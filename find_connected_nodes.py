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
    python find_connected_nodes.py archisurance.archimate --traversal-rule --json   # also write selected-scope.json
    python find_connected_nodes.py archisurance.archimate --traversal-rule --json scope.json
"""

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"
DEFAULT_RULES = Path(__file__).resolve().parent / "traversal-rules.yml"
DEFAULT_NAME = "Claims Administration"
DEFAULT_JSON = "selected-scope.json"
SCHEMA_VERSION = "1.0"

# include             -> add the neighbour; continue from it if the rule says expand: true
# include_parent_only -> add the neighbour (e.g. a parent process) but never continue from it
# optional            -> report the neighbour as a candidate, but leave it out of the scope
ACTIONS = {"include", "include_parent_only", "optional"}
DIRECTIONS = {"incoming", "outgoing"}
REQUIRED_RULE_FIELDS = ("id", "from_type", "relationship", "direction", "target_type", "action")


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


def get_documentation(el):
    doc = el.find("documentation")
    text = doc.text if doc is not None else el.get("documentation")
    return text if text and text.strip() else None


def get_properties(el):
    # Archi writes <property key=".." value=".."/>; older versions used <properties>.
    return {p.get("key"): p.get("value") for p in el
            if p.tag in ("property", "properties") and p.get("key") is not None}


def load_model(path):
    """Return (model, nodes, relationships) parsed from the .archimate file.

    model: {"id", "name"} of the model itself
    nodes: id -> {"id", "name", "type", "documentation", "properties"}
    relationships: list of node records that also have "source" and "target"
    """
    root = ET.parse(path).getroot()
    model = {"id": root.get("id"), "name": root.get("name")}
    nodes = {}
    relationships = []

    # Model concepts live in <element> tags inside folders; diagram objects are
    # <child> tags, so iterating over <element> skips diagram-only content.
    for el in root.iter("element"):
        el_type = strip_prefix(el.get(XSI_TYPE))
        if el_type.endswith("DiagramModel") or el_type == "SketchModel":
            continue
        record = {"id": el.get("id"), "name": get_name(el), "type": el_type,
                  "documentation": get_documentation(el), "properties": get_properties(el)}
        if el_type.endswith("Relationship"):
            record["source"] = el.get("source")
            record["target"] = el.get("target")
            relationships.append(record)
        nodes[record["id"]] = record

    return model, nodes, relationships


def load_rules(path):
    """Read and validate a traversal rules YAML file."""
    try:
        import yaml
    except ImportError:
        sys.exit("Reading traversal rules needs PyYAML: uv add pyyaml (or pip install pyyaml)")

    with open(path) as f:
        config = yaml.safe_load(f) or {}

    rules = config.get("rules") or []
    for i, rule in enumerate(rules, start=1):
        where = f"{path}: rule {rule.get('id', f'#{i}')}"
        missing = [field for field in REQUIRED_RULE_FIELDS if field not in rule]
        if missing:
            sys.exit(f"{where} is missing {', '.join(missing)}")
        if rule["direction"] not in DIRECTIONS:
            sys.exit(f"{where}: direction must be one of {sorted(DIRECTIONS)}")
        if rule["action"] not in ACTIONS:
            sys.exit(f"{where}: action must be one of {sorted(ACTIONS)}")
        rule.setdefault("expand", False)

    return config, rules


def get_node(nodes, node_id):
    return nodes.get(node_id, {"id": node_id, "name": "<unknown>", "type": "?",
                               "documentation": None, "properties": {}})


# Used when no rules are given: follow every link and keep going.
FOLLOW_ALL = {"id": None, "action": "include", "expand": True}


def matching_rules(rules, node, rel, direction, other):
    if rules is None:
        return [FOLLOW_ALL]
    return [r for r in rules
            if r["from_type"] == node["type"]
            and r["relationship"] == rel["type"]
            and r["direction"] == direction
            and r["target_type"] == other["type"]]


@dataclass
class Traversal:
    """Result of traverse(). optional and excluded are kept for traceability
    only; they are not part of the selected scope."""
    level_of: dict            # selected element id -> shortest number of links from the start
    levels: list              # levels[d]: element id -> [(relationship, rule)] reaching it, d + 1 links away
    element_rules: dict       # selected element id -> ids of the rules that selected it
    relationship_rules: dict  # selected relationship id -> ids of the rules that selected it
    optional: dict            # element id -> [(relationship, rule)] for 'optional' matches
    excluded: dict            # element id -> [relationship] for neighbours no rule matched


def traverse(nodes, relationships, start_ids, rules=None, max_depth=0):
    """Breadth-first search outward from start_ids.

    Each element taken off the queue has its direct relationships checked
    against the rules right away (rules=None follows every link). Matching
    neighbours and relationships are selected, and the neighbour is queued
    for the same treatment only if the rule says expand: true. Stops when the
    queue is empty, or when the next element would be more than max_depth
    links away (0 = no limit).
    """
    links = {}
    for rel in relationships:
        links.setdefault(rel["source"], []).append((rel, rel["target"], "outgoing"))
        links.setdefault(rel["target"], []).append((rel, rel["source"], "incoming"))

    queue = [(start_id, 0) for start_id in start_ids]
    queued = set(start_ids)
    level_of = {start_id: 0 for start_id in start_ids}   # selected elements
    selected_via = {}
    element_rules = {}
    relationship_rules = {}
    optional = {}
    excluded = {}

    while queue:
        current_id, current_level = queue.pop(0)
        current = get_node(nodes, current_id)

        for rel, neighbor_id, direction in links.get(current_id, []):
            neighbor = get_node(nodes, neighbor_id)
            rules_found = matching_rules(rules, current, rel, direction, neighbor)
            if not rules_found:
                excluded.setdefault(neighbor_id, []).append(rel)
                continue

            for rule in rules_found:
                if rule["action"] == "optional":
                    optional.setdefault(neighbor_id, []).append((rel, rule))
                    continue

                # Selected: record the link if it reaches the neighbour at its
                # shortest distance from the start.
                level = level_of.setdefault(neighbor_id, current_level + 1)
                if level == current_level + 1:
                    selected_via.setdefault(neighbor_id, []).append((rel, rule))
                if neighbor_id not in start_ids:
                    element_rules.setdefault(neighbor_id, set()).add(rule["id"])
                relationship_rules.setdefault(rel["id"], set()).add(rule["id"])

                if (rule["expand"] and rule["action"] == "include"
                        and neighbor_id not in queued
                        and (max_depth == 0 or level < max_depth)):
                    queue.append((neighbor_id, level))
                    queued.add(neighbor_id)

    levels = [{} for _ in range(max(level_of.values()))]
    for node_id, via in selected_via.items():
        levels[level_of[node_id] - 1][node_id] = via

    optional = {k: v for k, v in optional.items() if k not in level_of}
    excluded = {k: v for k, v in excluded.items()
                if k not in level_of and k not in optional}
    return Traversal(level_of, levels, element_rules, relationship_rules, optional, excluded)


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_scope_json(model, nodes, traversal, model_path, start_id, config, rules_path, depth):
    """The selected scope as a JSON-ready dict, sorted by original ID so the
    same model and rules always produce the same file."""
    def selected_by(rule_ids):
        return sorted(i for i in rule_ids if i)   # no rule ids when following every link

    elements = []
    for node_id in sorted(traversal.level_of):
        node = get_node(nodes, node_id)
        elements.append({
            "id": node_id,
            "type": node["type"],
            "name": node["name"],
            "documentation": node["documentation"],
            "properties": node["properties"],
            "level": traversal.level_of[node_id],
            "selected_by": selected_by(traversal.element_rules.get(node_id, ())),
        })

    relationships = []
    for rel_id in sorted(traversal.relationship_rules):
        rel = get_node(nodes, rel_id)
        relationships.append({
            "id": rel_id,
            "type": rel["type"],
            "source_id": rel["source"],
            "target_id": rel["target"],
            "name": rel["name"] or None,
            "documentation": rel["documentation"],
            "properties": rel["properties"],
            "selected_by": selected_by(traversal.relationship_rules[rel_id]),
        })

    return {
        "schema_version": SCHEMA_VERSION,
        "artifact_type": "selected_ea_subgraph",
        "source": {
            "model_id": model["id"],
            "model_name": model["name"],
            "file": Path(model_path).name,
            "model_version": None,   # Archi models carry no version of their own
            "sha256": sha256_of(model_path),
        },
        "selection": {
            "purpose": config.get("purpose"),
            "start_element_id": start_id,
            "rule_set": rules_path.name if rules_path else None,
            "rule_set_sha256": sha256_of(rules_path) if rules_path else None,
            "max_depth": depth or None,   # null = no limit
        },
        "elements": elements,
        "relationships": relationships,
    }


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
    parser.add_argument("--json", nargs="?", const=DEFAULT_JSON, metavar="FILE",
                        help=f"also write the selected scope as JSON (no FILE given: {DEFAULT_JSON})")
    args = parser.parse_args()
    if args.depth is not None and args.depth < 0:
        parser.error("--depth must be 0 or greater")

    config, rules = {}, None
    if args.traversal_rule:
        config, rules = load_rules(args.traversal_rule)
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
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(scope, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"Wrote {len(scope['elements'])} element(s) and "
              f"{len(scope['relationships'])} relationship(s) to {args.json}")


if __name__ == "__main__":
    main()
