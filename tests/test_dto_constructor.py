"""Tests for the Stage 2 DTO constructor, using the service_exposure profile.

The fixture model mirrors the ArchiSurance claims example:

    Claims Component --Realization--> Claims Service
    Claims Component --Serving------> Archive Claim            (component-level only)
    Claims Service   --Serving------> Investigate, Validate, Notify
    Claims Service   --Serving------> Claims Handling          (BusinessFunction)
    Claims Service   --Flow---------> Pay                      (not Serving)
    Register         --Serving------> Claims Service           (incoming)
    Policy Service   --Serving------> Register Policy
"""

import json
import sys

import pytest

import construct_dto
from archimate.model import (
    ApplicationComponent,
    ApplicationService,
    BusinessFunction,
    BusinessProcess,
    EAGraph,
    EARelationship,
)
from construction.constructor import (
    IncompatibleAnchorError,
    UnresolvedReferenceError,
    construct,
)
from construction.profile import DEFAULT_PROFILE, load_profile

SOURCE = {"model_id": "model-1"}

ELEMENTS = [
    ApplicationService("svc-claims", "Claims Service"),
    ApplicationService("svc-policy", "Policy Service"),
    ApplicationComponent("comp-claims", "Claims Component"),
    BusinessProcess("bp-investigate", "Investigate"),
    BusinessProcess("bp-validate", "Validate"),
    BusinessProcess("bp-notify", "Notify"),
    BusinessProcess("bp-archive", "Archive Claim"),
    BusinessProcess("bp-pay", "Pay"),
    BusinessProcess("bp-register", "Register"),
    BusinessProcess("bp-register-policy", "Register Policy"),
    BusinessFunction("bf-claims", "Claims Handling"),
]

RELATIONSHIPS = [
    EARelationship("rel-realizes", "RealizationRelationship", "comp-claims", "svc-claims"),
    EARelationship("rel-comp-archive", "ServingRelationship", "comp-claims", "bp-archive"),
    EARelationship("rel-investigate", "ServingRelationship", "svc-claims", "bp-investigate"),
    EARelationship("rel-validate", "ServingRelationship", "svc-claims", "bp-validate"),
    EARelationship("rel-notify", "ServingRelationship", "svc-claims", "bp-notify"),
    EARelationship("rel-function", "ServingRelationship", "svc-claims", "bf-claims"),
    EARelationship("rel-flow-pay", "FlowRelationship", "svc-claims", "bp-pay"),
    EARelationship("rel-register-in", "ServingRelationship", "bp-register", "svc-claims"),
    EARelationship("rel-policy", "ServingRelationship", "svc-policy", "bp-register-policy"),
]


@pytest.fixture
def graph():
    return EAGraph({e.id: e for e in ELEMENTS}, {r.id: r for r in RELATIONSHIPS})


@pytest.fixture
def profile():
    return load_profile(DEFAULT_PROFILE)


def served_processes(skeleton):
    return skeleton["architectural_context"]["directly_served_processes"]


def test_valid_application_service_anchor_generates_skeleton(graph, profile):
    skeleton = construct(graph, SOURCE, "svc-claims", profile, "q2-service-exposure")

    assert skeleton["construction_id"] == "q2-service-exposure"
    assert skeleton["purpose_profile"] == {"id": "service_exposure", "version": profile.version}
    assert skeleton["anchor"] == {"ea_reference": {"model_id": "model-1", "concept_id": "svc-claims"}}
    assert [r["type"] for r in skeleton["operational_requirements"]] == ["ServiceInstance"]


def test_invalid_anchor_id_fails_with_unresolved_reference(graph, profile):
    with pytest.raises(UnresolvedReferenceError, match="id-does-not-exist"):
        construct(graph, SOURCE, "id-does-not-exist", profile, "c1")


def test_business_process_anchor_is_rejected_as_incompatible(graph, profile):
    with pytest.raises(IncompatibleAnchorError, match="ApplicationService"):
        construct(graph, SOURCE, "bp-investigate", profile, "c1")


def test_same_profile_applies_to_another_application_service(graph, profile):
    claims = construct(graph, SOURCE, "svc-claims", profile, "c1")
    policy = construct(graph, SOURCE, "svc-policy", profile, "c2")

    assert policy["anchor"]["ea_reference"]["concept_id"] == "svc-policy"
    assert policy["operational_requirements"][0]["ea_reference"]["concept_id"] == "svc-policy"
    assert served_processes(policy) == [
        {"element_id": "bp-register-policy", "relationship_id": "rel-policy"},
    ]
    assert policy != claims


def test_all_directly_served_business_processes_are_included(graph, profile):
    skeleton = construct(graph, SOURCE, "svc-claims", profile, "c1")

    # Excludes the BusinessFunction, the Flow to Pay, and the incoming Serving from Register.
    assert served_processes(skeleton) == [
        {"element_id": "bp-investigate", "relationship_id": "rel-investigate"},
        {"element_id": "bp-notify", "relationship_id": "rel-notify"},
        {"element_id": "bp-validate", "relationship_id": "rel-validate"},
    ]

def test_component_level_serving_does_not_imply_service_exposure(graph, profile):
    skeleton = construct(graph, SOURCE, "svc-claims", profile, "c1")

    served_ids = {
        entry["element_id"] for entry in served_processes(skeleton)
    }

    assert "bp-archive" not in served_ids
    assert "comp-claims" not in served_ids
    assert "rel-comp-archive" not in json.dumps(skeleton)

def test_realizing_components_are_included(graph, profile):
    skeleton = construct(graph, SOURCE, "svc-claims", profile, "c1")

    assert skeleton["architectural_context"]["realizing_components"] == [
        {
            "element_id": "comp-claims",
            "relationship_id": "rel-realizes",
        },
    ]

def test_missing_realizing_component_creates_information_gap(graph, profile):
    skeleton = construct(graph, SOURCE, "svc-policy", profile, "c2")

    assert skeleton["architectural_context"]["realizing_components"] == []

    assert any(
        gap["kind"] == "missing_ea_context"
        and gap["context"] == "realizing_components"
        and gap["status"] == "unresolved"
        for gap in skeleton["information_gaps"]
    )

def test_missing_operational_data_creates_no_service_instance(graph, profile):
    skeleton = construct(graph, SOURCE, "svc-claims", profile, "c1")

    # Only requirements: no instance section, and the requirement carries no
    # instance data, just an unresolved identity binding.
    assert set(skeleton) == {
        "construction_id", "constructor_version", "source", "purpose_profile", "anchor",
        "operational_requirements", "attribute_schemas", "architectural_context",
        "behavior", "information_gaps",
    }
    (requirement,) = skeleton["operational_requirements"]
    assert set(requirement) == {"type", "ea_reference", "identity_binding"}
    assert requirement["identity_binding"] == "unresolved"
    assert skeleton["information_gaps"]
    assert all(gap["status"] == "unresolved" for gap in skeleton["information_gaps"])


def test_repeated_construction_is_identical(graph, profile):
    first = construct(graph, SOURCE, "svc-claims", profile, "c1")
    second = construct(graph, SOURCE, "svc-claims", profile, "c1")

    assert json.dumps(first, indent=2) == json.dumps(second, indent=2)


def test_repeated_cli_runs_write_identical_files(tmp_path, monkeypatch):
    scope = {
        "source": {"model_id": "model-1", "sha256": "abc"},
        "selection": {"start_element_id": "svc-claims", "rule_set": "rules.yml",
                      "rule_set_sha256": "def"},
        "elements": [
            {"id": e.id, "type": type(e).__name__, "name": e.name} for e in ELEMENTS
        ],
        "relationships": [
            {"id": r.id, "type": r.type, "source_id": r.source_id, "target_id": r.target_id}
            for r in RELATIONSHIPS
        ],
    }
    scope_path = tmp_path / "selected-scope.json"
    scope_path.write_text(json.dumps(scope))

    outputs = []
    for run in (1, 2):
        out = tmp_path / f"skeleton-{run}.json"
        monkeypatch.setattr(sys, "argv", ["construct_dto.py", "--scope", str(scope_path),
                                          "--output", str(out)])
        construct_dto.main()
        outputs.append(out.read_bytes())

    assert outputs[0] == outputs[1]
    assert json.loads(outputs[0])["source"]["selected_scope"] == "selected-scope.json"
