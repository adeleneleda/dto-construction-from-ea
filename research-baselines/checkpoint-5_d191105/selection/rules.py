"""Traversal rules: which links to follow when selecting an EA scope."""

from pathlib import Path

import yaml

from archimate.model import DIRECTIONS

DEFAULT_RULES = Path(__file__).resolve().parent.parent / "traversal-rules.yml"

# include             -> add the neighbour; continue from it if the rule says expand: true
# include_parent_only -> add the neighbour (e.g. a parent process) but never continue from it
# optional            -> report the neighbour as a candidate, but leave it out of the scope
ACTIONS = {"include", "include_parent_only", "optional"}
REQUIRED_RULE_FIELDS = ("id", "from_type", "relationship", "direction", "target_type", "action")

# Used when no rules are given: follow every link and keep going.
FOLLOW_ALL = {"id": None, "action": "include", "expand": True}


def load_rules(path):
    """Read and validate a traversal rules YAML file; returns (config, rules)."""
    with open(path) as f:
        config = yaml.safe_load(f) or {}

    rules = config.get("rules") or []
    for i, rule in enumerate(rules, start=1):
        where = f"{path}: rule {rule.get('id', f'#{i}')}"
        missing = [field for field in REQUIRED_RULE_FIELDS if field not in rule]
        if missing:
            raise ValueError(f"{where} is missing {', '.join(missing)}")
        if rule["direction"] not in DIRECTIONS:
            raise ValueError(f"{where}: direction must be one of {sorted(DIRECTIONS)}")
        if rule["action"] not in ACTIONS:
            raise ValueError(f"{where}: action must be one of {sorted(ACTIONS)}")
        rule.setdefault("expand", False)

    return config, rules


def matching_rules(rules, node, rel, direction, other):
    if rules is None:
        return [FOLLOW_ALL]
    return [r for r in rules
            if r["from_type"] == node["type"]
            and r["relationship"] == rel["type"]
            and r["direction"] == direction
            and r["target_type"] == other["type"]]
