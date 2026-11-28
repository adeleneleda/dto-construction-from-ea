"""Tests for adding a relationship to a native Archi model (Checkpoint 4)."""

import difflib
import xml.etree.ElementTree as ET

import pytest

from archimate.archi_file import load_model
from archimate.model_update import ModelUpdateError, add_relationship, verify_addition
from experiments.model_variant import read_model_text, write_model_text
from proposal_support import EXPERIMENTAL_MODEL, INVESTIGATE, SERVICE

NEW_ID = "id-test-relationship"


@pytest.fixture(scope="module")
def text():
    return read_model_text(EXPERIMENTAL_MODEL)


@pytest.fixture(scope="module")
def updated(text):
    return add_relationship(text, "ServingRelationship", NEW_ID, SERVICE, INVESTIGATE,
                            "Added in a test.", {"k": "v"})


def test_only_lines_are_added(text, updated):
    newline = "\r\n"
    old, new = text.split(newline), updated.split(newline)
    assert newline in updated
    diff = [line for line in difflib.ndiff(old, new) if line[:1] in "+-"]
    assert all(line.startswith("+ ") for line in diff)
    assert len(diff) == len(new) - len(old) == 4
    assert NEW_ID in diff[0]


def test_relationship_is_in_the_relations_folder(updated):
    root = ET.fromstring(updated.encode("utf-8"))
    (folder,) = [f for f in root.findall("folder") if f.get("type") == "relations"]
    (element,) = [e for e in folder if e.get("id") == NEW_ID]
    assert (element.get("source"), element.get("target")) == (SERVICE, INVESTIGATE)


def test_loader_reads_the_updated_model(tmp_path, text, updated):
    path = tmp_path / "m.archimate"
    write_model_text(path, updated)
    model, nodes, rels = load_model(path)
    original_model, original_nodes, _ = load_model(EXPERIMENTAL_MODEL)
    assert model == original_model
    assert set(nodes) - set(original_nodes) == {NEW_ID}
    assert all(nodes[i] == original_nodes[i] for i in original_nodes)
    assert nodes[NEW_ID]["type"] == "ServingRelationship"
    assert nodes[NEW_ID]["properties"] == {"k": "v"}
    assert [r["id"] for r in rels if (r["source"], r["target"], r["type"]) ==
            (SERVICE, INVESTIGATE, "ServingRelationship")] == [NEW_ID]


@pytest.mark.parametrize("args, message", [
    (("ServingRelationship", "id-46909", SERVICE, INVESTIGATE), "already used"),
    (("ServingRelationship", NEW_ID, SERVICE, "id-99999"), "not an element"),
    (("ServingRelationship", NEW_ID, "id-46975", INVESTIGATE), "not an element"),
    (("ServingRelationship", NEW_ID, SERVICE, "id-46659"), "already has"),
])
def test_refusals(text, args, message):
    with pytest.raises(ModelUpdateError, match=message):
        add_relationship(text, *args)


def test_no_duplicate_after_addition(updated):
    with pytest.raises(ModelUpdateError, match="already has"):
        add_relationship(updated, "ServingRelationship", "id-other", SERVICE, INVESTIGATE)


@pytest.mark.parametrize("corrupt", [
    lambda t: t[: len(t) // 2],                                             # not well-formed
    lambda t: t.replace('name="Validate"', 'name="Validated"', 1),          # another change
    lambda t: t.replace('id="id-46975"', 'id="id-46986"', 1),               # duplicate id
])
def test_verification_detects_other_changes(text, updated, corrupt):
    with pytest.raises(ModelUpdateError):
        verify_addition(text, corrupt(updated), "ServingRelationship", NEW_ID, SERVICE,
                        INVESTIGATE, "Added in a test.", {"k": "v"})


def test_views_are_untouched(text, updated):
    def views(t):
        root = ET.fromstring(t.encode("utf-8"))
        (folder,) = [f for f in root.findall("folder") if f.get("type") == "diagrams"]
        return ET.tostring(folder)
    assert views(text) == views(updated)
