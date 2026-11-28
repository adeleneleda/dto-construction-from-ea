"""Validate a source binding against the selected scope and DTO skeleton,
and incoming events against that binding.

Validation only decides whether an event is eligible to be associated with
the bound EA concept; it creates no service instance and stores no evidence.
Invalid mappings raise an explicit error (a quarantine can come later).
"""

from dataclasses import dataclass

from construction.profile import PROFILE_DIR, load_profile
from runtime.evidence import EventValidationError, parse_timestamp
from runtime.service_instance import EAReference

# Review statuses under which a binding's identity mapping may be used.
REVIEWED_STATUSES = ("verified", "reviewed_for_synthetic_test")

# Event contracts: the fields an event must carry besides those the binding
# names (identity, semantic and temporal fields).
EVENT_CONTRACTS = {
    "status_transition": ("event_id", "source_id"),
}


class BindingValidationError(ValueError):
    """A binding cannot be used with the selected scope and DTO skeleton."""


def check_same_model(scope_data, skeleton):
    """(model_id, model_sha256) of the selected scope, after checking that the
    DTO skeleton was built from the same model. Hashes are compared only when
    both files record one."""
    source = scope_data.get("source", {})
    model_id, model_sha256 = source.get("model_id"), source.get("sha256")
    if not model_id:
        raise BindingValidationError("Selected scope has no source.model_id")
    skeleton_source = skeleton.get("source", {})
    skeleton_sha256 = skeleton_source.get("model_sha256")
    if (skeleton_source.get("model_id") != model_id
            or (model_sha256 and skeleton_sha256 and skeleton_sha256 != model_sha256)):
        raise BindingValidationError(
            "DTO skeleton was built from a different model than the selected scope")
    return model_id, model_sha256


@dataclass(frozen=True)
class EligibleEvent:
    """An event that may be associated with an EA concept under a binding."""
    event_id: str
    source_id: str
    source_identity: str
    attribute: str
    value: str
    ea_reference: EAReference
    ea_name: str
    binding_id: str


class BindingValidator:
    """Checks a binding once on construction; validate_event() then checks
    each incoming event against it."""

    def __init__(self, binding, scope_data, skeleton, profile=None):
        self.binding = binding
        self.scope_data = scope_data
        self.skeleton = skeleton
        self.profile = profile or self._skeleton_profile()
        self.ea_reference, self.ea_name = self._validate_binding()

    def _skeleton_profile(self):
        recorded = self.skeleton.get("purpose_profile", {})
        if not recorded.get("file"):
            raise BindingValidationError("DTO skeleton records no purpose_profile.file")
        profile = load_profile(PROFILE_DIR / recorded["file"])
        if profile.id != recorded.get("id"):
            raise BindingValidationError(
                f"Purpose profile {recorded['file']} has id {profile.id}, "
                f"but the DTO skeleton was built with {recorded.get('id')}")
        return profile

    def _validate_binding(self):
        binding, identity = self.binding, self.binding.identity

        # 1. The identity mapping has been reviewed.
        if identity.verification_status not in REVIEWED_STATUSES:
            raise BindingValidationError(
                f"Binding {binding.id}: review status '{identity.verification_status}' "
                f"is not one of {REVIEWED_STATUSES}")

        # 2. The scope and skeleton describe the same model.
        model_id, model_sha256 = check_same_model(self.scope_data, self.skeleton)

        # 3. The EA target exists, has the profile's anchor type, and is the skeleton's anchor.
        concept_id = identity.target_ea_id
        element = next((e for e in self.scope_data.get("elements", [])
                        if e["id"] == concept_id), None)
        if element is None:
            raise BindingValidationError(f"EA target {concept_id} is not in the selected scope")
        if element["type"] != self.profile.anchor_type:
            raise BindingValidationError(
                f"EA target {concept_id} is a {element['type']}, "
                f"not a {self.profile.anchor_type}")
        reference = {"model_id": model_id, "concept_id": concept_id}
        if self.skeleton.get("anchor", {}).get("ea_reference") != reference:
            raise BindingValidationError(
                f"EA target {concept_id} is not the DTO skeleton's anchor")
        if not any(req["type"] == identity.operational_type and req["ea_reference"] == reference
                   for req in self.skeleton.get("operational_requirements", [])):
            raise BindingValidationError(
                f"DTO skeleton has no {identity.operational_type} requirement for {concept_id}")

        # 4. The semantic contract is known and fits the skeleton's attribute schema.
        if binding.semantic.event_contract not in EVENT_CONTRACTS:
            raise BindingValidationError(
                f"Binding {binding.id}: unknown event contract "
                f"'{binding.semantic.event_contract}'")
        self._check_attribute_schema()

        return (EAReference(model_id=model_id, model_sha256=model_sha256, concept_id=concept_id),
                element["name"])

    def _check_attribute_schema(self):
        """The binding's target attribute is in the skeleton's schema for the
        operational type, and allows no values the schema does not."""
        target_type = self.binding.identity.operational_type
        name = self.binding.semantic.target_attribute
        attributes = [attribute
                      for schema in self.skeleton.get("attribute_schemas", [])
                      if schema["target_type"] == target_type
                      for attribute in schema["attributes"]
                      if attribute["name"] == name]
        if not attributes:
            raise BindingValidationError(f"DTO skeleton has no attribute {target_type}.{name}")
        allowed = attributes[0].get("allowed_values")
        extra = [v for v in self.binding.semantic.allowed_values
                 if allowed is not None and v not in allowed]
        if extra:
            raise BindingValidationError(
                f"Binding {self.binding.id} allows {name} values the DTO skeleton does not: "
                f"{extra}")

    def validate_event(self, event):
        """Return the EligibleEvent, or raise EventValidationError."""
        binding = self.binding
        identity, semantics, temporal = binding.identity, binding.semantic, binding.temporal

        # 1. The event carries every field its contract and the binding require.
        required = (*EVENT_CONTRACTS[semantics.event_contract], identity.source_field,
                    semantics.source_field, temporal.event_time_field,
                    temporal.ingestion_time_field)
        missing = [name for name in required if event.get(name) in (None, "")]
        if missing:
            raise EventValidationError(
                f"Event does not follow the {semantics.event_contract} contract; "
                f"missing {missing}")
        event_id = event["event_id"]

        # 2. The source is the bound one.
        if event["source_id"] != binding.source.id:
            raise EventValidationError(
                f"Unexpected evidence source '{event['source_id']}' in event {event_id} "
                f"(binding {binding.id} expects '{binding.source.id}')")

        # 3. The reported identity is the one the binding maps.
        if event[identity.source_field] != identity.source_value:
            raise EventValidationError(
                f"Unresolved service identity '{event[identity.source_field]}' "
                f"in event {event_id}")

        # 4. The reported value belongs to the allowed enum.
        value = event[semantics.source_field]
        if value not in semantics.allowed_values:
            raise EventValidationError(
                f"Invalid {semantics.target_attribute} '{value}' in event {event_id}; "
                f"expected one of {semantics.allowed_values}")

        # 5. The temporal contract: both times are ISO 8601 with a timezone.
        parse_timestamp(event[temporal.event_time_field])
        parse_timestamp(event[temporal.ingestion_time_field])

        return EligibleEvent(
            event_id=event_id,
            source_id=event["source_id"],
            source_identity=event[identity.source_field],
            attribute=semantics.target_attribute,
            value=value,
            ea_reference=self.ea_reference,
            ea_name=self.ea_name,
            binding_id=binding.id,
        )
