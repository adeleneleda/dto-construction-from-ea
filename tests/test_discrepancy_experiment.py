"""Tests for the controlled architectural discrepancy experiment (exp-01).

The experimental model is ArchiSurance without the ServingRelationship
id-46934 from Claims Administration (id-46909) to Investigate (id-46627).
Expected values are written out here, independently of the experiment
specification and of the generated results.
"""

import json
from pathlib import Path

import pytest

from archimate.archi_file import load_model
from experiments.conditions import compare_conditions, run_condition
from experiments.evaluation import evaluate
from experiments.model_variant import (
    VariantError,
    is_structural_removal,
    read_model_text,
    remove_relationship,
)
from fingerprint import sha256_of
from run_experiment import EXPERIMENTAL_MODEL, generate_experimental_model, load_spec

ROOT = Path(__file__).resolve().parent.parent
SPEC_FILE = ROOT / "experiments/exp-01-removed-serving-relationship.yml"
ORIGINAL = ROOT / "ArchiSurance.archimate"
ORIGINAL_SHA256 = "91b8ee8191805c986cd469fa719cfd1e16a940aff4ebab4b51f9213cc103fa5c"
COMMITTED_OUTPUT = ROOT / "output/experiments/exp-01-removed-serving-relationship"

CLAIMS_ADMINISTRATION = "id-46909"
INVESTIGATE, NOTIFY, VALIDATE = "id-46627", "id-46643", "id-46659"
HANDLE_CLAIM = "id-46608"
REMOVED = "id-46934"
REMOVED_CONNECTION, VIEW, INVESTIGATE_IN_VIEW = "id-37938", "id-37780", "id-37820"
COMPOSITION_TO_INVESTIGATE = "id-46626"
# Unaffected findings: business process -> supporting ServingRelationship.
UNAFFECTED = {NOTIFY: "id-46986", VALIDATE: "id-46975"}


def absolute(spec):
    """The spec with its file paths resolved against the repository root."""
    settings = dict(spec["construction"])
    for key in ("traversal_rules", "purpose_profile", "binding", "events"):
        settings[key] = str(ROOT / settings[key])
    return {**spec, "original_model": {**spec["original_model"], "file": str(ORIGINAL)},
            "construction": settings}


@pytest.fixture(scope="module")
def spec():
    return absolute(load_spec(SPEC_FILE))


@pytest.fixture(scope="module")
def experiment(spec, tmp_path_factory):
    """Both conditions, run once into a temporary directory."""
    out_dir = tmp_path_factory.mktemp("exp-01")
    model, report = generate_experimental_model(spec, out_dir)
    reference = run_condition(ORIGINAL, spec["construction"], out_dir, "reference")
    experimental = run_condition(model, spec["construction"], out_dir, "experimental")
    comparison = compare_conditions(ORIGINAL, model, reference, experimental)
    return {"dir": out_dir, "model": model, "report": report, "reference": reference,
            "experimental": experimental, "comparison": comparison}


def findings(condition):
    """Current potentially_exposed findings: target -> supporting relationship."""
    return {r["target_ea_id"]: r["supporting_relationship_id"]
            for r in condition["interpretations"]["interpretations"]
            if r["type"] == "potentially_exposed" and r["status"] == "current"}


def scope_ids(condition, key):
    return {item["id"] for item in condition["selected-scope"][key]}


# --- The EA models --------------------------------------------------------

def test_original_model_is_unchanged(experiment):
    assert sha256_of(ORIGINAL) == ORIGINAL_SHA256
    _, nodes, _ = load_model(ORIGINAL)
    assert nodes[REMOVED]["source"] == CLAIMS_ADMINISTRATION
    assert nodes[REMOVED]["target"] == INVESTIGATE


def test_experimental_model_is_reproducible(experiment, spec, tmp_path):
    again, _ = generate_experimental_model(spec, tmp_path)
    assert again.read_bytes() == experiment["model"].read_bytes()
    assert (COMMITTED_OUTPUT / EXPERIMENTAL_MODEL).read_bytes() == again.read_bytes()


def test_models_have_different_fingerprints(experiment):
    assert sha256_of(experiment["model"]) != ORIGINAL_SHA256
    scopes = (experiment["reference"]["selected-scope"],
              experiment["experimental"]["selected-scope"])
    assert scopes[0]["source"]["sha256"] == ORIGINAL_SHA256
    assert scopes[1]["source"]["sha256"] == sha256_of(experiment["model"])
    assert scopes[0]["source"]["model_id"] == scopes[1]["source"]["model_id"]


def test_removed_relationship_is_absent_and_endpoints_remain(experiment):
    _, nodes, relationships = load_model(experiment["model"])
    assert REMOVED not in nodes
    assert all(r["id"] != REMOVED for r in relationships)
    assert nodes[CLAIMS_ADMINISTRATION]["name"] == "Claims Administration"
    assert nodes[INVESTIGATE]["name"] == "Investigate"
    assert nodes[INVESTIGATE]["type"] == "BusinessProcess"


def test_unaffected_architectural_knowledge_is_preserved(experiment):
    _, original, _ = load_model(ORIGINAL)
    _, variant, _ = load_model(experiment["model"])
    assert set(original) - set(variant) == {REMOVED}
    assert set(variant) <= set(original)
    assert all(variant[i] == original[i] for i in variant)
    assert is_structural_removal(read_model_text(ORIGINAL), read_model_text(experiment["model"]),
                                 REMOVED)


def test_view_reference_is_removed(experiment):
    text = read_model_text(experiment["model"])
    assert REMOVED_CONNECTION not in text
    assert REMOVED not in text
    assert f'id="{INVESTIGATE_IN_VIEW}"' in text   # the diagram object for Investigate stays
    assert experiment["report"]["view_references"] == [
        {"view_id": VIEW, "view_name": "Application Usage Diagram",
         "connection_id": REMOVED_CONNECTION}]


def test_only_three_lines_differ(experiment):
    original = read_model_text(ORIGINAL).splitlines()
    variant = read_model_text(experiment["model"]).splitlines()
    assert len(original) - len(variant) == 2
    assert len(set(original) - set(variant)) == 3   # relationship, connection, targetConnections
    assert len(set(variant) - set(original)) == 1   # the edited targetConnections


# --- The pipeline on both conditions --------------------------------------

def test_reference_condition_matches_existing_pipeline_output(experiment):
    existing = json.loads((ROOT / "output/selected-scope.json").read_text(encoding="utf-8"))
    scope = experiment["reference"]["selected-scope"]
    assert scope["elements"] == existing["elements"]
    assert scope["relationships"] == existing["relationships"]
    assert scope["source"]["sha256"] == existing["source"]["sha256"]


def test_claims_administration_is_degraded_in_both_conditions(experiment):
    for condition in ("reference", "experimental"):
        (state,) = experiment[condition]["evidence"]["state_at_as_of"]
        assert state["value"] == "degraded"
        assert state["coverage"] == "covered"
        assert not experiment[condition]["evidence"]["rejected"]


def test_pipeline_runs_on_experimental_model(experiment):
    skeleton = experiment["experimental"]["dto-skeleton"]
    assert skeleton["anchor"]["ea_reference"]["concept_id"] == CLAIMS_ADMINISTRATION
    assert skeleton["purpose_profile"]["id"] == "service_exposure"
    assert skeleton["purpose_profile"]["version"] == "1.1"
    served = [e["element_id"] for e in
              skeleton["architectural_context"]["directly_served_processes"]]
    assert served == [NOTIFY, VALIDATE]
    assert all(g["kind"] != "missing_ea_context" for g in skeleton["information_gaps"])


def test_removed_relationship_is_absent_from_experimental_scope(experiment):
    assert REMOVED in scope_ids(experiment["reference"], "relationships")
    assert REMOVED not in scope_ids(experiment["experimental"], "relationships")


def test_investigate_leaves_scope_but_handle_claim_stays(experiment):
    # Investigate is still in the complete experimental model, but the
    # traversal rules reached it only through the removed relationship.
    _, nodes, _ = load_model(experiment["model"])
    assert INVESTIGATE in nodes
    experimental = experiment["experimental"]
    assert INVESTIGATE not in scope_ids(experimental, "elements")
    assert COMPOSITION_TO_INVESTIGATE not in scope_ids(experimental, "relationships")
    assert HANDLE_CLAIM in scope_ids(experimental, "elements")


def test_investigate_exposure_is_no_longer_established(experiment):
    assert findings(experiment["reference"])[INVESTIGATE] == REMOVED
    assert INVESTIGATE not in findings(experiment["experimental"])
    # Not established is not 'not exposed': no record at all mentions it.
    records = experiment["experimental"]["interpretations"]["interpretations"]
    assert all(r["target_ea_id"] != INVESTIGATE for r in records)
    lost = experiment["comparison"]["exposure_findings"]["no_longer_established"]
    assert [f["target_ea_id"] for f in lost] == [INVESTIGATE]
    assert lost[0]["experimental"] is None


def test_unaffected_exposure_findings_are_unchanged(experiment):
    assert findings(experiment["experimental"]) == UNAFFECTED
    assert {k: v for k, v in findings(experiment["reference"]).items()
            if k != INVESTIGATE} == UNAFFECTED
    exposure = experiment["comparison"]["exposure_findings"]
    assert exposure["unchanged"] == sorted(UNAFFECTED)
    assert exposure["newly_established"] == []
    assert exposure["changed"] == []


def test_all_expected_outcomes_in_the_specification_are_met(experiment, spec):
    checks = evaluate(spec, experiment["model"], experiment["reference"],
                      experiment["experimental"], experiment["comparison"])
    assert [c["check"] for c in checks if not c["passed"]] == []


# --- Variant generation guards --------------------------------------------

MINI_MODEL = """<?xml version="1.0" encoding="UTF-8"?>
<archimate:model xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:archimate="http://www.archimatetool.com/archimate" name="mini" id="m">
  <folder name="Business" id="f1" type="business">
    <element xsi:type="archimate:ApplicationService" name="S" id="s"/>
    <element xsi:type="archimate:BusinessProcess" name="P" id="p"/>
  </folder>
  <folder name="Relations" id="f2" type="relations">
    <element xsi:type="archimate:ServingRelationship" id="r1" source="s" target="p"/>
    <element xsi:type="archimate:ServingRelationship" id="r2" source="s" target="p"/>
    <element xsi:type="archimate:AssociationRelationship" id="r3" source="p" target="r2"/>
  </folder>
  <folder name="Views" id="f3" type="diagrams">
    <element xsi:type="archimate:ArchimateDiagramModel" name="V" id="v">
      <child xsi:type="archimate:DiagramObject" id="d1" archimateElement="s">
        <sourceConnection xsi:type="archimate:Connection" id="c1" source="d1" target="d2" archimateRelationship="r1">
          <bendpoint startX="1" endX="2"/>
        </sourceConnection>
      </child>
      <child xsi:type="archimate:DiagramObject" id="d2" targetConnections="c1" archimateElement="p"/>
      <child xsi:type="archimate:Note" id="n1">
        <sourceConnection xsi:type="archimate:DiagramModelConnection" id="c2" source="n1" target="c1"/>
      </child>
    </element>
  </folder>
</archimate:model>
"""


def test_removal_takes_bendpoints_and_attached_connections():
    text, report = remove_relationship(MINI_MODEL, "r1")
    assert 'id="r1"' not in text and "c1" not in text and "c2" not in text
    assert "bendpoint" not in text
    assert '<child xsi:type="archimate:DiagramObject" id="d2" archimateElement="p"/>' in text
    assert [r["connection_id"] for r in report["view_references"]] == ["c1", "c2"]
    assert is_structural_removal(MINI_MODEL, text, "r1")


@pytest.mark.parametrize("concept_id, message", [
    ("r2", "refer to r2"),
    ("p", "not a relationship"),
    ("nope", "No relationship"),
])
def test_invalid_removals_are_refused(concept_id, message):
    with pytest.raises(VariantError, match=message):
        remove_relationship(MINI_MODEL, concept_id)


def test_changed_original_model_is_refused(spec, tmp_path):
    changed = {**spec, "original_model": {**spec["original_model"], "sha256": "0" * 64}}
    with pytest.raises(ValueError, match="was specified for"):
        generate_experimental_model(changed, tmp_path)
