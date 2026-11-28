"""Tests for explicit practitioner review decisions (Checkpoint 4).

A review decision authorises only the exact proposal content it names, and
only when it is intact, relies on a retained valid validation of that
proposal, and lies between the proposal and its application in time.
"""

import copy
import inspect

import pytest

import feedback.review
from application_support import APPLIED_AT, REVIEWED_AT, Feedback
from feedback.proposals import proposal_record_id
from feedback.review import (
    REVIEW_ACCEPTED, REVIEW_INVALID, REVIEW_MISMATCH, REVIEW_REJECTED, REVIEW_REQUIRED,
    ReviewError, assess_review, make_review_decision, review_record_id,
)
from proposal_support import INVESTIGATE_EVENTS


@pytest.fixture(scope="module")
def fb():
    return Feedback()


def assess(fb, decision="default", proposal=None, validations=None, applied_at=APPLIED_AT):
    return assess_review(fb.review if decision == "default" else decision,
                         proposal or fb.proposal,
                         [fb.validation] if validations is None else validations, applied_at)


def failed(result):
    return {c["check"] for c in result["checks"] if not c["passed"]}


def test_decision_schema(fb):
    r = fb.review
    assert r["review_decision_id"] == review_record_id(r)
    assert r["proposal_id"] == fb.proposal["proposal_id"]
    assert r["proposal_content_fingerprint"] == fb.proposal["proposal_id"].removeprefix("proposal:")
    assert r["candidate_key"] == fb.proposal["candidate_key"]
    assert r["supporting_validation_id"] == fb.validation["validation_id"]
    assert (r["schema_version"], r["decision"], r["review_type"], r["reviewed_at"]) == (
        "1.0", "accepted", "simulated", REVIEWED_AT)
    assert r["reviewer_id"] and r["rationale"] and r["semantic_assessment"]
    assert any("reviewer authenticity" in x for x in r["limitations"])
    assert any("Simulated" in x for x in r["limitations"])


def test_acceptance_authorises_the_exact_proposal(fb):
    result = assess(fb)
    assert result["outcome"] == REVIEW_ACCEPTED
    assert not failed(result)


def test_same_inputs_give_the_same_decision(fb):
    assert fb.decide() == fb.review


def test_no_decision_means_pending(fb):
    assert assess(fb, None)["outcome"] == REVIEW_REQUIRED


def test_embedded_status_is_not_authorisation(fb):
    proposal = copy.deepcopy(fb.proposal)
    proposal["review"] = {"status": "accepted", "practitioner_approval": "accepted"}
    # The embedded review is mutable status: the proposal_id does not change ...
    assert proposal_record_id(proposal) == fb.proposal["proposal_id"]
    # ... and it authorises nothing without a review decision.
    assert assess(fb, None, proposal=proposal)["outcome"] == REVIEW_REQUIRED


def test_explicit_rejection(fb):
    rejection = fb.decide(decision="rejected", semantic_assessment="not_appropriate")
    result = assess(fb, rejection)
    assert result["outcome"] == REVIEW_REJECTED
    assert failed(result) == {"review_accepts"}


def test_altered_decision_is_invalid(fb):
    decision = {**fb.review, "rationale": "edited"}
    assert assess(fb, decision)["outcome"] == REVIEW_INVALID
    assert "review_record_intact" in failed(assess(fb, decision))


def test_decision_changed_to_accepted_without_recomputing_id_is_invalid(fb):
    rejection = fb.decide(decision="rejected")
    forged = {**rejection, "decision": "accepted"}
    assert assess(fb, forged)["outcome"] == REVIEW_INVALID


@pytest.mark.parametrize("change", [
    {"rationale": "Altered after review."},
    {"as_of": "2026-10-30T11:00:00Z"},
])
def test_proposal_altered_after_review_with_recomputed_id(fb, change):
    proposal = {**copy.deepcopy(fb.proposal), **change}
    proposal["proposal_id"] = proposal_record_id(proposal)
    result = assess(fb, proposal=proposal)
    assert result["outcome"] == REVIEW_MISMATCH
    assert {"review_refers_to_this_proposal", "reviewed_content_matches_proposal"} <= failed(result)


def test_proposal_altered_after_review_without_recomputed_id(fb):
    proposal = {**copy.deepcopy(fb.proposal), "rationale": "Altered after review."}
    result = assess(fb, proposal=proposal)
    assert result["outcome"] == REVIEW_MISMATCH
    assert "reviewed_content_matches_proposal" in failed(result)


def test_revised_proposal_does_not_inherit_acceptance(fb):
    """Same modification (candidate_key), different supporting evidence."""
    revised = Feedback(events=INVESTIGATE_EVENTS[:1])
    assert revised.proposal["candidate_key"] == fb.proposal["candidate_key"]
    assert revised.proposal["proposal_id"] != fb.proposal["proposal_id"]
    result = assess(fb, fb.review, proposal=revised.proposal,
                    validations=[fb.validation, revised.validation])
    assert result["outcome"] == REVIEW_MISMATCH
    # Its own review would authorise it.
    assert assess(revised, revised.review)["outcome"] == REVIEW_ACCEPTED


def test_unretained_supporting_validation(fb):
    result = assess(fb, validations=[])
    assert result["outcome"] == REVIEW_MISMATCH
    assert "supporting_validation_resolves" in failed(result)


@pytest.mark.parametrize("reviewed_at, applied_at", [
    ("2026-10-30T12:10:00Z", APPLIED_AT),          # after application
    ("2026-10-30T10:00:00Z", APPLIED_AT),          # before the proposal and its validation
])
def test_review_time_out_of_order(fb, reviewed_at, applied_at):
    decision = {**fb.review, "reviewed_at": reviewed_at}
    decision["review_decision_id"] = review_record_id(decision)
    result = assess(fb, decision, applied_at=applied_at)
    assert result["outcome"] == REVIEW_INVALID
    assert "review_temporally_consistent" in failed(result)


def test_review_time_without_timezone(fb):
    decision = {**fb.review, "reviewed_at": "2026-10-30T12:00:00"}
    decision["review_decision_id"] = review_record_id(decision)
    result = assess(fb, decision)
    assert result["outcome"] == REVIEW_INVALID
    assert "review_timestamp_valid" in failed(result)


@pytest.mark.parametrize("changes", [
    {"decision": "approved"}, {"review_type": "automatic"}, {"reviewed_at": "2026-10-30 noon"},
    {"rationale": ""}, {"reviewer_id": ""},
])
def test_unusable_decisions_are_not_recorded(fb, changes):
    with pytest.raises(ReviewError):
        fb.decide(**changes)


def test_acceptance_needs_a_valid_validation_of_this_proposal(fb):
    stale = fb.validate(fb.proposal, "2026-10-30T11:01:00Z", records=fb.run.records[:1])
    assert stale["status"] != "valid_within_supported_constraints"
    with pytest.raises(ReviewError):
        fb.decide(validation=stale)
    other = Feedback(events=INVESTIGATE_EVENTS[:1])
    with pytest.raises(ReviewError):
        make_review_decision(fb.proposal, other.validation, decision="accepted",
                             reviewer_id="r", review_type="simulated", reviewed_at=REVIEWED_AT,
                             semantic_assessment="a", rationale="b")


def test_review_module_never_accepts_automatically():
    source = inspect.getsource(feedback.review)
    for term in ("id-46", "ground_truth", "expected_outcomes", "exp-0"):
        assert term not in source
