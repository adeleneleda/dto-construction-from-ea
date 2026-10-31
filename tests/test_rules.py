"""Tests for reading traversal rules files."""

import pytest
import yaml

from selection.rules import DEFAULT_RULES, load_rules


def test_default_rules_load_with_expand_defaulted():
    config, rules = load_rules(DEFAULT_RULES)

    assert config["start_element"] == "id-46909"
    assert all("expand" in rule for rule in rules)


@pytest.mark.parametrize("rule, message", [
    ({"id": "R1"}, "R1 is missing from_type"),
    ({"id": "R1", "from_type": "A", "relationship": "R", "direction": "sideways",
      "target_type": "B", "action": "include"}, "direction must be one of"),
    ({"id": "R1", "from_type": "A", "relationship": "R", "direction": "outgoing",
      "target_type": "B", "action": "skip"}, "action must be one of"),
])
def test_invalid_rule_raises_value_error(tmp_path, rule, message):
    path = tmp_path / "rules.yml"
    path.write_text(yaml.safe_dump({"rules": [rule]}))

    with pytest.raises(ValueError, match=message):
        load_rules(path)
