"""Run the existing DTO pipeline for one experimental condition, and compare two conditions.

A condition is one EA model run through the unchanged pipeline: scope
selection (selection.traversal), skeleton construction (construction),
event ingestion (ingest_events.ingest) and service health interpretation
(interpreters.service_health). Only the model differs between conditions.

compare_conditions() looks only at the two conditions' outputs. It is given
no experiment metadata, so what it reports is what the outputs show.
"""

import json
from dataclasses import asdict
from pathlib import Path

from archimate.archi_file import load_model
from archimate.model import EAGraph
from construction.constructor import construct, describe_inputs
from construction.profile import load_profile
from ingest_events import ingest, read_events
from interpreters.registry import COMPLETED, dispatch
from interpreters.service_health import UNRESOLVED
from runtime.binding import load_binding
from runtime.evidence import EvidenceStore
from runtime.service_instance import ServiceInstanceRegistry
from runtime.state import StateHistory
from runtime.validator import BindingValidator
from selection.rules import load_rules
from selection.scope_file import build_scope_json, load_ea_graph
from selection.traversal import traverse

ATTRIBUTE = "health_status"


def write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def construct_condition(model_path, settings, out_dir, prefix):
    """Activities 1 and 2 on model_path: purpose-driven scope selection and DTO
    skeleton construction, written to <prefix>-selected-scope.json and
    <prefix>-dto-skeleton.json. Purpose-independent: the purpose profile,
    traversal rules and anchor come from settings.

    Returns (scope, skeleton, graph, scope_data)."""
    out_dir = Path(out_dir)
    anchor_id = settings["anchor"]["id"]
    rules_path = Path(settings["traversal_rules"])
    profile_path = Path(settings["purpose_profile"])
    scope_path = out_dir / f"{prefix}-selected-scope.json"

    # 1. Purpose-driven scope selection, as find_connected_nodes.py --traversal-rule --json.
    config, rules = load_rules(rules_path)
    model, nodes, relationships = load_model(model_path)
    if anchor_id not in nodes:
        raise ValueError(f"Anchor {anchor_id} is not in {model_path}")
    traversal = traverse(nodes, relationships, [anchor_id], rules, 0)
    scope = build_scope_json(model, nodes, traversal, model_path, anchor_id, config, rules_path, 0)
    write_json(scope_path, scope)

    # 2. DTO skeleton, as construct_dto.py.
    profile = load_profile(profile_path)
    elements, rels, scope_data = load_ea_graph(scope_path)
    graph = EAGraph(elements, rels)
    inputs = describe_inputs(scope_path, scope_data, profile_path)
    skeleton = construct(graph, scope_data["source"], anchor_id, profile,
                         profile.id.replace("_", "-"), inputs)
    write_json(out_dir / f"{prefix}-dto-skeleton.json", skeleton)
    return scope, skeleton, graph, scope_data


def run_condition(model_path, settings, out_dir, prefix):
    """Run the pipeline on model_path and write <prefix>-*.json to out_dir.

    settings: the experiment's construction section (traversal_rules,
    purpose_profile, anchor, binding, events, as_of), paths relative to the
    working directory. Returns the outputs as dicts, keyed like the files."""
    out_dir = Path(out_dir)
    paths = {name: out_dir / f"{prefix}-{name}.json"
             for name in ("selected-scope", "dto-skeleton", "evidence", "interpretations")}
    scope, skeleton, graph, scope_data = construct_condition(model_path, settings, out_dir, prefix)

    # 3. Operational representation, as ingest_events.py.
    binding = load_binding(settings["binding"])
    validator = BindingValidator(binding, scope_data, skeleton)
    registry, store, history = ServiceInstanceRegistry(), EvidenceStore(), StateHistory()
    rejected = []
    for event in read_events(settings["events"]):
        try:
            ingest(event, validator, registry, store, history)
        except ValueError as e:
            rejected.append({"error": str(e), "raw_event": event})
    as_of = settings["as_of"]
    evidence = {
        "binding_id": binding.id,
        "events": Path(settings["events"]).name,
        "service_instances": [asdict(service) for service in registry],
        "evidence": [asdict(record) for record in store],
        "state_assertions": [asdict(assertion) for assertion in history],
        "state_contradictions": history.contradictions(),
        "rejected": rejected,
        # The anchor's reconstructed state at the interpretation time.
        "state_at_as_of": [asdict(history.get_state(service.id, as_of, as_of, ATTRIBUTE))
                           for service in registry],
    }
    write_json(paths["evidence"], evidence)

    # 4. The interpreter the skeleton declares, through the explicit registry.
    run = dispatch(skeleton, graph, {"service_instances": list(registry),
                                     "state_history": history}, as_of)
    if run["status"] != COMPLETED:
        raise ValueError(f"Interpretation not performed: {run['reason']}")
    records = run["records"]
    interpretations = {
        "interpreter": run["interpreter"],
        "interpreter_version": run["interpreter_version"],
        "purpose_profile": skeleton["purpose_profile"]["id"],
        "purpose_profile_version": skeleton["purpose_profile"]["version"],
        "input": paths["evidence"].name,
        "as_of": as_of,
        "interpretations": [asdict(record) for record in records],
    }
    write_json(paths["interpretations"], interpretations)

    return {"selected-scope": scope, "dto-skeleton": skeleton,
            "evidence": evidence, "interpretations": interpretations}


def _model_concepts(model_path):
    _, nodes, _ = load_model(model_path)
    return nodes


def _ids(items):
    return sorted(item["id"] for item in items)


def _diff(reference, experimental):
    reference, experimental = set(reference), set(experimental)
    return {"only_in_reference": sorted(reference - experimental),
            "only_in_experimental": sorted(experimental - reference),
            "in_both": sorted(reference & experimental)}


def _findings(interpretations):
    """(target EA id -> supporting relationship id) of potentially_exposed
    findings, and the unresolved records, per status."""
    exposed, unresolved = {}, []
    for record in interpretations["interpretations"]:
        if record["type"] == UNRESOLVED:
            unresolved.append(record["id"])
        else:
            exposed[record["target_ea_id"]] = {
                "type": record["type"],
                "status": record["status"],
                "supporting_relationship_id": record["supporting_relationship_id"],
            }
    return exposed, unresolved


def compare_conditions(reference_model, experimental_model, reference, experimental):
    """What differs between two conditions' models and pipeline outputs."""
    ref_nodes = _model_concepts(reference_model)
    exp_nodes = _model_concepts(experimental_model)
    changed = sorted(i for i in set(ref_nodes) & set(exp_nodes) if ref_nodes[i] != exp_nodes[i])

    ref_scope, exp_scope = reference["selected-scope"], experimental["selected-scope"]
    ref_skel, exp_skel = reference["dto-skeleton"], experimental["dto-skeleton"]
    ref_exposed, ref_unresolved = _findings(reference["interpretations"])
    exp_exposed, exp_unresolved = _findings(experimental["interpretations"])

    def served(skeleton):
        return [e["element_id"] for e in skeleton["architectural_context"]["directly_served_processes"]]

    def gaps(skeleton):
        return [{k: v for k, v in g.items() if k != "id"} for g in skeleton["information_gaps"]]

    def anchor_state(evidence):
        return [{"subject_id": s["subject_id"], "value": s["value"], "coverage": s["coverage"]}
                for s in evidence["state_at_as_of"]]

    common = sorted(set(ref_exposed) & set(exp_exposed))
    return {
        "ea_model": {
            "reference_sha256": ref_scope["source"]["sha256"],
            "experimental_sha256": exp_scope["source"]["sha256"],
            "concepts": {
                "only_in_reference": sorted(set(ref_nodes) - set(exp_nodes)),
                "only_in_experimental": sorted(set(exp_nodes) - set(ref_nodes)),
                "in_both_count": len(set(ref_nodes) & set(exp_nodes)),
                "changed_in_both": changed,
            },
        },
        "selected_scope": {
            "elements": _diff(_ids(ref_scope["elements"]), _ids(exp_scope["elements"])),
            "relationships": _diff(_ids(ref_scope["relationships"]),
                                   _ids(exp_scope["relationships"])),
        },
        "dto_skeleton": {
            "directly_served_processes": _diff(served(ref_skel), served(exp_skel)),
            "information_gaps": {"reference": gaps(ref_skel), "experimental": gaps(exp_skel),
                                 "unchanged": gaps(ref_skel) == gaps(exp_skel)},
        },
        "operational_state": {
            "reference": anchor_state(reference["evidence"]),
            "experimental": anchor_state(experimental["evidence"]),
            "evidence_unchanged": reference["evidence"]["evidence"] == experimental["evidence"]["evidence"],
        },
        "exposure_findings": {
            # Established in the reference, but not in the experimental
            # condition: no supporting relationship is left in its scope. This
            # is absence of a finding, not a finding of non-exposure.
            "no_longer_established": [
                {"target_ea_id": t, "reference": ref_exposed[t], "experimental": None}
                for t in sorted(set(ref_exposed) - set(exp_exposed))],
            "newly_established": [
                {"target_ea_id": t, "reference": None, "experimental": exp_exposed[t]}
                for t in sorted(set(exp_exposed) - set(ref_exposed))],
            "unchanged": [t for t in common if ref_exposed[t] == exp_exposed[t]],
            "changed": [{"target_ea_id": t, "reference": ref_exposed[t],
                         "experimental": exp_exposed[t]}
                        for t in common if ref_exposed[t] != exp_exposed[t]],
            "unresolved": {"reference": ref_unresolved, "experimental": exp_unresolved},
        },
    }
