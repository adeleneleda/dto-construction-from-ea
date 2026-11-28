"""Practitioner review decisions: an explicit, machine-readable record that one exact proposal was accepted or rejected.

A review decision is a separate artefact. Neither the proposal's embedded
`review` field (mutable status, excluded from its proposal_id) nor its
validation authorises anything. Only a review decision does, and only for
the exact proposal content it names:

- proposal_id and proposal_content_fingerprint: the proposal reviewed. A
  revised proposal (e.g. the same relationship supported by different
  evidence) has another proposal_id and needs its own review, even if the
  architectural modification is identical. The candidate_key is recorded
  too, but it names the modification, not the reviewed content, so it never
  authorises anything on its own.
- supporting_validation_id: the validation result the reviewer relied on.
- reviewer_id, review_type, reviewed_at, decision, semantic_assessment and
  rationale: who decided what, when, on which semantic grounds.

review_decision_id is "review:" + the content fingerprint of the decision
without its own id, so an altered decision no longer matches its id.

Nothing here accepts a proposal automatically: make_review_decision() records
a decision someone (here, a declared simulation) has taken, and
assess_review() checks that a given decision authorises applying a given
proposal at a given time.

Limitation: content identity establishes which content was reviewed, not who
reviewed it. There is no authentication, signature or access control, so a
review decision does not establish reviewer authenticity or production
authorisation.
"""

from feedback.proposal_validation import VALID, validation_record_id
from feedback.proposals import proposal_record_id
from fingerprint import content_fingerprint
from runtime.evidence import EventValidationError, parse_timestamp

SCHEMA_VERSION = "1.0"
ACCEPTED, REJECTED = "accepted", "rejected"
DECISIONS = (ACCEPTED, REJECTED)
SIMULATED, PRACTITIONER = "simulated", "practitioner"
REVIEW_TYPES = (SIMULATED, PRACTITIONER)

# Outcomes of assess_review(), in the order they are reported when several apply.
REVIEW_ACCEPTED = "review_accepted"
REVIEW_REQUIRED = "review_required"      # no review decision: the proposal is pending
REVIEW_INVALID = "review_invalid"        # the decision record itself is unusable
REVIEW_MISMATCH = "review_mismatch"      # the decision is about other content
REVIEW_REJECTED = "review_rejected"      # an intact, matching decision that rejects

LIMITATION = ("Content identity establishes which proposal content was reviewed; it does not "
              "establish reviewer authenticity or production access authorisation.")


class ReviewError(ValueError):
    """A review decision cannot be recorded as requested."""


def review_record_id(decision):
    return "review:" + content_fingerprint(
        {k: v for k, v in decision.items() if k != "review_decision_id"})


def content_fingerprint_of(proposal_id):
    """The content fingerprint a proposal_id ("proposal:<fingerprint>") names."""
    return (proposal_id or "").removeprefix("proposal:")


def make_review_decision(proposal, validation, *, decision, reviewer_id, review_type, reviewed_at,
                         semantic_assessment, rationale):
    """Record an explicit review decision about one exact proposal.

    validation: the validation result the reviewer relied on; it must be a
    result for this proposal. An accepted decision also needs it to be
    valid_within_supported_constraints."""
    if decision not in DECISIONS:
        raise ReviewError(f"decision must be one of {DECISIONS}")
    if review_type not in REVIEW_TYPES:
        raise ReviewError(f"review_type must be one of {REVIEW_TYPES}")
    if not reviewer_id or not rationale or not semantic_assessment:
        raise ReviewError("reviewer_id, semantic_assessment and rationale are required")
    try:
        parse_timestamp(reviewed_at)
    except EventValidationError as e:
        raise ReviewError(f"reviewed_at: {e}") from None
    if proposal_record_id(proposal) != proposal.get("proposal_id"):
        raise ReviewError("The proposal's content does not match its proposal_id")
    if validation.get("proposal_id") != proposal["proposal_id"]:
        raise ReviewError("The validation result is not about this proposal")
    if decision == ACCEPTED and validation.get("status") != VALID:
        raise ReviewError(f"An accepted decision needs a {VALID} validation, not "
                          f"{validation.get('status')}")

    record = {
        "review_decision_id": "",
        "schema_version": SCHEMA_VERSION,
        "proposal_id": proposal["proposal_id"],
        "proposal_content_fingerprint": content_fingerprint_of(proposal["proposal_id"]),
        "candidate_key": proposal["candidate_key"],
        "reviewer_id": reviewer_id,
        "review_type": review_type,
        "decision": decision,
        "reviewed_at": reviewed_at,
        "semantic_assessment": semantic_assessment,
        "supporting_validation_id": validation["validation_id"],
        "rationale": rationale,
        "limitations": [LIMITATION] + (
            ["Simulated review within a controlled experiment: no practitioner was involved, "
             "and no real practitioner acceptance is claimed."] if review_type == SIMULATED
            else []),
    }
    record["review_decision_id"] = review_record_id(record)
    return record


def _check(checks, name, passed, detail, outcome):
    checks.append({"check": name, "passed": bool(passed), "detail": detail,
                   "outcome_if_failed": outcome})
    return bool(passed)


def _time(value):
    try:
        return parse_timestamp(value)
    except EventValidationError:
        return None


def assess_review(decision, proposal, validations, applied_at):
    """Does this review decision authorise applying this exact proposal at applied_at?

    decision: a review decision (dict) or None. validations: retained
    validation results (dicts), in which the decision's
    supporting_validation_id is looked up. Returns {outcome, checks,
    review_decision_id}; outcome is REVIEW_ACCEPTED only if every check passes."""
    checks = []
    if decision is None:
        _check(checks, "review_decision_present", False,
               "No review decision was given: the proposal is pending review and cannot be "
               "applied. The proposal's embedded review status is never consulted.",
               REVIEW_REQUIRED)
        return {"outcome": REVIEW_REQUIRED, "review_decision_id": None, "checks": checks}

    _check(checks, "review_decision_present", True, "A review decision was given.",
           REVIEW_REQUIRED)
    _check(checks, "review_record_intact", review_record_id(decision) ==
           decision.get("review_decision_id"),
           "The decision's content matches its review_decision_id."
           if review_record_id(decision) == decision.get("review_decision_id") else
           "The decision's content does not match its review_decision_id: it has been altered.",
           REVIEW_INVALID)
    _check(checks, "review_schema_supported", decision.get("schema_version") == SCHEMA_VERSION,
           f"Review schema version {decision.get('schema_version')!r}; supported: "
           f"{SCHEMA_VERSION!r}.", REVIEW_INVALID)
    _check(checks, "review_fields_supported",
           decision.get("decision") in DECISIONS and decision.get("review_type") in REVIEW_TYPES
           and bool(decision.get("reviewer_id")) and bool(decision.get("rationale"))
           and bool(decision.get("semantic_assessment")),
           f"Decision {decision.get('decision')!r} by {decision.get('reviewer_id')!r} "
           f"({decision.get('review_type')!r} review).", REVIEW_INVALID)

    # The exact proposal: id, content fingerprint and candidate key.
    proposal_id = proposal.get("proposal_id")
    _check(checks, "review_refers_to_this_proposal", decision.get("proposal_id") == proposal_id,
           f"The decision reviews {decision.get('proposal_id')}; the proposal to apply is "
           f"{proposal_id}." + ("" if decision.get("proposal_id") == proposal_id else
                                " A review authorises only the exact proposal it names."),
           REVIEW_MISMATCH)
    content = proposal_record_id(proposal)
    same_content = (decision.get("proposal_content_fingerprint") == content_fingerprint_of(content)
                    == content_fingerprint_of(proposal_id))
    _check(checks, "reviewed_content_matches_proposal", same_content,
           "The reviewed content fingerprint is that of the proposal's current content."
           if same_content else
           "The reviewed content fingerprint differs from the proposal's current content: the "
           "proposal was altered or revised after review.", REVIEW_MISMATCH)
    _check(checks, "review_candidate_key_matches",
           decision.get("candidate_key") == proposal.get("candidate_key"),
           f"Candidate key {decision.get('candidate_key')!r}.", REVIEW_MISMATCH)

    # The validation the reviewer relied on.
    validation = next((v for v in validations
                       if v.get("validation_id") == decision.get("supporting_validation_id")),
                      None)
    resolved = (validation is not None and validation_record_id(validation) ==
                validation.get("validation_id") and validation.get("proposal_id") == proposal_id)
    _check(checks, "supporting_validation_resolves", resolved,
           f"Validation {decision.get('supporting_validation_id')} is retained, intact and about "
           f"this proposal." if resolved else
           f"Validation {decision.get('supporting_validation_id')} is not retained, has been "
           f"altered, or is about another proposal.", REVIEW_MISMATCH)
    reviewed, applied = _time(decision.get("reviewed_at")), _time(applied_at)
    _check(checks, "review_timestamp_valid", reviewed is not None,
           f"reviewed_at {decision.get('reviewed_at')!r} is " +
           ("an ISO 8601 time with a timezone." if reviewed else
            "not an ISO 8601 time with a timezone."), REVIEW_INVALID)

    # Only for a decision about this exact proposal: is it consistent with it?
    # (For another proposal's decision these would only restate the mismatch.)
    if all(c["passed"] for c in checks if c["outcome_if_failed"] == REVIEW_MISMATCH):
        if decision.get("decision") == ACCEPTED:
            _check(checks, "supporting_validation_valid", validation.get("status") == VALID,
                   f"The supporting validation is {validation.get('status')}; acceptance needs "
                   f"{VALID}.", REVIEW_INVALID)
        # Time order: proposal as_of <= validation <= review <= application.
        proposed = _time(proposal.get("as_of"))
        validated = _time(validation.get("validated_as_of"))
        ordered = (reviewed is not None and applied is not None and proposed is not None
                   and validated is not None and proposed <= validated <= reviewed <= applied)
        _check(checks, "review_temporally_consistent", ordered,
               f"Proposal as_of {proposal.get('as_of')}, validation "
               f"{validation.get('validated_as_of')}, review {decision.get('reviewed_at')}, "
               f"application {applied_at}: " +
               ("in order." if ordered else
                "not in order; a review cannot precede what it reviews or follow the "
                "application."), REVIEW_INVALID)

    intact_and_matching = all(c["passed"] for c in checks)
    if intact_and_matching:
        _check(checks, "review_accepts", decision.get("decision") == ACCEPTED,
               "The decision accepts the proposal." if decision.get("decision") == ACCEPTED else
               "The decision rejects the proposal; the rejection is retained.", REVIEW_REJECTED)

    # A review about other content is a mismatch, even if it is also inconsistent.
    failed = {c["outcome_if_failed"] for c in checks if not c["passed"]}
    outcome = next((o for o in (REVIEW_MISMATCH, REVIEW_INVALID, REVIEW_REJECTED) if o in failed),
                   REVIEW_ACCEPTED)
    return {"outcome": outcome, "review_decision_id": decision.get("review_decision_id"),
            "checks": checks}
