"""Resolve operational identities to EA elements through configured identity mappings.

A mapping only says that an operational identity (e.g. a process definition
key) corresponds to an EA element, by its stable ArchiMate ID. Whether two
mapped elements are related is never part of a mapping.

Resolution is against a given set of EA elements (the selected scope or the
complete originating model, as the feedback configuration declares):
- resolved:   exactly one mapped element, present in that set
- unresolved: no mapping for the identity, or its element is not in the set
- ambiguous:  the identity is mapped to more than one element
"""

from dataclasses import dataclass, field

RESOLVED, UNRESOLVED, AMBIGUOUS = "resolved", "unresolved", "ambiguous"


@dataclass(frozen=True)
class IdentityMapping:
    id: str
    role: str
    source_value: str
    target_ea_id: str
    verification_status: str


@dataclass
class IdentityResolution:
    role: str
    operational_identity: str
    status: str                       # RESOLVED, UNRESOLVED or AMBIGUOUS
    resolution_context: str
    ea_id: str | None = None
    ea_type: str | None = None
    ea_name: str | None = None
    mapping_ids: list[str] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)   # every mapped element, found or not
    reason: str | None = None


def resolve_identity(role, value, mappings, elements, resolution_context):
    """Resolve one operational identity.

    mappings: IdentityMapping records from the binding
    elements: EA element id -> {"type", "name"} of the resolution context
    """
    matches = sorted((m for m in mappings if m.role == role and m.source_value == value),
                     key=lambda m: (m.target_ea_id, m.id))
    result = IdentityResolution(role=role, operational_identity=value, status=UNRESOLVED,
                                resolution_context=resolution_context,
                                mapping_ids=[m.id for m in matches])
    if not matches:
        result.reason = f"No identity mapping for {role} identity '{value}'"
        return result

    for m in matches:
        element = elements.get(m.target_ea_id)
        result.candidates.append({
            "mapping_id": m.id,
            "ea_id": m.target_ea_id,
            "ea_type": element["type"] if element else None,
            "ea_name": element["name"] if element else None,
            "in_resolution_context": element is not None,
        })

    targets = sorted({m.target_ea_id for m in matches})
    if len(targets) > 1:
        result.status = AMBIGUOUS
        result.reason = (f"{role} identity '{value}' is mapped to {len(targets)} EA elements: "
                         f"{', '.join(targets)}")
        return result

    (target,) = targets
    element = elements.get(target)
    if element is None:
        result.reason = (f"{role} identity '{value}' is mapped to {target}, which is not in "
                         f"the {resolution_context}")
        return result

    result.status = RESOLVED
    result.ea_id, result.ea_type, result.ea_name = target, element["type"], element["name"]
    return result
