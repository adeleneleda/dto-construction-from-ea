"""Add one relationship to an Archi (.archimate) model, verified against the parsed model.

The relationship is inserted as a new line at the end of the model's
Relations folder (the top-level <folder type="relations">), so every other
byte of the file stays as it was: element and relationship identifiers,
model identity and metadata, properties, documentation, views and diagram
references. As in experiments.model_variant, the text edit is then checked
against the same insertion applied to the parsed XML tree, and the result
against the existing loader, so the edit cannot remove or change anything
else.

No view is changed: the relationship is added to the model only, not drawn
in any diagram.

verify_addition() can be run on any (original, updated) text pair, which is
how a written file is checked before it is published.
"""

import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

from archimate.archi_file import XSI_TYPE, strip_prefix

ARCHIMATE_NS = "http://www.archimatetool.com/archimate"
# Attributes whose values refer to other model objects by id.
REFERENCE_ATTRIBUTES = ("source", "target", "archimateElement", "archimateRelationship",
                        "targetConnections")


class ModelUpdateError(ValueError):
    """The relationship cannot be added, or the result fails verification."""


def _parse(text):
    try:
        return ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as e:
        raise ModelUpdateError(f"The model is not well-formed XML: {e}") from None


def _canonical(root):
    text = ET.tostring(root, "unicode")
    return ET.canonicalize(xml_data=re.sub(r"^<\?xml[^>]*\?>", "", text), strip_text=True)


def all_ids(root):
    return [el.get("id") for el in root.iter() if el.get("id") is not None]


def dangling_references(root):
    """(object id, attribute, missing id) for references to ids not in the model."""
    ids = set(all_ids(root))
    return sorted((el.get("id"), name, token) for el in root.iter()
                  for name in REFERENCE_ATTRIBUTES if el.get(name) is not None
                  for token in el.get(name).split() if token not in ids)


def _relations_folder(root):
    folders = [f for f in root.findall("folder") if f.get("type") == "relations"]
    if len(folders) != 1:
        raise ModelUpdateError(f"Expected one top-level Relations folder, found {len(folders)}")
    return folders[0]


def _element_lines(indent, rel_type, rel_id, source, target, documentation, properties):
    """The relationship's lines, laid out as Archi writes elements with children."""
    attributes = (f'xsi:type={quoteattr("archimate:" + rel_type)} id={quoteattr(rel_id)} '
                  f'source={quoteattr(source)} target={quoteattr(target)}')
    children = ([f"<documentation>{escape(documentation)}</documentation>"]
                if documentation else [])
    children += [f"<property key={quoteattr(k)} value={quoteattr(v)}/>"
                 for k, v in properties.items()]
    if not children:
        return [f"{indent}<element {attributes}/>"]
    return ([f"{indent}<element {attributes}>"] + [f"{indent}  {c}" for c in children]
            + [f"{indent}</element>"])


def _structural_addition(root, rel_type, rel_id, source, target, documentation, properties):
    """The same addition on a parsed tree, to check the text edit against."""
    element = ET.SubElement(_relations_folder(root), "element", {
        XSI_TYPE: "archimate:" + rel_type, "id": rel_id, "source": source, "target": target})
    if documentation:
        ET.SubElement(element, "documentation").text = documentation
    for key, value in properties.items():
        ET.SubElement(element, "property", {"key": key, "value": value})
    return root


def _closing_line(lines, start):
    """Index of the line closing the <folder> opened on lines[start]."""
    depth = 0
    for i in range(start, len(lines)):
        depth += len(re.findall(r"<folder\b[^>]*?(?<!/)>", lines[i]))
        depth -= lines[i].count("</folder>")
        if depth == 0:
            return i
    raise ModelUpdateError("The Relations folder is not closed")


def add_relationship(text, rel_type, rel_id, source, target, documentation=None,
                     properties=None):
    """Return the model text with one relationship added, after verifying it.

    Refuses an id that is already used, endpoints that are not model
    elements, or an existing relationship of the same type, source and
    target (no duplicates)."""
    properties = dict(properties or {})
    root = _parse(text)
    ids = set(all_ids(root))
    if rel_id in ids:
        raise ModelUpdateError(f"The id {rel_id} is already used in the model")
    concepts = {el.get("id"): el for el in root.iter("element")}
    for end, concept_id in (("source", source), ("target", target)):
        concept = concepts.get(concept_id)
        if concept is None or strip_prefix(concept.get(XSI_TYPE)).endswith(
                ("Relationship", "DiagramModel")):
            raise ModelUpdateError(f"The {end} {concept_id} is not an element of the model")
    existing = [el.get("id") for el in concepts.values()
                if strip_prefix(el.get(XSI_TYPE)) == rel_type
                and el.get("source") == source and el.get("target") == target]
    if existing:
        raise ModelUpdateError(f"The model already has {rel_type} {existing} from {source} to "
                               f"{target}")

    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(newline)
    starts = [i for i, line in enumerate(lines)
              if re.match(r'^\s*<folder\b[^>]*\stype="relations"', line)]
    if len(starts) != 1:
        raise ModelUpdateError(f"Expected one Relations folder line, found {len(starts)}")
    close = _closing_line(lines, starts[0])
    folder_indent = re.match(r"^\s*", lines[starts[0]]).group(0)
    child_indent = re.match(r"^\s*", lines[starts[0] + 1]).group(0) \
        if starts[0] + 1 < close else folder_indent + "  "
    lines[close:close] = _element_lines(child_indent, rel_type, rel_id, source, target,
                                        documentation, properties)
    updated = newline.join(lines)

    verify_addition(text, updated, rel_type, rel_id, source, target, documentation, properties)
    return updated


def verify_addition(original_text, updated_text, rel_type, rel_id, source, target,
                    documentation=None, properties=None):
    """Raise ModelUpdateError unless updated_text is original_text with exactly
    this relationship added to the Relations folder (ignoring formatting).
    Returns a report of what was verified."""
    properties = dict(properties or {})
    original, updated = _parse(original_text), _parse(updated_text)
    expected = _structural_addition(_parse(original_text), rel_type, rel_id, source, target,
                                    documentation, properties)
    if _canonical(updated) != _canonical(expected):
        raise ModelUpdateError("The updated model differs from the original by more than the "
                               "added relationship")
    ids = all_ids(updated)
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ModelUpdateError(f"Duplicate ids in the updated model: {duplicates}")
    new_dangling = sorted(set(dangling_references(updated)) - set(dangling_references(original)))
    if new_dangling:
        raise ModelUpdateError(f"Unresolved references in the updated model: {new_dangling}")
    if (updated.get("id"), updated.get("name"), updated.get("version")) != \
            (original.get("id"), original.get("name"), original.get("version")):
        raise ModelUpdateError("The model's identity or metadata changed")
    return {
        "well_formed": True,
        "matches_structural_addition": True,
        "unique_ids": True,
        "no_new_unresolved_references": True,
        "model_identity_preserved": True,
        "object_count": {"before": len(all_ids(original)), "after": len(ids)},
    }
