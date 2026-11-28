"""Experimental EA model variants: a copy of an Archi model with one relationship removed.

The copy is made by editing the file text, so every other byte stays as it
was and the same input always gives the same output. The result is checked
against the same removal applied to the parsed XML tree, so the text edit
cannot remove or change anything else.

Removed: the relationship's <element>, every diagram connection showing it
(with any connection attached to such a connection), and their IDs in
targetConnections attributes. A relationship that another relationship
refers to is refused rather than removed together with its dependants.
"""

import re
import xml.etree.ElementTree as ET

from archimate.archi_file import XSI_TYPE, get_name, strip_prefix


class VariantError(ValueError):
    """The requested variant cannot be created from this model."""


def _parse(text):
    return ET.fromstring(text.encode("utf-8"))


def _canonical(root_or_text):
    """Whitespace-insensitive canonical XML, for comparing two models' content."""
    text = root_or_text if isinstance(root_or_text, str) else ET.tostring(root_or_text, "unicode")
    return ET.canonicalize(xml_data=re.sub(r"^<\?xml[^>]*\?>", "", text), strip_text=True)


def find_relationship(root, relationship_id):
    """The relationship's <element>; raises if it is missing or not a relationship."""
    for el in root.iter("element"):
        if el.get("id") == relationship_id:
            if not strip_prefix(el.get(XSI_TYPE)).endswith("Relationship"):
                raise VariantError(f"{relationship_id} is not a relationship")
            return el
    raise VariantError(f"No relationship {relationship_id} in the model")


def view_references(root, relationship_id):
    """Diagram connections to remove with the relationship: those showing it,
    and connections attached to those, as [(view element, connection)]."""
    connections = {}
    for view in root.iter("element"):
        if strip_prefix(view.get(XSI_TYPE)).endswith("DiagramModel"):
            for conn in view.iter("sourceConnection"):
                connections[conn.get("id")] = (view, conn)
    found = {cid for cid, (_, conn) in connections.items()
             if conn.get("archimateRelationship") == relationship_id}
    while True:
        attached = {cid for cid, (_, conn) in connections.items() if cid not in found
                    and (conn.get("source") in found or conn.get("target") in found)}
        if not attached:
            break
        found |= attached
    return [connections[cid] for cid in sorted(found)]


def _without_ids(value, ids):
    return " ".join(token for token in value.split() if token not in ids)


def _remove_tag(text, tag, concept_id):
    """Remove the one line-aligned <tag ... id="concept_id"> element, children included."""
    pattern = re.compile(
        rf'^[ \t]*<{tag}\b[^>]*?\sid="{re.escape(concept_id)}"[^>]*?(?:/>|>.*?</{tag}>)[ \t]*\r?\n',
        re.MULTILINE | re.DOTALL)
    text, count = pattern.subn("", text)
    if count != 1:
        raise VariantError(f"Expected one <{tag}> with id {concept_id}, found {count}")
    return text


def _remove_target_connections(text, ids):
    def edit(match):
        remaining = _without_ids(match.group(2), ids)
        return f'{match.group(1)}targetConnections="{remaining}"' if remaining else ""
    return re.sub(r'(\s)targetConnections="([^"]*)"',
                  lambda m: edit(m) if set(m.group(2).split()) & ids else m.group(0), text)


def _remove_structurally(root, relationship_id, connection_ids):
    """The same removal on a parsed tree, to check the text edit against."""
    parent_of = {child: parent for parent in root.iter() for child in parent}
    doomed = [el for el in root.iter()
              if (el.tag == "element" and el.get("id") == relationship_id)
              or (el.tag == "sourceConnection" and el.get("id") in connection_ids)]
    for el in doomed:
        parent_of[el].remove(el)
    for el in root.iter():
        value = el.get("targetConnections")
        if value is not None and set(value.split()) & connection_ids:
            remaining = _without_ids(value, connection_ids)
            if remaining:
                el.set("targetConnections", remaining)
            else:
                del el.attrib["targetConnections"]
    return root


def _dangling_references(root, removed_ids):
    """(element id, attribute) pairs that still mention a removed ID."""
    return sorted((el.get("id"), name) for el in root.iter() for name, value in el.attrib.items()
                  if name != "id" and set(value.split()) & removed_ids)


def remove_relationship(original_text, relationship_id):
    """Return (variant text, removal report) for the model without the relationship."""
    root = _parse(original_text)
    rel = find_relationship(root, relationship_id)
    source_id, target_id = rel.get("source"), rel.get("target")
    names = {el.get("id"): get_name(el) for el in root.iter("element")}

    referring = sorted(el.get("id") for el in root.iter("element")
                       if relationship_id in (el.get("source"), el.get("target")))
    if referring:
        raise VariantError(f"Relationships {', '.join(referring)} refer to {relationship_id}; "
                           "removing it would leave them dangling")

    refs = view_references(root, relationship_id)
    connection_ids = {conn.get("id") for _, conn in refs}

    text = _remove_tag(original_text, "element", relationship_id)
    for cid in sorted(connection_ids):
        text = _remove_tag(text, "sourceConnection", cid)
    text = _remove_target_connections(text, connection_ids)

    variant = _parse(text)
    expected = _remove_structurally(_parse(original_text), relationship_id, connection_ids)
    if _canonical(variant) != _canonical(expected):
        raise VariantError("Text edit changed more than the relationship and its view references")
    dangling = _dangling_references(variant, connection_ids | {relationship_id})
    if dangling:
        raise VariantError(f"References to removed concepts remain: {dangling}")
    remaining_ids = {el.get("id") for el in variant.iter("element")}
    missing = {source_id, target_id} - remaining_ids
    if missing:
        raise VariantError(f"Relationship endpoints missing after removal: {sorted(missing)}")

    report = {
        "relationship": {
            "id": relationship_id,
            "type": strip_prefix(rel.get(XSI_TYPE)),
            "source": {"id": source_id, "name": names.get(source_id)},
            "target": {"id": target_id, "name": names.get(target_id)},
        },
        "view_references": [
            {"view_id": view.get("id"), "view_name": get_name(view), "connection_id": conn.get("id")}
            for view, conn in refs
        ],
    }
    return text, report


def is_structural_removal(original_text, variant_text, relationship_id):
    """Whether variant_text is exactly original_text without the relationship and
    its view references (ignoring formatting)."""
    root = _parse(original_text)
    connection_ids = {conn.get("id") for _, conn in view_references(root, relationship_id)}
    expected = _remove_structurally(root, relationship_id, connection_ids)
    return _canonical(_parse(variant_text)) == _canonical(expected)


def read_model_text(path):
    """The model file as text, line endings untouched."""
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write_model_text(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
