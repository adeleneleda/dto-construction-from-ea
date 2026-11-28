"""Corrective architectural change proposals: structured candidate modifications of the originating EA model.

A proposal is generated only from an eligibility assessment that authorises
it (feedback.eligibility). Its content is taken from that assessment, the
interpretation it cites, the semantic rule and the proposal policy. The
generator knows nothing about particular elements, relationships or
experiments. It never modifies the EA model, the selected scope or the DTO
skeleton. A proposal is a candidate for practitioner review, not an
architectural fact: its validation starts as pending (see
feedback.proposal_validation) and its review is always pending.

Supported: feedback type `corrective`, operation `add_relationship`, for
the relationship types the proposal policy lists (in this prototype a
ServingRelationship from an ApplicationService to a BusinessProcess).

Two identities:
- candidate_key names the modification itself: operation, relationship type,
  source, target and the originating model's sha256. Repeated evaluation of
  the same discrepancy yields the same candidate_key.
- proposal_id names one exact proposal record: "proposal:" + the content
  fingerprint of the proposal without its proposal_id, validation and
  review (mutable status). If the supporting evidence, interpretation,
  configuration or content changes, the proposal_id changes, so a later
  review decision can refer to exactly the content it reviewed.
ProposalRegistry keeps at most one active proposal per candidate_key and
reports each addition as created, duplicate or revision.
"""

from fingerprint import content_fingerprint
from feedback.config import config_fingerprint
from feedback.eligibility import ELIGIBLE, policy_reference

SCHEMA_VERSION = "1.0"
PENDING = "pending"
CREATED, DUPLICATE, REVISION = "created", "duplicate", "revision"

# Fields that record status rather than proposed content.
MUTABLE_FIELDS = ("proposal_id", "validation", "review")


class ProposalError(ValueError):
    """A proposal was requested without an authorising eligibility assessment."""


def candidate_key(operation, relationship, model_sha256):
    return (f"{operation}:{relationship['type']}:{relationship['source_ea_id']}->"
            f"{relationship['target_ea_id']}@{model_sha256}")


def proposal_record_id(proposal):
    return "proposal:" + content_fingerprint(
        {k: v for k, v in proposal.items() if k not in MUTABLE_FIELDS})


def _rationale(relationship, evidence, alternatives, model, rule):
    patterns = [p["pattern_id"] for p in alternatives["patterns"]]
    return (
        f"Undisputed operational evidence ({len(evidence['distinct_process_executions'])} "
        f"distinct process execution(s): {', '.join(evidence['distinct_process_executions'])}) "
        f"shows executions of {relationship['target_name']} ({relationship['target_ea_id']}) "
        f"invoking {relationship['source_name']} ({relationship['source_ea_id']}). The "
        f"originating EA model (sha256 {model['sha256'][:12]}…) has no direct "
        f"{relationship['type']} from the {relationship['source_type']} to the "
        f"{relationship['target_type']}, and none of rule {rule.id}'s alternative patterns "
        f"({', '.join(patterns) or 'none defined'}) was found. Adding the relationship is "
        f"proposed for practitioner review as a potentially undocumented dependency; it is not "
        f"an established architectural fact.")


def generate_proposal(assessment, interpretation, feedback):
    """The proposal (a dict) for an eligibility assessment that authorises one."""
    if assessment.get("outcome") != ELIGIBLE or not assessment.get("proposal_authorised"):
        raise ProposalError(f"Eligibility assessment {assessment.get('assessment_id')} does not "
                            f"authorise a proposal (outcome {assessment.get('outcome')})")
    if assessment["interpretation_id"] != interpretation.get("interpretation_id"):
        raise ProposalError("The eligibility assessment does not refer to this interpretation")
    policy, rule = feedback.proposal_policy, feedback.semantic_rule
    relationship = dict(assessment["candidate_relationship"])
    model = assessment["originating_ea_model"]
    context = interpretation["analytical_context"]
    evidence = assessment["evidence"]

    proposal = {
        "proposal_id": "",
        "candidate_key": candidate_key(policy.operation, relationship, model["sha256"]),
        "schema_version": SCHEMA_VERSION,
        "feedback_type": policy.feedback_type,
        "operation": policy.operation,
        "originating_ea_model": model,
        "relationship": relationship,
        "support": {
            "subject_id": assessment["subject_id"],
            "interpretation_id": assessment["interpretation_id"],
            "interpretation_classification": assessment["interpretation_classification"],
            "eligibility_assessment_id": assessment["assessment_id"],
            "supporting_evidence_ids": evidence["eligible_evidence_ids"],
            "supporting_payload_fingerprints": evidence["eligible_payload_fingerprints"],
            "distinct_process_executions": evidence["distinct_process_executions"],
            "evidence_assessed_as_of": evidence["assessed_as_of"],
            # Observations the interpretation cited that do not support the
            # proposal, e.g. disputed ones, kept for provenance.
            "excluded_evidence": evidence["excluded"],
        },
        "semantic_rule": {"id": rule.id, "version": rule.version,
                          "fingerprint": config_fingerprint(rule)},
        "proposal_policy": policy_reference(policy),
        "configuration_provenance": {
            "purpose_profile": context["purpose_profile"],
            "feedback_configuration": context["feedback_configuration"],
            "observation_binding": context["observation_binding"],
            "selected_scope": context["selected_scope"],
            "dto_skeleton": context["dto_skeleton"],
            "interpreter": context["interpreter"],
        },
        "alternative_pattern_assessment": {
            "status": assessment["alternative_pattern_assessment"]["status"],
            "patterns_checked": [p["pattern_id"] for p in
                                 assessment["alternative_pattern_assessment"]["patterns"]],
        },
        "as_of": interpretation["as_of"],
        "rationale": _rationale(relationship, evidence,
                                assessment["alternative_pattern_assessment"], model, rule),
        "limitations": list(dict.fromkeys([*policy.limitations, *rule.limitations])),
        "validation": {"status": PENDING, "checks": []},
        "review": {"status": PENDING, "semantic_review_required": True,
                   "practitioner_approval": PENDING},
    }
    proposal["proposal_id"] = proposal_record_id(proposal)
    return proposal


class ProposalRegistry:
    """At most one active proposal per candidate_key, like EvidenceStore for
    evidence: the same content again is a duplicate; different content for
    the same modification is a revision that replaces the active one and
    records which proposal it supersedes. No proposal history beyond that."""

    def __init__(self):
        self._active = {}
        self.superseded = []

    def __iter__(self):
        return iter(self._active.values())

    def __len__(self):
        return len(self._active)

    def active(self, key):
        return self._active.get(key)

    def add(self, proposal):
        key = proposal["candidate_key"]
        existing = self._active.get(key)
        if existing is None:
            self._active[key] = proposal
            return CREATED
        if existing["proposal_id"] == proposal["proposal_id"]:
            return DUPLICATE
        self.superseded.append({"candidate_key": key, "proposal_id": existing["proposal_id"],
                                "superseded_by": proposal["proposal_id"]})
        self._active[key] = proposal
        return REVISION


def generate_proposals(assessments, interpretations, feedback, registry=None):
    """Proposals for the assessments that authorise one.

    interpretations: dicts, looked up by interpretation_id. Returns
    (registry, [{proposal_id, candidate_key, outcome}])."""
    registry = registry if registry is not None else ProposalRegistry()
    by_id = {i["interpretation_id"]: i for i in interpretations}
    outcomes = []
    for assessment in assessments:
        if assessment["outcome"] != ELIGIBLE:
            continue
        proposal = generate_proposal(assessment, by_id[assessment["interpretation_id"]], feedback)
        outcomes.append({"proposal_id": proposal["proposal_id"],
                         "candidate_key": proposal["candidate_key"],
                         "outcome": registry.add(proposal)})
    return registry, outcomes
