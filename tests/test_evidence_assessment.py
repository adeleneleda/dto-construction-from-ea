"""Tests for conflict-aware evidence assessment (Checkpoint 3, safeguard 1).

An evidence identity (source, event ID) with more than one distinct payload
known at the assessment time is disputed; identical repeats are one
payload; the result does not depend on arrival order.
"""

import inspect

import pytest

import runtime.evidence_assessment
from fingerprint import content_fingerprint
from proposal_support import CONFLICT, SUBJECT, VALIDATE_SUBJECT, event, evidence_id, \
    experimental_dto
from runtime.evidence import CONFLICT as CONFLICT_OUTCOME, CREATED, DUPLICATE
from runtime.evidence_assessment import DISPUTED, UNDISPUTED, assess_evidence

AS_OF = "2026-10-30T11:01:00Z"
LATE = event("invocation-001", process="validate", execution="exec-1",
             ingestion_time="2026-10-30T11:30:00Z")


@pytest.fixture(scope="module")
def dto():
    return experimental_dto()


def test_versions_keep_every_distinct_payload(dto):
    store, _, outcomes = dto.register([CONFLICT[0], CONFLICT[0], CONFLICT[1]])
    assert [o["outcome"] for o in outcomes] == [CREATED, DUPLICATE, CONFLICT_OUTCOME]
    # The store itself is unchanged: first payload kept, conflict flagged.
    assert len(store) == 1 and len(store.conflicts) == 1
    versions = store.versions()
    assert [v.operational_identities["process"] for v in versions] == ["investigate", "validate"]


def test_identical_duplicates_are_one_undisputed_payload(dto):
    store, _, _ = dto.register([event(), event(), event()])
    assessment = assess_evidence(store.versions(), AS_OF)
    identity = assessment.identities[evidence_id("invocation-001")]
    assert identity.status == UNDISPUTED
    assert identity.payload_fingerprints == [content_fingerprint(event())]
    assert len(assessment.records) == 1


def test_conflicting_payloads_dispute_the_identity(dto):
    store, _, _ = dto.register(CONFLICT)
    assessment = assess_evidence(store.versions(), AS_OF)
    identity = assessment.identities[evidence_id("invocation-101")]
    assert identity.status == DISPUTED
    assert identity.payload_fingerprints == sorted(content_fingerprint(e) for e in CONFLICT)
    assert (identity.known_since, identity.disputed_since) == (
        "2026-10-30T10:30:05Z", "2026-10-30T10:30:07Z")
    assert assessment.disputed_ids() == [evidence_id("invocation-101")]
    assert assessment.undisputed_records() == []
    # Neither payload is dropped.
    assert len(assessment.records) == 2


def test_arrival_order_does_not_matter(dto):
    forward, _, _ = dto.register(CONFLICT)
    backward, _, _ = dto.register(list(reversed(CONFLICT)))
    # The store retains a different first payload...
    assert next(iter(forward)).raw_event != next(iter(backward)).raw_event
    # ...but the assessment is the same.
    assert assess_evidence(forward.versions(), AS_OF).to_dict() == \
        assess_evidence(backward.versions(), AS_OF).to_dict()


def test_conflict_discovered_later_does_not_affect_earlier_assessment(dto):
    store, _, _ = dto.register([event(), LATE])
    before = assess_evidence(store.versions(), AS_OF)
    identity = before.identities[evidence_id("invocation-001")]
    assert identity.status == UNDISPUTED
    assert identity.payloads_known_after_as_of == [content_fingerprint(LATE)]
    after = assess_evidence(store.versions(), "2026-10-30T11:31:00Z")
    assert after.status(evidence_id("invocation-001")) == DISPUTED


def test_later_payload_does_not_hide_an_earlier_one_in_reverse_order(dto):
    # The late payload arrives first and is the one the store retains; the
    # earlier-known payload is still assessed at the historical time.
    store, _, _ = dto.register([LATE, event()])
    assessment = assess_evidence(store.versions(), AS_OF)
    assert assessment.status(evidence_id("invocation-001")) == UNDISPUTED
    assert [r.raw_event for r in assessment.records] == [event()]


def test_interpretation_reports_disputed_evidence(dto):
    run = dto.run(CONFLICT)
    investigate, validate = run.interpretation(SUBJECT), run.interpretation(VALIDATE_SUBJECT)
    # Each account is interpreted for the subject it names; neither is preferred.
    assert investigate["classification"] == "potential_missing_relationship"
    assert validate["classification"] == "documented_dependency"
    for record in (investigate, validate):
        assert record["evidence_assessment"]["disputed_evidence_ids"] == [
            evidence_id("invocation-101")]
        assert record["evidence_assessment"]["undisputed_evidence_ids"] == []
        (dispute,) = record["evidence_assessment"]["disputes"]
        assert dispute["competing_payload_fingerprints"] == sorted(
            content_fingerprint(e) for e in CONFLICT)
        assert any("is disputed" in c for c in record["unresolved_conditions"])


def test_conflict_records_are_preserved_for_provenance(dto):
    run = dto.run(CONFLICT)
    (conflict,) = run.store.conflicts
    assert conflict["incoming"].raw_event == CONFLICT[1]
    excluded = run.assessment()["evidence"]["excluded"]
    assert {e["payload_fingerprint"] for e in excluded} == {content_fingerprint(e)
                                                           for e in CONFLICT}
    assert {e["kind"] for e in excluded} == {"disputed"}


def test_assessment_has_no_scenario_specific_logic():
    source = inspect.getsource(runtime.evidence_assessment)
    for term in ("id-46", "Investigate", "claims-admin", "ground_truth", "exp-0"):
        assert term not in source


# --- Temporal metadata (Checkpoint 5) ------------------------------------------
# A payload counts from the later of its ingestion and event time, and its
# known_since / disputed_since metadata follow the same rule.

def test_payload_ingested_before_its_event_time_counts_from_the_event_time(dto):
    early = event("invocation-201", event_time="2026-10-30T10:30:00Z",
                  ingestion_time="2026-10-30T10:00:00Z")
    store, _, _ = dto.register([early])
    assert assess_evidence(store.versions(), "2026-10-30T10:15:00Z").identities == {}
    identity = assess_evidence(store.versions(), AS_OF).identities[evidence_id("invocation-201")]
    assert identity.known_since == "2026-10-30T10:30:00Z"


def test_disputed_since_is_when_the_second_payload_counts(dto):
    first = event("invocation-202", event_time="2026-10-30T10:00:00Z",
                  ingestion_time="2026-10-30T10:00:05Z")
    second = event("invocation-202", process="validate", event_time="2026-10-30T10:40:00Z",
                   ingestion_time="2026-10-30T10:10:00Z")
    store, _, _ = dto.register([first, second])
    assert assess_evidence(store.versions(), "2026-10-30T10:20:00Z").status(
        evidence_id("invocation-202")) == UNDISPUTED
    identity = assess_evidence(store.versions(), AS_OF).identities[evidence_id("invocation-202")]
    assert identity.status == DISPUTED
    assert (identity.known_since, identity.disputed_since) == (
        "2026-10-30T10:00:05Z", "2026-10-30T10:40:00Z")
