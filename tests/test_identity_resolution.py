"""Tests for operational identity resolution (runtime.identity) against the
selected scope and the complete originating EA model."""

import json
from pathlib import Path

from archimate.archi_file import load_model
from runtime.identity import (
    AMBIGUOUS,
    RESOLVED,
    UNRESOLVED,
    IdentityMapping,
    resolve_identity,
)
from runtime.invocation import load_observation_binding

ROOT = Path(__file__).resolve().parent.parent
EXP01 = ROOT / "output/experiments/exp-01-removed-serving-relationship"

MAPPINGS = load_observation_binding().identity_mappings
NEGATIVE = load_observation_binding(ROOT / "bindings/process-tracing-negative-controls.yml")


def elements_of_model(path):
    _, nodes, _ = load_model(path)
    return {i: {"type": n["type"], "name": n["name"]} for i, n in nodes.items()
            if not n["type"].endswith("Relationship")}


def elements_of_scope(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {e["id"]: {"type": e["type"], "name": e["name"]} for e in data["elements"]}


EXPERIMENTAL_MODEL = elements_of_model(EXP01 / "experimental-ea-model.archimate")
EXPERIMENTAL_SCOPE = elements_of_scope(EXP01 / "experimental-selected-scope.json")


def test_service_identity_resolves_in_selected_scope():
    r = resolve_identity("service", "claims-admin-prod", MAPPINGS, EXPERIMENTAL_SCOPE,
                         "selected_scope")
    assert (r.status, r.ea_id, r.ea_type, r.ea_name) == (
        RESOLVED, "id-46909", "ApplicationService", "Claims Administration")
    assert r.mapping_ids == ["map-claims-admin-prod"]
    assert r.reason is None


def test_process_identity_resolves_in_complete_model():
    r = resolve_identity("process", "investigate", MAPPINGS, EXPERIMENTAL_MODEL,
                         "originating_ea_model")
    assert (r.status, r.ea_id, r.ea_type, r.ea_name) == (
        RESOLVED, "id-46627", "BusinessProcess", "Investigate")


def test_element_outside_selected_scope_resolves_only_in_complete_model():
    # Investigate is in the experimental model, not in its selected scope.
    in_scope = resolve_identity("process", "investigate", MAPPINGS, EXPERIMENTAL_SCOPE,
                                "selected_scope")
    assert in_scope.status == UNRESOLVED
    assert "not in the selected_scope" in in_scope.reason
    assert in_scope.candidates == [{"mapping_id": "map-investigate", "ea_id": "id-46627",
                                    "ea_type": None, "ea_name": None,
                                    "in_resolution_context": False}]


def test_unresolved_service_identity():
    r = resolve_identity("service", "claims-admin-test", MAPPINGS, EXPERIMENTAL_MODEL,
                         "selected_scope")
    assert (r.status, r.ea_id, r.mapping_ids) == (UNRESOLVED, None, [])
    assert r.reason == "No identity mapping for service identity 'claims-admin-test'"


def test_unresolved_process_identity():
    r = resolve_identity("process", "assess-fraud-risk", MAPPINGS, EXPERIMENTAL_MODEL,
                         "originating_ea_model")
    assert (r.status, r.ea_id) == (UNRESOLVED, None)


def test_mapping_to_element_absent_from_model_is_unresolved():
    r = resolve_identity("process", "legacy-intake", NEGATIVE.identity_mappings,
                         EXPERIMENTAL_MODEL, "originating_ea_model")
    assert (r.status, r.ea_id) == (UNRESOLVED, None)
    assert "id-99999" in r.reason


def test_ambiguous_identity():
    r = resolve_identity("process", "claim-review", NEGATIVE.identity_mappings,
                         EXPERIMENTAL_MODEL, "originating_ea_model")
    assert (r.status, r.ea_id) == (AMBIGUOUS, None)
    assert [c["ea_id"] for c in r.candidates] == ["id-46627", "id-46659"]
    assert "2 EA elements" in r.reason


def test_resolution_uses_ids_not_names():
    # A mapping is followed by its stable ID only; the element's name is not
    # consulted, so a renamed element still resolves.
    renamed = {**EXPERIMENTAL_MODEL, "id-46627": {"type": "BusinessProcess", "name": "Renamed"}}
    r = resolve_identity("process", "investigate", MAPPINGS, renamed, "originating_ea_model")
    assert (r.status, r.ea_id, r.ea_name) == (RESOLVED, "id-46627", "Renamed")


def test_roles_are_kept_apart():
    mappings = (IdentityMapping("m", "service", "investigate", "id-46909", "verified"),)
    r = resolve_identity("process", "investigate", mappings, EXPERIMENTAL_MODEL,
                         "originating_ea_model")
    assert r.status == UNRESOLVED
