"""Breadth-first selection of the elements connected to a starting element."""

from dataclasses import dataclass

from archimate.archi_file import get_node
from selection.rules import matching_rules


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
