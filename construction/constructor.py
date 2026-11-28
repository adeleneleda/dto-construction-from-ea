"""Construct a DTO skeleton from a selected EA scope and a purpose profile.

The skeleton states requirements (operational types, attribute schemas,
bindings, interpreter configuration); it holds no operational instances.
Only the already selected subgraph is used: context the selection did not
include is reported as an information gap, never looked up elsewhere.
"""

from dataclasses import asdict
from pathlib import Path

from archimate.model import EAReference
from construction.profile import CONTEXT_PREFIX
from fingerprint import content_fingerprint, sha256_of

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


def applicability_by_element(entries):
    """[(element ID, provenance)] with one entry per element, in context order.

    A context may reach the same element through several relationships (e.g.
    two composition relationships between the same processes). Requirements
    and gaps apply per element, so the element is listed once; every
    relationship that establishes it is kept as provenance. relationship_id
    is the first (sorted) one, as before; relationship_ids is added only when
    there are several, so skeletons without repeats are unchanged."""
    by_element = {}
    for entry in entries:
        by_element.setdefault(entry["element_id"], []).append(entry["relationship_id"])
    result = []
    for element_id, rel_ids in by_element.items():
        rel_ids = sorted(set(rel_ids))
        via = {"relationship_id": rel_ids[0]}
        if len(rel_ids) > 1:
            via["relationship_ids"] = rel_ids
        result.append((element_id, via))
    return result


# Source files that determine how a skeleton is constructed (Activities 1 and 2).
CONSTRUCTION_SOURCES = ("construction/constructor.py", "construction/profile.py",
                        "selection/traversal.py", "selection/rules.py",
                        "selection/scope_file.py", "archimate/archi_file.py",
                        "archimate/model.py", "experiments/conditions.py")


def construction_implementation(root=None):
    """Which construction implementation produced a skeleton, for experiment manifests.

    CONSTRUCTOR_VERSION is deliberately left unchanged when the constructor is
    extended compatibly (it is written into every skeleton, and changing it
    would alter historical outputs). The version alone therefore does not
    identify the implementation; this record adds the sha256 of each
    construction source file, a combined fingerprint over them, and the git
    commit and working-tree state when available. It is recorded in new
    manifests only, never written into skeletons."""
    import subprocess
    root = Path(root or Path(__file__).resolve().parent.parent)
    sources = {p: sha256_of(root / p) for p in CONSTRUCTION_SOURCES}

    def git(*args):
        try:
            done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
        except OSError:
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    dirty = git("status", "--porcelain", "--", *CONSTRUCTION_SOURCES)
    return {
        "constructor_version": CONSTRUCTOR_VERSION,
        "source_sha256": sources,
        "sources_fingerprint": content_fingerprint(sources),
        "git_commit": git("rev-parse", "HEAD"),
        "construction_sources_modified_since_commit": None if dirty is None else bool(dirty),
        "note": "constructor_version is not bumped by compatible extensions; the source "
                "fingerprints identify the implementation actually evaluated.",
    }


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

    # 5. Operational-type and attribute-schema requirements. A requirement
    #    corresponding to the anchor applies to the anchor; one corresponding to
    #    a context ('context:<name>') applies to every element that context
    #    resolved to, each keeping its own EA reference.
    def applicable(reference):
        """[(EA reference, how it was selected)] for a profile reference: one
        entry per applicable element (see applicability_by_element)."""
        if not reference.startswith(CONTEXT_PREFIX):
            return [(references[reference], None)]
        name = reference[len(CONTEXT_PREFIX):]
        return [(make_ea_reference(graph, source, element_id), {"context": name, **via})
                for element_id, via in applicability_by_element(architectural_context[name])]

    operational_requirements = [
        {
            "type": op.type,
            "ea_reference": asdict(ref),
            "identity_binding": "unresolved" if op.requires_verified_identity else "not_required",
            **({"applies_via": via} if via else {}),
        }
        for op in profile.operational_types
        for ref, via in applicable(op.corresponds_to)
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
                    # Optional semantics (Checkpoint 6A), written only when declared.
                    **({"kind": attr.kind} if attr.kind else {}),
                    **({"unit": attr.unit} if attr.unit else {}),
                    **({"required": attr.required} if attr.required is not None else {}),
                    **({"derived_from": list(attr.derived_from)} if attr.derived_from else {}),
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
        targets = applicable(req.target) if req.target else [(None, None)]
        for ref, _ in targets:
            gap = {"kind": req.kind, "requirement": req.name}
            if ref:
                gap["target"] = ref.concept_id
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

