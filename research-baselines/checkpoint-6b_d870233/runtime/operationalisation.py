"""Operationalisation assessment: what supports each construction requirement at an assessment time (Checkpoint 6B).

The DTO skeleton is a construction-time artefact: its information gaps stay
'unresolved' however the DTO is later operationalised, and this module never
modifies it. A separate assessment associates each construction requirement
(an information gap, or an operational entity requirement) with the binding
and the operational evidence available at as_of. It complements the
skeleton; it does not close gaps.

Each requirement is assessed along separate dimensions, not one readiness flag:
  identified   the construction identified it (always true here)
  binding      configured (the binding addresses it) and validated (the
               binding passed validation against the construction, and the
               specific element addressing the requirement is usable)
  evidence     whether observations relevant to this specific requirement
               were accepted and known at as_of: observed, not_observed,
               conflicting (relevant evidence exists but only in conflict),
               insufficient (relevant evidence exists but does not establish
               what the requirement needs), or not_applicable
and summarised as one of ASSESSMENTS, with a rationale. A valid binding is
never taken as evidence: a configured source may deliver nothing.

Relevance is requirement-specific. A process_started observation supports
the start semantics, not the completion semantics; an observation of one
process supports that process's identity mapping, not another's; a declared
correlation policy is distinguished from successfully correlated
executions; a derivation rule is distinguished from derived values that
sufficient observations actually establish.

The representation and the summary are shared by both purposes; the rules
deciding configuration and evidence relevance are purpose-specific
(ASSESSORS), because their operational semantics differ.
"""

from fingerprint import content_fingerprint
from runtime.evidence_assessment import is_known
from runtime.evidence import parse_timestamp
from runtime.identity import RESOLVED, resolve_identity
from runtime.lifecycle import RESOLUTION_CONTEXT
from runtime.process_execution import (
    COMPLETE, CONFLICTING, DERIVATIONS, DISPUTED_LIFECYCLE, DISPUTED_ONLY, ESTABLISHED,
    INCONSISTENT,
)

OBSERVED, NOT_OBSERVED, CONFLICTING_EVIDENCE, INSUFFICIENT, NOT_APPLICABLE = (
    "observed", "not_observed", "conflicting", "insufficient", "not_applicable")

NOT_CONFIGURED = "unresolved_not_configured"
BINDING_INVALID = "unresolved_binding_not_validated"
UNSUPPORTED = "unsupported_no_assessment_rule"
CONFIGURED = "configured_and_validated"
NO_EVIDENCE = "configured_validated_no_evidence_observed"
EVIDENCE_OBSERVED = "supported_by_observed_evidence"
EVIDENCE_CONFLICTING = "evidence_conflicting"
EVIDENCE_INSUFFICIENT = "evidence_insufficient"
ASSESSMENTS = (NOT_CONFIGURED, BINDING_INVALID, UNSUPPORTED, CONFIGURED, NO_EVIDENCE,
               EVIDENCE_OBSERVED, EVIDENCE_CONFLICTING, EVIDENCE_INSUFFICIENT)
UNRESOLVED_ASSESSMENTS = (NOT_CONFIGURED, BINDING_INVALID, UNSUPPORTED)

MAX_LISTED = 50     # evidence ids listed per requirement; the count is always complete


def _summarise(binding, evidence):
    if not binding["configured"]:
        return NOT_CONFIGURED
    if not binding["validated"]:
        return BINDING_INVALID
    return {NOT_APPLICABLE: CONFIGURED, NOT_OBSERVED: NO_EVIDENCE, OBSERVED: EVIDENCE_OBSERVED,
            CONFLICTING_EVIDENCE: EVIDENCE_CONFLICTING,
            INSUFFICIENT: EVIDENCE_INSUFFICIENT}[evidence["status"]]


def _evidence(status, ids=(), detail=None, **extra):
    ids = sorted(set(ids))
    return {"status": status, "count": len(ids), "evidence_ids": ids[:MAX_LISTED],
            "detail": detail, **extra}


def _entry(requirement, binding, evidence, rationale):
    assessment = _summarise(binding, evidence)
    return {"requirement": requirement, "identified_during_construction": True,
            "binding": binding, "evidence": evidence, "assessment": assessment,
            "requirement_unresolved": assessment in UNRESOLVED_ASSESSMENTS,
            "rationale": rationale}


def _gap_ref(gap):
    return {k: gap[k] for k in ("id", "kind", "requirement", "target", "attribute", "status")
            if k in gap}


# --- Process performance (ProcessExecution lifecycle monitoring) -------------------------

class ProcessExecutionAssessor:
    def __init__(self, runtime, representation, as_of):
        self.binding = runtime.binding if runtime else None
        self.validator = runtime.validator if runtime else None
        self.as_of = parse_timestamp(as_of)
        self.executions = representation["process_executions"] if representation else []
        self.known = [r for r in (runtime.evidence_records() if runtime else [])
                      if is_known(r, self.as_of)]

    def _binding(self, configured, validated=True, elements=(), detail=None):
        return {"configured": configured,
                "validated": bool(configured and self.validator is not None and validated),
                "binding_id": self.binding.id if self.binding else None,
                "binding_elements": list(elements), "detail": detail}

    def _transition_states(self, attribute):
        return [e["lifecycle_assessment"]["transitions"][attribute]["status"]
                for e in self.executions]

    def missing_identity_binding(self, gap):
        target = gap["target"]
        if self.binding is None:
            return self._binding(False), _evidence(NOT_APPLICABLE), "No binding is configured."
        mappings = [m for m in self.binding.identity_mappings if m.target_ea_id == target]
        resolutions = [resolve_identity(self.binding.identity_role, m.source_value,
                                        self.binding.identity_mappings, self.validator.elements,
                                        RESOLUTION_CONTEXT) for m in mappings]
        usable = [r for r in resolutions if r.status == RESOLVED and r.ea_id == target]
        binding = self._binding(
            bool(mappings), bool(usable) and target in self.validator.applicable,
            [m.id for m in mappings],
            "; ".join(f"key '{r.operational_identity}': {r.status}" for r in resolutions) or None)
        ids = [r.id for r in self.known if r.ea_id == target]
        executions = [e["id"] for e in self.executions if e["ea_reference"]["concept_id"] == target]
        evidence = _evidence(OBSERVED if ids else NOT_OBSERVED, ids,
                             f"{len(executions)} execution(s) of this process known at as_of"
                             if ids else "No accepted observation of this process is known at "
                                         "as_of; the mapping is configured but unexercised.",
                             executions=len(executions))
        return binding, evidence, ("A mapping of this process's definition key resolves it "
                                   "uniquely within the selected scope; evidence counts only "
                                   "observations resolved to this process.")

    def missing_observation_source(self, gap):
        if self.binding is None:
            return self._binding(False), _evidence(NOT_APPLICABLE), "No binding is configured."
        ids = [r.id for r in self.known if r.source_id == self.binding.source_id]
        return (self._binding(True, elements=[f"source:{self.binding.source_id}"]),
                _evidence(OBSERVED if ids else NOT_OBSERVED, ids,
                          None if ids else "The source is configured but no accepted "
                                           "observation from it is known at as_of."),
                "A configured and validated source does not show that it delivers observations; "
                "only accepted observations from it known at as_of do.")

    def unverified_event_semantics(self, gap):
        attribute = gap["attribute"]
        if self.binding is None:
            return self._binding(False), _evidence(NOT_APPLICABLE), "No binding is configured."
        types = [n for n, t in self.binding.event_types.items() if t.target_attribute == attribute]
        ids = [r.id for r in self.known if r.target_attribute == attribute]
        states = self._transition_states(attribute)
        established = states.count(ESTABLISHED)
        conflicts = sum(s in (CONFLICTING, DISPUTED_ONLY) for s in states)
        status = (NOT_OBSERVED if not ids else OBSERVED if established
                  else CONFLICTING_EVIDENCE if conflicts else INSUFFICIENT)
        return (self._binding(bool(types), elements=[f"event_type:{t}" for t in types],
                              detail=f"semantics status "
                                     f"'{self.binding.semantics_verification_status}'"),
                _evidence(status, ids, f"{established} execution(s) with {attribute} established, "
                                       f"{conflicts} with {attribute} in conflict",
                          executions_established=established, executions_in_conflict=conflicts),
                f"Only observations of the event type that supplies {attribute} are relevant; "
                "configured semantics are distinguished from observations conforming to them.")

    def missing_correlation_binding(self, gap):
        if self.binding is None:
            return self._binding(False), _evidence(NOT_APPLICABLE), "No binding is configured."
        statuses = [e["lifecycle_assessment"]["status"] for e in self.executions]
        correlated = [e for e in self.executions if e["lifecycle_assessment"]["status"] == COMPLETE]
        problems = sum(s in (DISPUTED_LIFECYCLE, INCONSISTENT) for s in statuses)
        ids = [i for e in correlated for i in e["derived_attributes"]["duration_seconds"]
               ["evidence_ids"]]
        status = (NOT_OBSERVED if not self.executions else OBSERVED if correlated
                  else CONFLICTING_EVIDENCE if problems else INSUFFICIENT)
        return (self._binding(True, elements=["execution_correlation"],
                              detail=f"key {list(self.binding.correlation_key)}"),
                _evidence(status, ids, f"{len(correlated)} execution(s) correlated into a "
                                       f"complete lifecycle; {problems} disputed or inconsistent; "
                                       f"{len(self.executions)} known",
                          executions_correlated=len(correlated),
                          executions_disputed_or_inconsistent=problems),
                "The declared correlation policy is distinguished from successful correlation: "
                "evidence counts only executions whose start and completion were correlated.")

    def operational_requirement(self, requirement):
        target = requirement["ea_reference"]["concept_id"]
        mine = [e for e in self.executions if e["ea_reference"]["concept_id"] == target]
        mapped = self.binding is not None and any(m.target_ea_id == target
                                                  for m in self.binding.identity_mappings)
        ids = [i for e in mine for i in e["evidence_ids"]]
        derived = {}
        for name, rule in DERIVATIONS.items():
            values = [e for e in mine if e["derived_attributes"][name]["established"]]
            derived[name] = {"derivation_rule": rule["rule"], "rule_available": True,
                             "values_established": len(values),
                             "status": "established_for_some_executions" if values
                             else "rule_available_no_value_established"}
        counts = {}
        for e in mine:
            s = e["lifecycle_assessment"]["status"]
            counts[s] = counts.get(s, 0) + 1
        return (self._binding(mapped, elements=["identity_mappings"]),
                _evidence(OBSERVED if mine else NOT_OBSERVED, ids,
                          f"{len(mine)} execution(s) known" if mine else
                          "No execution observed at as_of (absence of evidence, not evidence "
                          "of absence).", executions=len(mine), lifecycle_assessments=counts,
                          derived_attributes=derived),
                "Coverage of the architectural process definition by observed executions; a "
                "derivation rule is distinguished from values established from observations.")


# --- Service exposure (ServiceInstance health monitoring) ----------------------------

class ServiceInstanceAssessor:
    def __init__(self, runtime, representation, as_of):
        self.runtime = runtime
        self.binding = runtime.binding if runtime else None
        self.as_of = parse_timestamp(as_of)
        self.known = [r for r in (runtime.evidence_records() if runtime else [])
                      if is_known(r, self.as_of)]

    def _binding(self, configured, elements=(), detail=None):
        return {"configured": configured, "validated": bool(configured and self.runtime),
                "binding_id": self.binding.id if self.binding else None,
                "binding_elements": list(elements), "detail": detail}

    def missing_identity_binding(self, gap):
        if self.binding is None:
            return self._binding(False), _evidence(NOT_APPLICABLE), "No binding is configured."
        configured = self.binding.identity.target_ea_id == gap["target"]
        ids = [r.id for r in self.known] if configured else []
        return (self._binding(configured, ["identity"],
                              f"source identity '{self.binding.identity.source_value}'"),
                _evidence(OBSERVED if ids else NOT_OBSERVED, ids,
                          None if ids else "No accepted observation of the bound service "
                                           "identity is known at as_of."),
                "The bound service identity is mapped to the anchor; evidence counts accepted "
                "observations of that identity.")

    def missing_observation_source(self, gap):
        if self.binding is None:
            return self._binding(False), _evidence(NOT_APPLICABLE), "No binding is configured."
        ids = [r.id for r in self.known if r.source_id == self.binding.source.id]
        return (self._binding(True, [f"source:{self.binding.source.id}"]),
                _evidence(OBSERVED if ids else NOT_OBSERVED, ids),
                "A configured and validated source does not show that it delivers observations.")

    def unverified_event_semantics(self, gap):
        if self.binding is None:
            return self._binding(False), _evidence(NOT_APPLICABLE), "No binding is configured."
        attribute = gap["attribute"]
        configured = self.binding.semantic.target_attribute == attribute
        ids = [r.id for r in self.known if r.attribute == attribute]
        known_ids = set(ids)
        conflicts = sorted({c["incoming"].id for c in self.runtime.store.conflicts
                            if c["incoming"].id in known_ids})
        contradictions = [c for c in self.runtime.history.contradictions()
                          if c["attribute"] == attribute]
        status = NOT_OBSERVED if not ids else OBSERVED
        return (self._binding(configured, ["semantic_binding"],
                              f"event contract '{self.binding.semantic.event_contract}'"),
                _evidence(status, ids, None, conflicting_evidence_ids=conflicts,
                          state_contradictions=len(contradictions)),
                "Observations conforming to the status-transition semantics; conflicts are "
                "reported alongside, as the service health interpreter already handles them.")

    def operational_requirement(self, requirement):
        target = requirement["ea_reference"]["concept_id"]
        instances = [s for s in (self.runtime.registry if self.runtime else [])
                     if s.ea_reference.concept_id == target]
        ids = [r.id for r in self.known if any(r.subject_id == s.id for s in instances)]
        assertions = [a for a in (self.runtime.history if self.runtime else [])
                      if parse_timestamp(a.known_since) <= self.as_of]
        return (self._binding(bool(instances) or (self.binding is not None and
                                                  self.binding.identity.target_ea_id == target),
                              ["identity"]),
                _evidence(OBSERVED if ids else NOT_OBSERVED, ids,
                          f"{len(instances)} service instance(s), {len(assertions)} state "
                          "assertion(s) known", service_instances=len(instances),
                          state_assertions=len(assertions)),
                "Coverage of the anchor's ServiceInstance by accepted health observations.")


ASSESSORS = {"ProcessExecution": ProcessExecutionAssessor,
             "ServiceInstance": ServiceInstanceAssessor}


def assess_operationalisation(skeleton, runtime, representation, as_of, binding_error=None,
                              binding_reference=None):
    """The assessment record. runtime is None when the binding could not be
    loaded or validated (binding_error says why)."""
    before = content_fingerprint(skeleton)
    types = sorted({r["type"] for r in skeleton.get("operational_requirements", [])})
    assessor_class = ASSESSORS.get(types[0]) if len(types) == 1 else None
    if assessor_class is None:
        raise ValueError(f"No operationalisation assessment rules for operational types {types}")
    assessor = assessor_class(runtime, representation, as_of)

    gaps = []
    for gap in skeleton.get("information_gaps", []):
        rule = getattr(assessor, gap["kind"], None)
        if rule is None:
            gaps.append(_entry(_gap_ref(gap), {"configured": False, "validated": False,
                                               "binding_id": None, "binding_elements": [],
                                               "detail": None},
                               _evidence(NOT_APPLICABLE), "No assessment rule for this kind."))
            gaps[-1]["assessment"], gaps[-1]["requirement_unresolved"] = UNSUPPORTED, True
            continue
        binding, evidence, rationale = rule(gap)
        if runtime is None and binding_error:
            binding = {**binding, "configured": binding_reference is not None, "validated": False,
                       "detail": binding_error}
        gaps.append(_entry(_gap_ref(gap), binding, evidence, rationale))

    coverage = []
    for requirement in skeleton.get("operational_requirements", []):
        binding, evidence, rationale = assessor.operational_requirement(requirement)
        if runtime is None and binding_error:
            binding = {**binding, "configured": binding_reference is not None, "validated": False,
                       "detail": binding_error}
        coverage.append(_entry({"operational_requirement": requirement}, binding, evidence,
                               rationale))

    after = content_fingerprint(skeleton)
    counts = {}
    for item in gaps + coverage:
        counts[item["assessment"]] = counts.get(item["assessment"], 0) + 1
    return {
        "construction_id": skeleton.get("construction_id"),
        "purpose_profile": {k: skeleton.get("purpose_profile", {}).get(k)
                            for k in ("id", "version", "sha256")},
        "operational_type": types[0],
        "skeleton_fingerprint": before,
        "skeleton_unchanged": before == after,
        "skeleton_gap_statuses": {g["id"]: g["status"] for g in skeleton.get("information_gaps",
                                                                            [])},
        "binding": binding_reference or ({"binding_id": runtime.binding.id} if runtime else None),
        "binding_validation": {"status": "valid" if runtime else "invalid",
                               "error": binding_error},
        "as_of": as_of,
        "note": "Complements the construction-time skeleton, which is not modified: its gaps "
                "remain 'unresolved' as recorded at construction. No gap is closed "
                "automatically, and no single readiness flag is derived.",
        "assessment_counts": dict(sorted(counts.items())),
        "information_gap_assessments": gaps,
        "operational_requirement_coverage": coverage,
    }
