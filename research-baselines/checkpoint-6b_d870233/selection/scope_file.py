"""The selected-scope JSON file: written by find_connected_nodes.py, read into EA classes.

Usage:
    python -m selection.scope_file                 # reads output/selected-scope.json
    python -m selection.scope_file scope.json
"""

import argparse
import json
from pathlib import Path

from archimate.archi_file import get_node
from archimate.model import ELEMENT_CLASSES, EAGraph, EARelationship
from fingerprint import sha256_of

DEFAULT_SCOPE = "output/selected-scope.json"
SCHEMA_VERSION = "1.0"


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


def load_ea_graph(path):
    """Return (elements, relationships, data): elements and relationships are
    dicts keyed by their original ArchiMate ID, data is the raw JSON."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))

    elements = {}

    for item in data["elements"]:
        element_type = item["type"]

        if element_type not in ELEMENT_CLASSES:
            raise ValueError(
                f"Unsupported ArchiMate type: {element_type}"
            )

        cls = ELEMENT_CLASSES[element_type]

        element = cls(
            id=item["id"],
            name=item["name"],
            documentation=item.get("documentation"),
            properties=item.get("properties") or {}
        )

        if element.id in elements:
            raise ValueError(f"Duplicate element: {element.id}")

        elements[element.id] = element

    relationships = {}

    for item in data["relationships"]:
        source_id = item["source_id"]
        target_id = item["target_id"]

        if source_id not in elements or target_id not in elements:
            raise ValueError(
                f"Broken relationship: {item['id']}"
            )

        if item["id"] in relationships:
            raise ValueError(
                f"Duplicate relationship: {item['id']}"
            )

        relationships[item["id"]] = EARelationship(
            id=item["id"],
            type=item["type"],
            source_id=source_id,
            target_id=target_id,
            name=item.get("name"),
            documentation=item.get("documentation"),
            properties=item.get("properties") or {}
        )

    return elements, relationships, data


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", nargs="?", default=DEFAULT_SCOPE,
                        help=f"selected-scope JSON file (default: {DEFAULT_SCOPE})")
    args = parser.parse_args()

    elements, relationships, _ = load_ea_graph(args.file)
    graph = EAGraph(elements, relationships)

    print(f"{len(graph.elements)} element(s):")
    for element in graph.elements.values():
        print(f"  {element}")

    print(f"\n{len(graph.relationships)} relationship(s):")
    for rel in graph.relationships.values():
        source = graph.get_element(rel.source_id).name
        target = graph.get_element(rel.target_id).name
        print(f"  {rel.id}: {source} --[{rel.type}]--> {target}")


if __name__ == "__main__":
    main()
