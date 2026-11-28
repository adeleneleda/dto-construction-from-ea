"""Tests for the second purpose (process_performance) and the minimal construction
generalisation of Checkpoint 6A: context-based applicability, attribute
semantics and explicit interpreter dispatch.

Synthetic models use invented identifiers, so nothing depends on ArchiSurance
ids; the ArchiSurance construction is checked separately against values stated
here from inspection of the model.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from archimate.model import ApplicationService, BusinessProcess, EAGraph, EARelationship
from construction.constructor import IncompatibleAnchorError, construct
from construction.profile import load_profile
from experiments.conditions import construct_condition
from interpreters.registry import (
    COMPLETED, MISSING_RUNTIME_INPUT, NOT_IMPLEMENTED, REGISTRY, UNKNOWN_INTERPRETER, WRONG_KIND,
    InterpreterEntry, OPERATIONAL, dispatch,
)
from interpreters.service_health import InterpretationError, interpret
from fingerprint import sha256_of
from selection.rules import load_rules
from selection.traversal import traverse

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "purpose_profiles/process_performance.yml"
RULES = ROOT / "traversal-rules-process-performance.yml"
MODEL = ROOT / "ArchiSurance.archimate"
EXP05 = ROOT / "output/experiments/exp-05-process-performance-construction"
EXP01 = ROOT / "output/experiments/exp-01-removed-serving-relationship"
SOURCE = {"model_id": "model-1"}


@pytest.fixture(scope="module")
def profile():
    return load_profile(PROFILE)


def graph(children, parent="bp-parent", extra=()):
    elements = {e.id: e for e in [BusinessProcess(parent, "Parent"),
                                  *[BusinessProcess(c, c) for c in children], *extra]}
    rels = {f"rel-{c}": EARelationship(f"rel-{c}", "CompositionRelationship", parent, c)
            for c in children}
    return EAGraph(elements, rels)


# --- Profile schema ------------------------------------------------------------------

def test_profile_declares_a_different_purpose(profile):
    assert (profile.id, profile.version, profile.anchor_type) == (
        "process_performance", "1.0", "BusinessProcess")
    assert profile.behavior.interpreter == "process_performance"
    (op,) = profile.operational_types
    assert (op.type, op.corresponds_to) == ("ProcessExecution", "context:constituent_processes")


def _write(tmp_path, change):
    raw = yaml.safe_load(PROFILE.read_text())
    change(raw)
    path = tmp_path / "profile.yml"
    path.write_text(yaml.safe_dump(raw))
    return path


@pytest.mark.parametrize("change, message", [
    (lambda r: r["operational_types"][0].update(corresponds_to="context:undeclared"),
     "names no context"),
    (lambda r: r["operational_types"][0].update(corresponds_to="everything"), "must be one of"),
    (lambda r: r["attribute_schemas"][0]["attributes"][4].pop("derived_from"),
     "must name derived_from"),
    (lambda r: r["attribute_schemas"][0]["attributes"][1].update(derived_from=["completed_at"]),
     "only allowed for kind 'derived'"),
    (lambda r: r["attribute_schemas"][0]["attributes"][4].update(derived_from=["finished_at"]),
     "unknown attributes"),
    (lambda r: r["attribute_schemas"][0]["attributes"][0].update(kind="computed"),
     "must be one of"),
    (lambda r: r["binding_requirements"][0].update(target="context:nothing"), "names no context"),
])
def test_invalid_profiles_are_refused(tmp_path, change, message):
    with pytest.raises(ValueError, match=message):
        load_profile(_write(tmp_path, change))


# --- Derivation on synthetic models ---------------------------------------------------

def test_one_execution_requirement_per_constituent(profile):
    skeleton = construct(graph(["bp-a", "bp-b", "bp-c"]), SOURCE, "bp-parent", profile, "c")
    assert [(r["type"], r["ea_reference"]["concept_id"], r["applies_via"])
            for r in skeleton["operational_requirements"]] == [
        ("ProcessExecution", c, {"context": "constituent_processes", "relationship_id": f"rel-{c}"})
        for c in ("bp-a", "bp-b", "bp-c")]
    assert all(r["identity_binding"] == "unresolved" for r in skeleton["operational_requirements"])


def test_anchor_gets_no_execution_requirement(profile):
    skeleton = construct(graph(["bp-a"]), SOURCE, "bp-parent", profile, "c")
    assert "bp-parent" not in {r["ea_reference"]["concept_id"]
                               for r in skeleton["operational_requirements"]}


def test_identity_gap_per_constituent_and_shared_lifecycle_gaps(profile):
    skeleton = construct(graph(["bp-a", "bp-b"]), SOURCE, "bp-parent", profile, "c")
    assert [(g["kind"], g.get("target"), g.get("attribute"))
            for g in skeleton["information_gaps"]] == [
        ("missing_identity_binding", "bp-a", None),
        ("missing_identity_binding", "bp-b", None),
        ("missing_observation_source", None, "started_at"),
        ("unverified_event_semantics", None, "started_at"),
        ("unverified_event_semantics", None, "completed_at"),
        ("missing_correlation_binding", None, "process_execution_id")]
    assert [g["id"] for g in skeleton["information_gaps"]] == [f"GAP0{i}" for i in range(1, 7)]


def test_process_without_constituents_reports_missing_context(profile):
    skeleton = construct(graph([]), SOURCE, "bp-parent", profile, "c")
    assert skeleton["operational_requirements"] == []
    assert skeleton["information_gaps"][-1]["kind"] == "missing_ea_context"
    assert skeleton["information_gaps"][-1]["context"] == "constituent_processes"
    assert not any(g["kind"] == "missing_identity_binding" for g in skeleton["information_gaps"])


def test_attribute_semantics_are_derived(profile):
    skeleton = construct(graph(["bp-a"]), SOURCE, "bp-parent", profile, "c")
    (schema,) = skeleton["attribute_schemas"]
    by_name = {a["name"]: a for a in schema["attributes"]}
    assert schema["target_type"] == "ProcessExecution"
    assert by_name["process_execution_id"]["kind"] == "identity"
    assert {by_name[n]["kind"] for n in ("started_at", "completed_at")} == {"observed"}
    assert by_name["duration_seconds"] == {
        "name": "duration_seconds", "datatype": "number", "evidence_required": False,
        "kind": "derived", "unit": "seconds", "required": False,
        "derived_from": ["started_at", "completed_at"]}
    assert by_name["completed_at"]["required"] is False


def test_application_service_anchor_is_incompatible(profile):
    g = graph(["bp-a"], extra=[ApplicationService("svc", "Service")])
    with pytest.raises(IncompatibleAnchorError):
        construct(g, SOURCE, "svc", profile, "c")


def test_service_exposure_skeleton_format_is_unchanged():
    """No optional attribute semantics are written for a profile that declares none."""
    skeleton = json.loads((EXP01 / "reference-dto-skeleton.json").read_text())
    (attribute,) = skeleton["attribute_schemas"][0]["attributes"]
    assert set(attribute) == {"name", "datatype", "allowed_values", "evidence_required"}
    assert all("applies_via" not in r for r in skeleton["operational_requirements"])


# --- Traversal ------------------------------------------------------------------------

def _nodes(ids, rels):
    nodes = {i: {"id": i, "name": i, "type": "BusinessProcess", "documentation": None,
                 "properties": {}} for i in ids}
    return nodes, [{"id": f"{s}>{t}", "type": "CompositionRelationship", "source": s,
                    "target": t, "name": "", "documentation": None, "properties": {}}
                   for s, t in rels]


@pytest.mark.parametrize("expand, selected", [(False, ["a", "b"]), (True, ["a", "b", "c"])])
def test_decomposition_depth_follows_the_rule(expand, selected):
    _, rules = load_rules(RULES)
    rules = [{**r, "expand": expand} for r in rules]
    nodes, rels = _nodes(["p", "a", "b", "c"], [("p", "a"), ("p", "b"), ("a", "c")])
    traversal = traverse(nodes, rels, ["p"], rules, 0)
    assert sorted(set(traversal.level_of) - {"p"}) == selected


def test_repeated_visits_terminate():
    _, rules = load_rules(RULES)
    rules = [{**r, "expand": True} for r in rules]
    nodes, rels = _nodes(["p", "a", "b"], [("p", "a"), ("a", "b"), ("b", "a"), ("b", "p")])
    traversal = traverse(nodes, rels, ["p"], rules, 0)
    assert sorted(traversal.level_of) == ["a", "b", "p"]


def test_parents_and_other_relationships_are_not_followed():
    _, rules = load_rules(RULES)
    nodes, rels = _nodes(["grandparent", "p", "a"], [("grandparent", "p"), ("p", "a")])
    traversal = traverse(nodes, rels, ["p"], rules, 0)
    assert sorted(traversal.level_of) == ["a", "p"]


# --- ArchiSurance construction ----------------------------------------------------------

HANDLE_CLAIM = "id-46608"
CONSTITUENTS = ["id-46294", "id-46627", "id-46641", "id-46643", "id-46659"]


@pytest.fixture(scope="module")
def archisurance(tmp_path_factory):
    settings = {"purpose_profile": PROFILE, "traversal_rules": RULES,
                "anchor": {"id": HANDLE_CLAIM}}
    return construct_condition(MODEL, settings, tmp_path_factory.mktemp("pp"), "pp")


def test_handle_claim_scope(archisurance):
    scope, skeleton, _, _ = archisurance
    assert sorted(e["id"] for e in scope["elements"]) == sorted([HANDLE_CLAIM, *CONSTITUENTS])
    rels = scope["relationships"]
    assert {r["type"] for r in rels} == {"CompositionRelationship"}
    assert all(r["source_id"] == HANDLE_CLAIM for r in rels)
    assert sorted(r["target_id"] for r in rels) == CONSTITUENTS
    assert not {"id-46632", "id-46329", "id-46879", "id-46903", "id-46868", "id-46909"} & {
        e["id"] for e in scope["elements"]}


def test_handle_claim_skeleton(archisurance):
    scope, skeleton, _, _ = archisurance
    assert skeleton["anchor"]["ea_reference"]["concept_id"] == HANDLE_CLAIM
    assert [r["ea_reference"]["concept_id"] for r in skeleton["operational_requirements"]] == \
        CONSTITUENTS
    assert skeleton["behavior"]["interpreter"] == "process_performance"
    assert skeleton["source"]["model_sha256"] == scope["source"]["sha256"]
    assert skeleton["purpose_profile"]["id"] == "process_performance"


def test_construction_is_deterministic(archisurance, tmp_path):
    settings = {"purpose_profile": PROFILE, "traversal_rules": RULES,
                "anchor": {"id": HANDLE_CLAIM}}
    scope, skeleton, _, _ = construct_condition(MODEL, settings, tmp_path, "pp")
    assert (scope, skeleton) == archisurance[:2]


# --- Interpreter dispatch -----------------------------------------------------------------

def test_declared_but_unimplemented_capability_is_reported(archisurance, monkeypatch):
    # process_performance is implemented since Checkpoint 6B; the not-implemented
    # path is kept for any declared capability without an implementation.
    _, skeleton, g, _ = archisurance
    monkeypatch.setitem(REGISTRY, "process_performance", InterpreterEntry(
        "process_performance", OPERATIONAL, None, None, "declared only"))
    run = dispatch(skeleton, g, {}, None)
    assert run["status"] == NOT_IMPLEMENTED
    assert run["interpreter"] == "process_performance"
    assert run["records"] == [] and run["interpreter_version"] is None


def test_construction_only_dispatch_is_refused_not_empty(archisurance):
    """Without its operational representation the implemented interpreter is not run
    (no empty 'completed' result) and nothing is substituted."""
    _, skeleton, g, _ = archisurance
    run = dispatch(skeleton, g, {"service_instances": [], "state_history": None}, None)
    assert run["status"] == MISSING_RUNTIME_INPUT
    assert run["interpreter"] == "process_performance" and run["records"] == []


@pytest.mark.parametrize("interpreter, status", [
    ("no_such_interpreter", UNKNOWN_INTERPRETER),
    ("dependency_conformance", WRONG_KIND),
])
def test_dispatch_refuses_instead_of_substituting(archisurance, interpreter, status):
    _, skeleton, g, _ = archisurance
    other = {**skeleton, "behavior": {**skeleton["behavior"], "interpreter": interpreter}}
    run = dispatch(other, g, {}, None)
    assert run["status"] == status and run["records"] == []


def test_service_health_is_dispatched_for_service_exposure():
    skeleton = json.loads((EXP01 / "reference-dto-skeleton.json").read_text())
    run = dispatch(skeleton, None, {"service_instances": [], "state_history": None}, None)
    assert (run["status"], run["interpreter"]) == (COMPLETED, "service_health")


def test_service_health_refuses_another_purpose(archisurance):
    _, skeleton, g, _ = archisurance
    with pytest.raises(InterpretationError):
        interpret(None, None, g, skeleton["behavior"])


def test_registry_is_explicit():
    assert {i: (e.kind, e.run is not None) for i, e in REGISTRY.items()} == {
        "service_health": ("operational", True),
        "process_performance": ("operational", True),
        "dependency_conformance": ("feedback", False),
    }


# --- Experiment -----------------------------------------------------------------------------

def test_exp05_is_reproducible(tmp_path):
    """exp-05 is the Checkpoint 6A record and stays committed unchanged. Rerun with the
    Checkpoint 6B implementation, every construction artefact and the manifest are
    byte-identical; the only differences are legitimate and checked exactly:
    the process_performance dispatch status (implemented since 6B, so a
    construction-only call reports missing_runtime_input instead of not_implemented)
    and the source fingerprints of the two extended mechanisms."""
    process = subprocess.run(
        [sys.executable, "run_process_construction_experiment.py",
         "experiments/exp-05-process-performance-construction.yml", "--output-dir", str(tmp_path)],
        cwd=ROOT, capture_output=True, text=True)
    assert "27/28 expected outcome(s) met" in process.stdout
    assert process.returncode == 1
    assert process.stderr.strip() == \
        "error: expected outcomes not met: process-performance: dispatch status"
    committed = sorted(p.name for p in EXP05.iterdir())
    assert sorted(p.name for p in tmp_path.iterdir()) == committed
    changed = {"construction-evaluation.json", "cross-purpose-construction-comparison.json",
               "cross-purpose-construction-comparison.md"}
    for name in set(committed) - changed:
        assert (tmp_path / name).read_bytes() == (EXP05 / name).read_bytes(), name

    old = json.loads((EXP05 / "construction-evaluation.json").read_text())
    new = json.loads((tmp_path / "construction-evaluation.json").read_text())
    differing = [n["check"] for o, n in zip(old["checks"], new["checks"]) if o != n]
    assert differing == ["process-performance: dispatch status"]
    check = next(c for c in new["checks"] if c["check"] == differing[0])
    assert (check["expected"], check["observed"]) == ("not_implemented", MISSING_RUNTIME_INPUT)
    assert {**new["registered_interpreters"], "process_performance": None} == \
        {**old["registered_interpreters"], "process_performance": None}

    old = json.loads((EXP05 / "cross-purpose-construction-comparison.json").read_text())
    new = json.loads((tmp_path / "cross-purpose-construction-comparison.json").read_text())
    assert new["dispatch"]["process-performance"]["status"] == MISSING_RUNTIME_INPUT
    assert new["dispatch"]["service-exposure"] == old["dispatch"]["service-exposure"]
    mechanisms_changed = sorted(p for p in old["reuse"]["mechanisms"]
                                if old["reuse"]["mechanisms"][p] != new["reuse"]["mechanisms"][p])
    assert mechanisms_changed == ["construction/constructor.py", "interpreters/registry.py"]
    for p in mechanisms_changed:   # the recorded fingerprint identifies the evaluated file
        assert new["reuse"]["mechanisms"][p]["sha256"] == sha256_of(ROOT / p)

    def outcomes(c):
        return {**c, "dispatch": None, "reuse": {**c["reuse"], "mechanisms": None}}
    assert outcomes(new) == outcomes(old)
