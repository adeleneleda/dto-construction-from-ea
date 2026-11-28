"""Typed purpose profiles, read from purpose_profiles/*.yml."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from archimate.model import DIRECTIONS

PROFILE_DIR = Path(__file__).resolve().parent.parent / "purpose_profiles"
DEFAULT_PROFILE = PROFILE_DIR / "service_exposure.yml"

# Profile references that can be resolved against the graph. `anchor` is the
# anchor element. `context:<name>` (Checkpoint 6A) names an architectural
# context the profile declares in behavior.required_ea_relationships: it
# applies to every element that requirement resolves to in the selected scope.
SUPPORTED_REFERENCES = ("anchor",)
CONTEXT_PREFIX = "context:"

# Attribute semantics (Checkpoint 6A, optional): identity attributes identify
# an operational entity; observed attributes come directly from evidence;
# derived attributes are computed from other attributes of the same entity.
ATTRIBUTE_KINDS = ("identity", "observed", "derived")


@dataclass(frozen=True)
class Attribute:
    name: str
    datatype: str
    allowed_values: tuple = ()
    evidence_required: bool = False
    kind: str | None = None         # ATTRIBUTE_KINDS; None when the profile does not say
    unit: str | None = None         # e.g. 'seconds'
    required: bool | None = None    # whether every entity must have a value
    derived_from: tuple = ()        # attributes a derived attribute is computed from
    description: str | None = None


@dataclass(frozen=True)
class AttributeSchema:
    target_type: str
    attributes: tuple


@dataclass(frozen=True)
class OperationalType:
    type: str
    corresponds_to: str             # 'anchor' or 'context:<name>'
    requires_verified_identity: bool = False
    description: str | None = None


@dataclass(frozen=True)
class BindingRequirement:
    name: str
    kind: str = "missing_binding"
    target: str | None = None      # profile reference: 'anchor' or 'context:<name>'
    attribute: str | None = None   # attribute the binding supplies evidence for


@dataclass(frozen=True)
class RequiredRelationship:
    type: str
    direction: str
    from_: str                # 'from' in the YAML
    target_type: str
    name: str | None = None   # key in the skeleton's architectural_context

    @property
    def context_key(self):
        return self.name or f"{self.type}_{self.direction}_{self.target_type}"


@dataclass(frozen=True)
class Behavior:
    interpreter: str
    interpretation: str
    required_ea_relationships: tuple = ()
    on_state: dict = field(default_factory=dict)
    limitations: tuple = ()


@dataclass(frozen=True)
class PurposeProfile:
    id: str
    version: str
    anchor_type: str
    operational_types: tuple
    attribute_schemas: tuple
    binding_requirements: tuple
    behavior: Behavior
    description: str | None = None


def _require(mapping, key, where):
    if not isinstance(mapping, dict) or key not in mapping:
        raise ValueError(f"{where}: missing '{key}'")
    return mapping[key]


def _check_choice(value, choices, where):
    if value not in choices:
        raise ValueError(f"{where}: '{value}' must be one of {choices}")
    return value


def _reference(value, contexts, where):
    """'anchor', or 'context:<name>' for a declared architectural context."""
    if isinstance(value, str) and value.startswith(CONTEXT_PREFIX):
        name = value[len(CONTEXT_PREFIX):]
        if name not in contexts:
            raise ValueError(f"{where}: '{value}' names no context declared in "
                             f"behavior.required_ea_relationships {sorted(contexts)}")
        return value
    return _check_choice(value, SUPPORTED_REFERENCES, where)


def _attribute(attr, where):
    kind = attr.get("kind")
    if kind is not None:
        _check_choice(kind, ATTRIBUTE_KINDS, f"{where}: kind")
    derived_from = tuple(attr.get("derived_from") or ())
    if derived_from and kind != "derived":
        raise ValueError(f"{where}: derived_from is only allowed for kind 'derived'")
    if kind == "derived" and not derived_from:
        raise ValueError(f"{where}: a derived attribute must name derived_from")
    required = attr.get("required")
    return Attribute(
        name=_require(attr, "name", where),
        datatype=_require(attr, "datatype", where),
        allowed_values=tuple(attr.get("allowed_values") or ()),
        evidence_required=bool(attr.get("evidence_required", False)),
        kind=kind,
        unit=attr.get("unit"),
        required=None if required is None else bool(required),
        derived_from=derived_from,
        description=(attr.get("description") or "").strip() or None,
    )


def _binding_requirement(item, where, contexts=()):
    # Either a bare name, or a mapping with name, kind, and optional target/attribute.
    if isinstance(item, str):
        return BindingRequirement(name=item)
    target = item.get("target")
    if target is not None:
        _reference(target, contexts, f"{where}: target")
    return BindingRequirement(
        name=_require(item, "name", where),
        kind=item.get("kind", "missing_binding"),
        target=target,
        attribute=item.get("attribute"),
    )


def load_profile(path=DEFAULT_PROFILE):
    """Read and validate a purpose profile YAML file."""
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    where = str(path)

    raw_behavior = _require(raw, "behavior", where)
    behavior = Behavior(
        interpreter=_require(raw_behavior, "interpreter", f"{where}: behavior"),
        interpretation=_require(_require(raw_behavior, "output", f"{where}: behavior"),
                                "interpretation", f"{where}: behavior.output"),
        required_ea_relationships=tuple(
            RequiredRelationship(
                type=_require(rel, "type", f"{where}: required_ea_relationships"),
                direction=_check_choice(
                    _require(rel, "direction", f"{where}: required_ea_relationships"),
                    DIRECTIONS, f"{where}: direction"),
                from_=_check_choice(
                    _require(rel, "from", f"{where}: required_ea_relationships"),
                    SUPPORTED_REFERENCES, f"{where}: from"),
                target_type=_require(rel, "target_type", f"{where}: required_ea_relationships"),
                name=rel.get("name"),
            )
            for rel in raw_behavior.get("required_ea_relationships") or []
        ),
        on_state=dict(raw_behavior.get("on_state") or {}),
        limitations=tuple(raw_behavior.get("limitations") or ()),
    )

    contexts = {r.context_key for r in behavior.required_ea_relationships}
    operational_types = tuple(
        OperationalType(
            type=_require(item, "type", f"{where}: operational_types"),
            corresponds_to=_reference(
                _require(item, "corresponds_to", f"{where}: operational_types"),
                contexts, f"{where}: corresponds_to"),
            requires_verified_identity=bool(item.get("requires_verified_identity", False)),
            description=(item.get("description") or "").strip() or None,
        )
        for item in raw.get("operational_types") or []
    )

    attribute_schemas = tuple(
        AttributeSchema(
            target_type=_require(schema, "target_type", f"{where}: attribute_schemas"),
            attributes=tuple(_attribute(attr, f"{where}: attributes")
                             for attr in schema.get("attributes") or []),
        )
        for schema in raw.get("attribute_schemas") or []
    )
    for schema in attribute_schemas:
        names = {a.name for a in schema.attributes}
        for attr in schema.attributes:
            unknown = [d for d in attr.derived_from if d not in names]
            if unknown:
                raise ValueError(f"{where}: {schema.target_type}.{attr.name} is derived from "
                                 f"unknown attributes {unknown}")

    return PurposeProfile(
        id=_require(raw, "id", where),
        version=str(_require(raw, "version", where)),
        anchor_type=_require(_require(raw, "anchor", where), "ea_type", f"{where}: anchor"),
        operational_types=operational_types,
        attribute_schemas=attribute_schemas,
        binding_requirements=tuple(_binding_requirement(item, f"{where}: binding_requirements",
                                                        contexts)
                                   for item in raw.get("binding_requirements") or ()),
        behavior=behavior,
        description=(raw.get("description") or "").strip() or None,
    )
