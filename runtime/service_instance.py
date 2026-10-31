"""Operational service instances, one per verified operational identity.

Their EA reference is resolved by runtime.validator.BindingValidator from the
selected scope, the DTO skeleton and the binding; nothing is hardcoded here.
"""

from dataclasses import dataclass


class UnverifiedIdentityError(ValueError):
    """The source identity is not the one the binding verifies."""


@dataclass(frozen=True)
class EAReference:
    """Like archimate.model.EAReference, but pinned to the exact model file."""
    model_id: str
    model_sha256: str | None   # None when the selected scope records no hash
    concept_id: str


@dataclass
class ServiceInstance:
    id: str
    source_id: str
    source_identity: str
    ea_reference: EAReference
    identity_binding_id: str


class ServiceInstanceRegistry:
    """Service instances keyed by their verified operational identity
    (source ID, source identity), so repeated events share one instance."""

    def __init__(self):
        self._instances = {}

    def __len__(self):
        return len(self._instances)

    def __iter__(self):
        return iter(self._instances.values())

    def get(self, source_id, source_identity):
        return self._instances.get((source_id, source_identity))

    def get_or_create(self, binding, source_identity, ea_reference):
        """Return (instance, created). An existing instance is updated in place
        with the current binding and EA reference rather than duplicated."""
        if source_identity != binding.identity.source_value:
            raise UnverifiedIdentityError(
                f"Binding {binding.id} verifies '{binding.identity.source_value}', "
                f"not '{source_identity}'")
        key = (binding.source.id, source_identity)
        instance = self._instances.get(key)
        if instance is not None:
            instance.ea_reference = ea_reference
            instance.identity_binding_id = binding.id
            return instance, False
        instance = ServiceInstance(
            id=f"{binding.source.id}:{source_identity}",
            source_id=binding.source.id,
            source_identity=source_identity,
            ea_reference=ea_reference,
            identity_binding_id=binding.id,
        )
        self._instances[key] = instance
        return instance, True
