"""Typed purpose profiles, read from purpose_profiles/*.yml."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from archimate.model import DIRECTIONS

PROFILE_DIR = Path(__file__).resolve().parent.parent / "purpose_profiles"
DEFAULT_PROFILE = PROFILE_DIR / "service_exposure.yml"

# Profile references that can be resolved against the graph; only the anchor so far.
SUPPORTED_REFERENCES = ("anchor",)


@dataclass(frozen=True)
class Attribute:
    name: str
    datatype: str
    allowed_values: tuple = ()
    evidence_required: bool = False


@dataclass(frozen=True)
class AttributeSchema:
    target_type: str
    attributes: tuple


@dataclass(frozen=True)
class OperationalType:
    type: str
    corresponds_to: str
    requires_verified_identity: bool = False


@dataclass(frozen=True)
class BindingRequirement:
    name: str
    kind: str = "missing_binding"
    target: str | None = None      # profile reference, e.g. 'anchor'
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


def _binding_requirement(item, where):
    # Either a bare name, or a mapping with name, kind, and optional target/attribute.
    if isinstance(item, str):
        return BindingRequirement(name=item)
    target = item.get("target")
    if target is not None:
        _check_choice(target, SUPPORTED_REFERENCES, f"{where}: target")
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

    operational_types = tuple(
        OperationalType(
            type=_require(item, "type", f"{where}: operational_types"),
            corresponds_to=_check_choice(
                _require(item, "corresponds_to", f"{where}: operational_types"),
                SUPPORTED_REFERENCES, f"{where}: corresponds_to"),
            requires_verified_identity=bool(item.get("requires_verified_identity", False)),
        )
        for item in raw.get("operational_types") or []
    )

    attribute_schemas = tuple(
        AttributeSchema(
            target_type=_require(schema, "target_type", f"{where}: attribute_schemas"),
            attributes=tuple(
                Attribute(
                    name=_require(attr, "name", f"{where}: attributes"),
                    datatype=_require(attr, "datatype", f"{where}: attributes"),
                    allowed_values=tuple(attr.get("allowed_values") or ()),
                    evidence_required=bool(attr.get("evidence_required", False)),
                )
                for attr in schema.get("attributes") or []
            ),
        )
        for schema in raw.get("attribute_schemas") or []
    )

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

    return PurposeProfile(
        id=_require(raw, "id", where),
        version=str(_require(raw, "version", where)),
        anchor_type=_require(_require(raw, "anchor", where), "ea_type", f"{where}: anchor"),
        operational_types=operational_types,
        attribute_schemas=attribute_schemas,
        binding_requirements=tuple(_binding_requirement(item, f"{where}: binding_requirements")
                                   for item in raw.get("binding_requirements") or ()),
        behavior=behavior,
        description=(raw.get("description") or "").strip() or None,
    )
