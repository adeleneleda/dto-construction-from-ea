"""Apply an explicitly accepted corrective proposal to a new EA model version, after revalidating it.

apply_proposal() is given one proposal, one review decision (or None) and
the application context: the EA model that would be modified, the selected
scope and DTO skeleton constructed from exactly that model, the feedback
configuration, the observation binding, every evidence payload known to the
application, and the retained interpretation, eligibility, validation and
change records. It is never given, and never reads, any other model,
experiment specification, ground truth or expected outcome.

Immediately before modifying anything it:
  1. revalidates the proposal at applied_at with the existing validator
     (feedback.proposal_validation.validate_proposal), against the model being
     modified and the evidence and conflicts known at applied_at; the
     proposal's historical as_of and earlier validation are not reused
  2. checks that the review decision accepts exactly this proposal, relied on
     a retained valid validation, and precedes the application
     (feedback.review.assess_review)
  3. checks that the change has not already been applied to this model
Only if all of this succeeds is the relationship added
(archimate.model_update.add_relationship), written to a temporary file,
verified with the existing loader, and then moved to output_path. The
originating model is never written to. Every attempt yields an application
result; a successful one also yields an architectural change record.

Outcomes (first applicable one is reported):
  unsupported_operation    the proposal asks for something not implemented
  invalid_proposal         application-time validation: invalid
  review_required          no review decision: the proposal is pending
  review_invalid           the review decision is altered or inconsistent
  review_mismatch          the review is about other content
  review_rejected          an intact, matching review rejects the proposal
  already_applied          this proposal's change is already in this model
  stale_proposal           application-time validation: stale
  model_integrity_failure  the application context or the written model
                           fails integrity verification; nothing is published
  application_failed       any other failure; nothing is published
  applied

Supported: adding a ServingRelationship from an ApplicationService to a
BusinessProcess (the validator refuses everything else). An applied change
modifies the architectural model only; it does not establish that the
organisation itself has changed.
"""

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from archimate.archi_file import load_model
from archimate.model_update import ModelUpdateError, add_relationship, verify_addition
from experiments.model_variant import read_model_text
from feedback.proposal_validation import (
    INVALID,
    OPERATION_CHECKS,
    STALE,
    VALID,
    validate_proposal,
)
from feedback.review import REVIEW_ACCEPTED, assess_review
from fingerprint import content_fingerprint, sha256_of
from interpreters.dependency_conformance import ResolutionContextError, load_resolution_context
from runtime.evidence import EventValidationError, parse_timestamp
from runtime.validator import BindingValidationError

SCHEMA_VERSION = "1.0"

APPLIED = "applied"
UNSUPPORTED_OPERATION = "unsupported_operation"
INVALID_PROPOSAL = "invalid_proposal"
ALREADY_APPLIED = "already_applied"
STALE_PROPOSAL = "stale_proposal"
MODEL_INTEGRITY_FAILURE = "model_integrity_failure"
APPLICATION_FAILED = "application_failed"

# Properties written on the added relationship, so the model itself says
# where the relationship came from and the same change is recognised later.
PROPERTY_PREFIX = "dto-feedback:"
PROPOSAL_PROPERTY = PROPERTY_PREFIX + "proposal_id"

LIMITATIONS = (
    "The change modifies the architectural model only; it does not establish that the "
    "organisation has changed or that the relationship holds outside the controlled scenario.",
    "Structural, evidential and provenance validation do not establish semantic "
    "appropriateness; that rests on the recorded review decision.",
    "The relationship is added to the model, not drawn in any existing view.",
)


@dataclass(frozen=True)
class ApplicationContext:
    model_path: object          # the EA model that would be modified (path)
    scope: dict                 # selected scope constructed from exactly that model
    skeleton: dict              # DTO skeleton constructed from that scope
    feedback: object            # feedback.config.FeedbackConfig
    binding: object             # runtime.invocation.ObservationBinding
    records: tuple              # every evidence payload known to the application
    interpretations: tuple      # retained interpretation records (dicts)
    assessments: tuple          # retained eligibility assessments (dicts)
    validations: tuple          # retained validation results (dicts)
    change_records: tuple = ()  # retained architectural change records (dicts)


def relationship_id_for(proposal):
    """A deterministic id for the relationship a proposal adds, in Archi's
    "id-<32 hex>" form. Derived from the exact proposal only."""
    digest = hashlib.sha256(f"architecture-change-relationship:{proposal['proposal_id']}"
                            .encode("utf-8")).hexdigest()
    return f"id-{digest[:32]}"


def record_id(prefix, record, id_field):
    return f"{prefix}:" + content_fingerprint({k: v for k, v in record.items() if k != id_field})


def _model_ref(path, model_id=None):
    path = Path(path)
    return {"file": path.name, "model_id": model_id, "sha256": sha256_of(path)}


def _already_applied(proposal, model_sha256, nodes, change_records):
    """The change record (or the relationship) showing that this proposal's
    change is in this model, or None."""
    for record in change_records:
        if (record.get("proposal_id") == proposal.get("proposal_id")
                and record.get("updated_model", {}).get("sha256") == model_sha256):
            return {"change_id": record["change_id"],
                    "relationship_id": record["applied_relationship"]["relationship_id"]}
    for node in nodes.values():
        if node["properties"].get(PROPOSAL_PROPERTY) == proposal.get("proposal_id"):
            return {"change_id": None, "relationship_id": node["id"]}
    return None


def _verify_written(path, original_text, original_nodes, model_id, rel, rel_id, documentation,
                    properties):
    """Verify a written model file with the structural check and the loader."""
    report = verify_addition(original_text, read_model_text(path), rel["type"], rel_id,
                             rel["source_ea_id"], rel["target_ea_id"], documentation, properties)
    model, nodes, relationships = load_model(path)
    added = nodes.get(rel_id)
    equivalent = [r["id"] for r in relationships if r["type"] == rel["type"]
                  and r["source"] == rel["source_ea_id"] and r["target"] == rel["target_ea_id"]]
    changed = sorted(i for i in original_nodes if nodes.get(i) != original_nodes[i])
    loader = {
        "model_id_preserved": model["id"] == model_id,
        "relationship_present": bool(added and added["type"] == rel["type"]
                                     and added["source"] == rel["source_ea_id"]
                                     and added["target"] == rel["target_ea_id"]),
        "equivalent_direct_relationships": equivalent,
        "exactly_one_equivalent_relationship": equivalent == [rel_id],
        "existing_concepts_unchanged": not changed,
        "concept_count": {"before": len(original_nodes), "after": len(nodes)},
    }
    if not (loader["model_id_preserved"] and loader["relationship_present"]
            and loader["exactly_one_equivalent_relationship"]
            and loader["existing_concepts_unchanged"]
            and len(nodes) == len(original_nodes) + 1):
        raise ModelUpdateError(f"The written model fails loader verification: {loader}")
    return {**report, "loader": loader}


class OutputExistsError(Exception):
    """The output path holds a different file, and replacing it was not requested."""


def apply_proposal(proposal, review_decision, context, applied_at, output_path, *,
                   serialise=None, replace_existing=False):
    """Try to apply one proposal. Returns (application result, change record
    or None, application-time validation result or None).

    Output policy: the verified model is written to a unique temporary file
    next to output_path. If output_path does not exist, the temporary file
    becomes output_path. If it exists with exactly the same bytes (a
    deterministic rerun with equivalent inputs), it is kept as it is. If it
    exists with different content, nothing is published and the attempt
    fails, unless replace_existing is True.

    serialise: test hook to stand in for writing the model text (e.g. to
    simulate a serialisation fault); the result is verified as usual."""
    model_path, output_path = Path(context.model_path), Path(output_path)
    before = sha256_of(model_path)
    state = {"validation": None, "review": None, "already": None, "updated": None,
             "change": None, "integrity": None}

    def finish(outcome, rationale):
        validation, review = state["validation"], state["review"]
        after = sha256_of(model_path)
        result = {
            "application_id": "",
            "schema_version": SCHEMA_VERSION,
            "proposal_id": proposal.get("proposal_id"),
            "candidate_key": proposal.get("candidate_key"),
            "review_decision_id": (review_decision or {}).get("review_decision_id"),
            "application_validation_id": validation["validation_id"] if validation else None,
            "applied_at": applied_at,
            "outcome": outcome,
            "applied": outcome == APPLIED,
            "rationale": rationale,
            "application_validation": None if validation is None else {
                "validation_id": validation["validation_id"], "status": validation["status"],
                "validated_as_of": validation["validated_as_of"],
                "failed_checks": validation["failed_checks"]},
            "review_assessment": review,
            "already_applied_by": state["already"],
            "originating_model": {"file": model_path.name, "sha256_before": before,
                                  "sha256_after": after, "unchanged": before == after},
            "updated_model": state["updated"],
            "change_id": state["change"]["change_id"] if state["change"] else None,
            "integrity_verification": state["integrity"],
        }
        result["application_id"] = record_id("application", result, "application_id")
        return result, state["change"], validation

    try:
        parse_timestamp(applied_at)
    except EventValidationError as e:
        return finish(APPLICATION_FAILED, f"The application time is not usable: {e}")
    if output_path.exists() and output_path.resolve() == model_path.resolve():
        return finish(APPLICATION_FAILED, "The output path is the originating model; an "
                                          "originating model is never overwritten.")

    # 1. The application context describes exactly the model being modified.
    try:
        resolution = load_resolution_context(model_path, context.scope, context.skeleton)
    except (ResolutionContextError, BindingValidationError) as e:
        return finish(MODEL_INTEGRITY_FAILURE,
                      f"The application context does not describe the model being modified: "
                      f"{str(e).replace(str(model_path), model_path.name)}")

    # 2. Revalidate in the application-time context (never the historical one).
    validation = validate_proposal(proposal, list(context.interpretations),
                                   list(context.assessments), list(context.records),
                                   context.binding, context.feedback, context.scope,
                                   context.skeleton, resolution, applied_at)
    state["validation"] = validation
    failed = set(validation["failed_checks"])

    # 3. The review decision authorises exactly this proposal at this time.
    review = assess_review(review_decision, proposal, list(context.validations), applied_at)
    state["review"] = review

    # 4. Not already applied to this model.
    model, nodes, _ = load_model(model_path)
    state["already"] = _already_applied(proposal, before, nodes, context.change_records)

    if failed & set(OPERATION_CHECKS):
        return finish(UNSUPPORTED_OPERATION,
                      f"The proposal requests a modification this prototype does not support "
                      f"({sorted(failed & set(OPERATION_CHECKS))}); only adding a supported "
                      f"relationship is implemented.")
    if validation["status"] == INVALID:
        return finish(INVALID_PROPOSAL, f"Application-time validation found the proposal "
                                        f"invalid: {validation['failed_checks']}.")
    if review["outcome"] != REVIEW_ACCEPTED:
        failed_review = [c["check"] for c in review["checks"] if not c["passed"]]
        return finish(review["outcome"], f"The review decision does not authorise applying "
                                         f"this proposal: {failed_review}.")
    if state["already"]:
        return finish(ALREADY_APPLIED,
                      f"The model already contains this proposal's change "
                      f"({state['already']}); nothing was added.")
    if validation["status"] == STALE:
        return finish(STALE_PROPOSAL,
                      f"The proposal was accepted, but application-time validation found it "
                      f"stale: {validation['failed_checks']}. The context it rests on has "
                      f"changed; a reassessed proposal would need a new review.")
    assert validation["status"] == VALID

    # 5. Add the relationship to a new model version and verify it before publishing.
    rel = proposal["relationship"]
    rel_id = relationship_id_for(proposal)
    documentation = (f"Added by corrective architectural feedback: proposal "
                     f"{proposal['proposal_id']}, accepted by review "
                     f"{review_decision['review_decision_id']} "
                     f"({review_decision['review_type']}), applied at {applied_at}.")
    properties = {PROPOSAL_PROPERTY: proposal["proposal_id"],
                  PROPERTY_PREFIX + "review_decision_id": review_decision["review_decision_id"],
                  PROPERTY_PREFIX + "review_type": review_decision["review_type"],
                  PROPERTY_PREFIX + "applied_at": applied_at}
    original_text = read_model_text(model_path)
    temporary = None
    try:
        updated_text = add_relationship(original_text, rel["type"], rel_id, rel["source_ea_id"],
                                        rel["target_ea_id"], documentation, properties)
        if serialise is not None:
            updated_text = serialise(updated_text)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(prefix=f".{output_path.name}.", suffix=".tmp",
                                        dir=output_path.parent)
        temporary = Path(name)
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as f:
            f.write(updated_text)
        state["integrity"] = _verify_written(temporary, original_text, nodes, model["id"], rel,
                                             rel_id, documentation, properties)
        if sha256_of(model_path) != before:
            raise ModelUpdateError("The originating model changed during application")
        if output_path.exists() and not replace_existing:
            if output_path.read_bytes() != temporary.read_bytes():
                raise OutputExistsError(f"{output_path.name} already exists with different "
                                        f"content; it was not overwritten")
            temporary.unlink()           # identical output from equivalent inputs: keep it
        else:
            os.replace(temporary, output_path)
    except OutputExistsError as e:
        temporary.unlink(missing_ok=True)
        return finish(APPLICATION_FAILED, f"Nothing was published: {e}.")
    except ModelUpdateError as e:
        if temporary:
            temporary.unlink(missing_ok=True)
        return finish(MODEL_INTEGRITY_FAILURE, f"The updated model failed integrity "
                                               f"verification and was not published: {e}")
    except Exception as e:   # anything else: report it, publish nothing
        if temporary:
            temporary.unlink(missing_ok=True)
        return finish(APPLICATION_FAILED, f"Application failed and nothing was published: "
                                          f"{type(e).__name__}: {e}")

    updated = {**_model_ref(output_path, model["id"]), "predecessor_sha256": before}
    state["updated"] = updated
    change = {
        "change_id": "",
        "schema_version": SCHEMA_VERSION,
        "proposal_id": proposal["proposal_id"],
        "candidate_key": proposal["candidate_key"],
        "review_decision_id": review_decision["review_decision_id"],
        "application_validation_id": validation["validation_id"],
        "applied_at": applied_at,
        "feedback_type": proposal["feedback_type"],
        "operation": proposal["operation"],
        "originating_model": {"file": model_path.name, "model_id": model["id"],
                              "sha256": before},
        "updated_model": updated,
        "applied_relationship": {
            "relationship_id": rel_id, "type": rel["type"],
            "source_ea_id": rel["source_ea_id"], "source_name": rel["source_name"],
            "target_ea_id": rel["target_ea_id"], "target_name": rel["target_name"],
            "folder": "Relations", "documentation": documentation, "properties": properties},
        "views_changed": [],
        "integrity_verification": state["integrity"],
        "application_status": APPLIED,
        "limitations": list(LIMITATIONS),
    }
    change["change_id"] = record_id("architecture-change", change, "change_id")
    state["change"] = change
    return finish(APPLIED, f"The accepted proposal was revalidated at {applied_at} and its "
                           f"{rel['type']} {rel_id} from {rel['source_name']} to "
                           f"{rel['target_name']} was added to a new model version.")
