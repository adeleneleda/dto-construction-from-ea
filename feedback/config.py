"""Typed corrective-feedback configuration and architectural semantic rules.

A feedback configuration (purpose_profiles/*.feedback.yml) attaches a
feedback interpreter to an existing purpose profile: which observation type
it reads, which semantic rule applies, when an observation is relevant to
the DTO, and in which architectural resolution context each operational
identity role is resolved. A semantic rule (semantic_rules/*.yml) states
which direct relationship an observation may be compared with.
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

from archimate.model import DIRECTIONS

ROOT = Path(__file__).resolve().parent.parent
RULE_DIR = ROOT / "semantic_rules"
DEFAULT_FEEDBACK = ROOT / "purpose_profiles" / "service_exposure.feedback.yml"

# Where an operational identity role may be resolved.
SELECTED_SCOPE, ORIGINATING_EA_MODEL = "selected_scope", "originating_ea_model"
RESOLUTION_CONTEXTS = (SELECTED_SCOPE, ORIGINATING_EA_MODEL)


@dataclass(frozen=True)
class PathStep:
    relationship: str
    direction: str
    element_type: str


@dataclass(frozen=True)
class AlternativePattern:
    id: str
    description: str
    path: tuple            # PathStep, from the candidate source to the candidate target


@dataclass(frozen=True)
class CandidateRelationship:
    type: str
    source: str            # identity role
    target: str            # identity role


@dataclass(frozen=True)
class EvidenceRequirements:
    required_observation_fields: tuple = ()
    min_distinct_process_executions: int = 1


@dataclass(frozen=True)
class SemanticRule:
    id: str
    version: str
    observation_type: str
    required_identities: dict          # role -> ArchiMate type
    candidate_relationship: CandidateRelationship
    evidence_requirements: EvidenceRequirements
    alternative_patterns: tuple = ()
    limitations: tuple = ()
    description: str | None = None


@dataclass(frozen=True)
class FeedbackConfig:
    id: str
    version: str
    purpose_profile_id: str
    purpose_profile_version: str
    interpreter: str
    observation_type: str
    semantic_rule: SemanticRule
    relevance_role: str
    relevance_target: str              # 'anchor'
    identity_resolution: dict          # role -> RESOLUTION_CONTEXTS


def _require(mapping, key, where):
    if not isinstance(mapping, dict) or key not in mapping:
        raise ValueError(f"{where}: missing '{key}'")
    return mapping[key]


def load_semantic_rule(path):
    """Read and validate an architectural semantic rule YAML file."""
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    where = str(path)

    identities = {role: _require(spec, "architectural_type", f"{where}: required_identities.{role}")
                  for role, spec in (_require(raw, "required_identities", where) or {}).items()}
    candidate = _require(raw, "candidate_relationship", where)
    candidate = CandidateRelationship(
        type=_require(candidate, "type", f"{where}: candidate_relationship"),
        source=_require(candidate, "source", f"{where}: candidate_relationship"),
        target=_require(candidate, "target", f"{where}: candidate_relationship"),
    )
    for role in (candidate.source, candidate.target):
        if role not in identities:
            raise ValueError(f"{where}: candidate_relationship role '{role}' "
                             f"is not in required_identities")

    raw_requirements = raw.get("evidence_requirements") or {}
    requirements = EvidenceRequirements(
        required_observation_fields=tuple(raw_requirements.get("required_observation_fields") or ()),
        min_distinct_process_executions=int(raw_requirements.get("min_distinct_process_executions", 1)),
    )
    if requirements.min_distinct_process_executions < 1:
        raise ValueError(f"{where}: min_distinct_process_executions must be at least 1")

    patterns = []
    for item in raw.get("alternative_patterns") or ():
        pattern_where = f"{where}: alternative_patterns {item.get('id', '?')}"
        steps = tuple(PathStep(relationship=_require(s, "relationship", pattern_where),
                               direction=_require(s, "direction", pattern_where),
                               element_type=_require(s, "element_type", pattern_where))
                      for s in _require(item, "path", pattern_where))
        if not steps or any(s.direction not in DIRECTIONS for s in steps):
            raise ValueError(f"{pattern_where}: path needs steps with direction in {DIRECTIONS}")
        patterns.append(AlternativePattern(id=_require(item, "id", pattern_where),
                                           description=item.get("description", ""), path=steps))

    return SemanticRule(
        id=_require(raw, "id", where),
        version=str(_require(raw, "version", where)),
        observation_type=_require(raw, "observation_type", where),
        required_identities=identities,
        candidate_relationship=candidate,
        evidence_requirements=requirements,
        alternative_patterns=tuple(patterns),
        limitations=tuple(raw.get("limitations") or ()),
        description=(raw.get("description") or "").strip() or None,
    )


def load_feedback_config(path=DEFAULT_FEEDBACK):
    """Read and validate a feedback configuration, with its semantic rule."""
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    where = str(path)

    profile = _require(raw, "purpose_profile", where)
    relevance = _require(raw, "relevance", where)
    rule = load_semantic_rule(RULE_DIR / _require(raw, "semantic_rule", where))
    observation_type = _require(raw, "observation_type", where)
    if rule.observation_type != observation_type:
        raise ValueError(f"{where}: semantic rule {rule.id} is for '{rule.observation_type}', "
                         f"not '{observation_type}'")

    resolution = dict(_require(raw, "identity_resolution", where))
    if set(resolution) != set(rule.required_identities):
        raise ValueError(f"{where}: identity_resolution must name exactly the roles "
                         f"{sorted(rule.required_identities)}")
    bad = {role: c for role, c in resolution.items() if c not in RESOLUTION_CONTEXTS}
    if bad:
        raise ValueError(f"{where}: unknown resolution contexts {bad}; "
                         f"expected one of {RESOLUTION_CONTEXTS}")

    relevance_role = _require(relevance, "role", f"{where}: relevance")
    relevance_target = _require(relevance, "must_map_to", f"{where}: relevance")
    if relevance_role not in rule.required_identities:
        raise ValueError(f"{where}: relevance role '{relevance_role}' is not a rule identity")
    if relevance_target != "anchor":
        raise ValueError(f"{where}: relevance.must_map_to supports only 'anchor'")
    # The role that ties an observation to the DTO must be resolved within
    # the DTO's own scope; only the other roles may reach the complete model.
    if resolution[relevance_role] != SELECTED_SCOPE:
        raise ValueError(f"{where}: the relevance role '{relevance_role}' must be resolved "
                         f"in {SELECTED_SCOPE}")

    return FeedbackConfig(
        id=_require(raw, "id", where),
        version=str(_require(raw, "version", where)),
        purpose_profile_id=_require(profile, "id", f"{where}: purpose_profile"),
        purpose_profile_version=str(_require(profile, "version", f"{where}: purpose_profile")),
        interpreter=_require(raw, "interpreter", where),
        observation_type=observation_type,
        semantic_rule=rule,
        relevance_role=relevance_role,
        relevance_target=relevance_target,
        identity_resolution=resolution,
    )
