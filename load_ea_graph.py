"""Instantiate EA classes from a selected-scope JSON file written by find_connected_nodes.py.

Usage:
    python load_ea_graph.py                 # reads selected-scope.json
    python load_ea_graph.py scope.json
"""

import argparse
import json
from pathlib import Path

from ea_model import (
    ApplicationComponent,
    ApplicationService,
    BusinessFunction,
    BusinessProcess,
    EAGraph,
    EARelationship,
)

DEFAULT_JSON = "selected-scope.json"

ELEMENT_CLASSES = {
    "ApplicationComponent": ApplicationComponent,
    "ApplicationService": ApplicationService,
    "BusinessProcess": BusinessProcess,
    "BusinessFunction": BusinessFunction,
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
    parser.add_argument("file", nargs="?", default=DEFAULT_JSON,
                        help=f"selected-scope JSON file (default: {DEFAULT_JSON})")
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
