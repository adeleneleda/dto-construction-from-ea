"""Classes for the ArchiMate elements and relationships in a selected EA scope."""

from dataclasses import dataclass, field

# Relationship directions, as seen from a given element.
DIRECTIONS = ("incoming", "outgoing")


@dataclass(frozen=True)
class EAReference:
    model_id: str
    concept_id: str


@dataclass
class EAElement:
    id: str
    name: str
    documentation: str | None = None
    properties: dict = field(default_factory=dict)


class ApplicationComponent(EAElement):
    pass


class ApplicationService(EAElement):
    pass


class BusinessProcess(EAElement):
    pass


class BusinessFunction(EAElement):
    pass


# ArchiMate type name -> class, for the element types a selected scope may contain.
ELEMENT_CLASSES = {
    "ApplicationComponent": ApplicationComponent,
    "ApplicationService": ApplicationService,
    "BusinessProcess": BusinessProcess,
    "BusinessFunction": BusinessFunction,
}


@dataclass
class EARelationship:
    id: str
    type: str
    source_id: str
    target_id: str
    name: str | None = None
    documentation: str | None = None
    properties: dict = field(default_factory=dict)


class EAGraph:
    """Elements and relationships keyed by original ArchiMate ID, with lookups
    by direction. Relationship direction is always the one stored in the model."""

    def __init__(self, elements, relationships):
        self.elements = elements
        self.relationships = relationships
        self._incoming = {element_id: [] for element_id in elements}
        self._outgoing = {element_id: [] for element_id in elements}
        for rel in relationships.values():
            self._outgoing.setdefault(rel.source_id, []).append(rel)
            self._incoming.setdefault(rel.target_id, []).append(rel)

    def get_element(self, element_id):
        try:
            return self.elements[element_id]
        except KeyError:
            raise KeyError(f"No element with id {element_id}") from None

    def get_incoming_relationships(self, element_id, relationship_type=None):
        """Relationships whose target is element_id."""
        self.get_element(element_id)
        return [rel for rel in self._incoming[element_id]
                if relationship_type is None or rel.type == relationship_type]

    def get_outgoing_relationships(self, element_id, relationship_type=None):
        """Relationships whose source is element_id."""
        self.get_element(element_id)
        return [rel for rel in self._outgoing[element_id]
                if relationship_type is None or rel.type == relationship_type]

    def get_related_elements(self, element_id, relationship_type=None, direction=None):
        """Elements at the other end of element_id's relationships.

        relationship_type: only follow relationships of this type (default: any)
        direction: "incoming", "outgoing", or None for both
        Each element is returned once, even if several relationships lead to it.
        """
        if direction is not None and direction not in DIRECTIONS:
            raise ValueError(f"direction must be one of {DIRECTIONS} or None")

        related = {}
        if direction in (None, "outgoing"):
            for rel in self.get_outgoing_relationships(element_id, relationship_type):
                related.setdefault(rel.target_id, self.elements[rel.target_id])
        if direction in (None, "incoming"):
            for rel in self.get_incoming_relationships(element_id, relationship_type):
                related.setdefault(rel.source_id, self.elements[rel.source_id])
        return list(related.values())
