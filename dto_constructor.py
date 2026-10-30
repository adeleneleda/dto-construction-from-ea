"""Construct a DTO skeleton from a selected EA scope and a purpose profile.

The skeleton states requirements (operational types, attribute schemas,
bindings, interpreter configuration); it holds no operational instances.
Only the already selected subgraph is used: context the selection did not
include is reported as an information gap, never looked up elsewhere.

Usage:
    python dto_constructor.py
    python dto_constructor.py --profile purpose_profiles/service_exposure.yml \\
        --scope selected-scope.json --construction-id q2-service-exposure
"""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from ea_model import EAGraph, EAReference
from find_connected_nodes import sha256_of
from load_ea_graph import DEFAULT_JSON as DEFAULT_SCOPE, load_ea_graph
from purpose_profile import DEFAULT_PROFILE, load_profile

DEFAULT_OUTPUT = "dto-skeleton.json"
# Bump when the way skeletons are constructed changes, so older ones can be told apart.
CONSTRUCTOR_VERSION = "1.0"


class UnresolvedReferenceError(ValueError):
    """An EA reference cannot be resolved within the selected scope."""


class IncompatibleAnchorError(ValueError):
    """The purpose profile does not apply to the anchor's ArchiMate type."""


def make_ea_reference(graph, source, concept_id):
    """Reference a concept in the source model; it must be in the selected scope."""
    model_id = source.get("model_id")
    if not model_id:
        raise UnresolvedReferenceError("Selected scope has no source.model_id to reference")
    if concept_id not in graph.elements:
        raise UnresolvedReferenceError(f"{concept_id} is not in the selected scope")
    return EAReference(model_id=model_id, concept_id=concept_id)


def resolve_relationship(graph, from_id, requirement):
    """Elements meeting a required EA relationship, each with the relationship
    that establishes it, sorted by element then relationship ID."""
    if requirement.direction == "outgoing":
        rels = graph.get_outgoing_relationships(from_id, requirement.type)
        ends = [(rel, rel.target_id) for rel in rels]
    else:
        rels = graph.get_incoming_relationships(from_id, requirement.type)
        ends = [(rel, rel.source_id) for rel in rels]
    return sorted(
        ({"element_id": element_id, "relationship_id": rel.id}
         for rel, element_id in ends
         if type(graph.get_element(element_id)).__name__ == requirement.target_type),
        key=lambda entry: (entry["element_id"], entry["relationship_id"]),
    )


def describe_inputs(scope_path, scope_data, profile_path):
    """Fingerprints of everything a skeleton is built from, so it can be reproduced."""
    source = scope_data.get("source", {})
    selection = scope_data.get("selection", {})
    return {
        "source": {
            "model_id": source.get("model_id"),
            "model_sha256": source.get("sha256"),
            "selected_scope": Path(scope_path).name,
            "selected_scope_sha256": sha256_of(scope_path),
            "traversal_rules": selection.get("rule_set"),
            "traversal_rules_sha256": selection.get("rule_set_sha256"),
        },
        "purpose_profile": {
            "file": Path(profile_path).name,
            "sha256": sha256_of(profile_path),
        },
    }


def construct(graph, source, anchor_id, profile, construction_id, inputs=None):
    """inputs: fingerprints from describe_inputs(), recorded in the skeleton as-is."""
    inputs = inputs or {}
    # 1. Find the anchor in the selected scope.
    if anchor_id not in graph.elements:
        raise UnresolvedReferenceError(f"Anchor {anchor_id} is not in the selected scope; "
                                       "re-run the selection rather than widening it here")
    anchor = graph.get_element(anchor_id)

    # 2. Validate that the profile applies to the anchor.
    anchor_type = type(anchor).__name__
    if anchor_type != profile.anchor_type:
        raise IncompatibleAnchorError(
            f"Profile {profile.id} needs an anchor of type {profile.anchor_type}, "
            f"but {anchor_id} is of type {anchor_type}")

    # 3. Create the EA reference.
    anchor_ref = make_ea_reference(graph, source, anchor_id)
    references = {"anchor": anchor_ref}

    # 4. Resolve the architectural relationship requirements against the graph.
    architectural_context = {}
    unresolved_context = []
    for requirement in profile.behavior.required_ea_relationships:
        from_id = references[requirement.from_].concept_id
        ids = resolve_relationship(graph, from_id, requirement)
        architectural_context[requirement.context_key] = ids
        if not ids:
            unresolved_context.append(requirement.context_key)

    # 5. Operational-type and attribute-schema requirements.
    operational_requirements = [
        {
            "type": op.type,
            "ea_reference": asdict(references[op.corresponds_to]),
            "identity_binding": "unresolved" if op.requires_verified_identity else "not_required",
        }
        for op in profile.operational_types
    ]
    attribute_schemas = [
        {
            "target_type": schema.target_type,
            "attributes": [
                {
                    "name": attr.name,
                    "datatype": attr.datatype,
                    **({"allowed_values": list(attr.allowed_values)} if attr.allowed_values else {}),
                    "evidence_required": attr.evidence_required,
                }
                for attr in schema.attributes
            ],
        }
        for schema in profile.attribute_schemas
    ]

    # 6. Information gaps: nothing binds the profile's requirements to runtime
    #    sources yet, and any required EA context the selection did not contain.
    gaps = []
    for req in profile.binding_requirements:
        gap = {"kind": req.kind, "requirement": req.name}
        if req.target:
            gap["target"] = references[req.target].concept_id
        if req.attribute:
            gap["attribute"] = req.attribute
        gaps.append(gap)
    gaps += [{"kind": "missing_ea_context", "context": key} for key in unresolved_context]
    information_gaps = [{"id": f"GAP{i:02d}", **gap, "status": "unresolved"}
                        for i, gap in enumerate(gaps, start=1)]

    # 7. Interpreter configuration; it reads the resolved EA identifiers from
    #    anchor and architectural_context.
    behavior = {
        "interpreter": profile.behavior.interpreter,
        "on_state": profile.behavior.on_state,
        "interpretation": profile.behavior.interpretation,
        "limitations": list(profile.behavior.limitations),
    }

    return {
        "construction_id": construction_id,
        "constructor_version": CONSTRUCTOR_VERSION,
        "source": inputs.get("source", {}),
        "purpose_profile": {"id": profile.id, "version": profile.version,
                            **inputs.get("purpose_profile", {})},
        "anchor": {"ea_reference": asdict(anchor_ref)},
        "operational_requirements": operational_requirements,
        "attribute_schemas": attribute_schemas,
        "architectural_context": architectural_context,
        "behavior": behavior,
        "information_gaps": information_gaps,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default=DEFAULT_PROFILE,
                        help=f"purpose profile YAML (default: purpose_profiles/{DEFAULT_PROFILE.name})")
    parser.add_argument("--scope", default=DEFAULT_SCOPE,
                        help=f"selected-scope JSON from find_connected_nodes.py (default: {DEFAULT_SCOPE})")
    parser.add_argument("--anchor",
                        help="ID of the anchor element (default: the scope's start element)")
    parser.add_argument("--construction-id",
                        help="ID for this construction (default: the profile id, e.g. service-exposure)")
    parser.add_argument("--output", default=DEFAULT_OUTPUT,
                        help=f"where to write the skeleton (default: {DEFAULT_OUTPUT})")
    args = parser.parse_args()

    profile = load_profile(args.profile)
    elements, relationships, data = load_ea_graph(args.scope)
    graph = EAGraph(elements, relationships)

    anchor_id = args.anchor or data.get("selection", {}).get("start_element_id")
    if not anchor_id:
        parser.error("no --anchor given and the scope has no selection.start_element_id")
    construction_id = args.construction_id or profile.id.replace("_", "-")

    inputs = describe_inputs(args.scope, data, args.profile)
    try:
        skeleton = construct(graph, data.get("source", {}), anchor_id, profile,
                             construction_id, inputs)
    except ValueError as e:
        parser.exit(1, f"error: {e}\n")

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(skeleton, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"Wrote DTO skeleton {construction_id} ({profile.id} v{profile.version}, "
          f"anchor {anchor_id}) to {args.output}")
    gaps = skeleton["information_gaps"]
    if gaps:
        print(f"{len(gaps)} information gap(s): "
              + ", ".join(f"{g['id']} {g['kind']}" for g in gaps))


if __name__ == "__main__":
    main()
