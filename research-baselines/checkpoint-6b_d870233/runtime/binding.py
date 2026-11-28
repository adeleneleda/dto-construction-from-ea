"""Typed source bindings, read from bindings/*.yml.

A binding ties one runtime source to the DTO skeleton: which source field
carries the operational identity and which EA concept it corresponds to,
which field carries an attribute value, and where the event times are.
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

BINDING_DIR = Path(__file__).resolve().parent.parent / "bindings"
DEFAULT_BINDING = BINDING_DIR / "service-monitor.yml"


@dataclass(frozen=True)
class SourceSpec:
    id: str
    type: str


@dataclass(frozen=True)
class IdentityBinding:
    source_field: str
    source_value: str
    target_ea_id: str
    operational_type: str
    verification_status: str


@dataclass(frozen=True)
class SemanticBinding:
    source_field: str
    target_attribute: str
    event_contract: str
    allowed_values: tuple


@dataclass(frozen=True)
class TemporalBinding:
    event_time_field: str
    ingestion_time_field: str


@dataclass(frozen=True)
class Binding:
    id: str
    source: SourceSpec
    identity: IdentityBinding
    semantic: SemanticBinding
    temporal: TemporalBinding


def _require(mapping, key, where):
    if not isinstance(mapping, dict) or key not in mapping:
        raise ValueError(f"{where}: missing '{key}'")
    return mapping[key]


def load_binding(path=DEFAULT_BINDING):
    """Read and validate a source binding YAML file."""
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    where = str(path)

    source = _require(raw, "source", where)
    identity = _require(raw, "identity", where)
    semantic = _require(raw, "semantic_binding", where)
    temporal = _require(raw, "temporal_binding", where)

    return Binding(
        id=_require(raw, "id", where),
        source=SourceSpec(
            id=_require(source, "id", f"{where}: source"),
            type=_require(source, "type", f"{where}: source"),
        ),
        identity=IdentityBinding(
            source_field=_require(identity, "source_field", f"{where}: identity"),
            source_value=str(_require(identity, "source_value", f"{where}: identity")),
            target_ea_id=_require(identity, "target_ea_id", f"{where}: identity"),
            operational_type=_require(identity, "operational_type", f"{where}: identity"),
            verification_status=_require(identity, "verification_status", f"{where}: identity"),
        ),
        semantic=SemanticBinding(
            source_field=_require(semantic, "source_field", f"{where}: semantic_binding"),
            target_attribute=_require(semantic, "target_attribute", f"{where}: semantic_binding"),
            event_contract=_require(semantic, "event_contract", f"{where}: semantic_binding"),
            allowed_values=tuple(_require(semantic, "allowed_values",
                                          f"{where}: semantic_binding")),
        ),
        temporal=TemporalBinding(
            event_time_field=_require(temporal, "event_time_field", f"{where}: temporal_binding"),
            ingestion_time_field=_require(temporal, "ingestion_time_field",
                                          f"{where}: temporal_binding"),
        ),
    )
