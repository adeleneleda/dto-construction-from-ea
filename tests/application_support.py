"""Shared test support for Checkpoint 4 (review decisions and application).

Builds on proposal_support: the experimental DTO, its eligible proposal for
Claims Administration -> Investigate, and an explicit review decision.
Expected values live in the test modules, never here.
"""

from feedback.application import ApplicationContext, apply_proposal
from feedback.proposal_validation import validate_proposal
from feedback.review import make_review_decision
from proposal_support import AS_OF, INVESTIGATE_EVENTS, experimental_dto

REVIEWED_AT = "2026-10-30T12:00:00Z"
APPLIED_AT = "2026-10-30T12:05:00Z"


class Feedback:
    """A proposal, its validation and a review, with an application context."""

    def __init__(self, dto=None, events=INVESTIGATE_EVENTS):
        self.dto = dto or experimental_dto()
        self.run = self.dto.run(events)
        (self.proposal,) = self.run.proposals
        self.validation = self.validate(self.proposal, AS_OF)
        self.review = self.decide(decision="accepted")

    def validate(self, proposal, as_of, records=None):
        d = self.dto
        return validate_proposal(proposal, self.run.interpretations, self.run.assessments,
                                 self.run.records if records is None else records, d.binding,
                                 d.feedback, d.scope, d.skeleton, d.context, as_of)

    def decide(self, proposal=None, validation=None, **changes):
        arguments = {"decision": "accepted", "reviewer_id": "simulated-architecture-reviewer",
                     "review_type": "simulated", "reviewed_at": REVIEWED_AT,
                     "semantic_assessment": "accepted_for_controlled_experiment",
                     "rationale": "Accepted within the controlled test scenario.", **changes}
        return make_review_decision(proposal or self.proposal, validation or self.validation,
                                    **arguments)

    def context(self, dto=None, records=None, validations=None, change_records=(), **changes):
        dto = dto or self.dto
        values = {"model_path": dto.model, "scope": dto.scope, "skeleton": dto.skeleton,
                  "feedback": dto.feedback, "binding": dto.binding,
                  "records": tuple(self.run.records if records is None else records),
                  "interpretations": tuple(self.run.interpretations),
                  "assessments": tuple(self.run.assessments),
                  "validations": tuple(validations or (self.validation,)),
                  "change_records": tuple(change_records)}
        values.update(changes)
        return ApplicationContext(**values)

    def apply(self, output, proposal=None, review="default", context=None, applied_at=APPLIED_AT,
              **kwargs):
        return apply_proposal(proposal or self.proposal,
                              self.review if review == "default" else review,
                              context or self.context(), applied_at, output, **kwargs)
