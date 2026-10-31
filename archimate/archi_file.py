"""Read the concepts of an Archi (.archimate) model file."""

import xml.etree.ElementTree as ET

XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"


def strip_prefix(xsi_type):
    """'archimate:BusinessActor' -> 'BusinessActor'."""
    return xsi_type.split(":", 1)[-1] if xsi_type else ""


def get_name(el):
    # Archi stores the name as an attribute; older versions used a <name> child.
    name = el.get("name")
    if name is None:
        child = el.find("name")
        name = child.text if child is not None else None
    return (name or "").strip()


def get_documentation(el):
    doc = el.find("documentation")
    text = doc.text if doc is not None else el.get("documentation")
    return text if text and text.strip() else None


def get_properties(el):
    # Archi writes <property key=".." value=".."/>; older versions used <properties>.
    return {p.get("key"): p.get("value") for p in el
            if p.tag in ("property", "properties") and p.get("key") is not None}


def load_model(path):
    """Return (model, nodes, relationships) parsed from the .archimate file.

    model: {"id", "name"} of the model itself
    nodes: id -> {"id", "name", "type", "documentation", "properties"}
    relationships: list of node records that also have "source" and "target"
    """
    root = ET.parse(path).getroot()
    model = {"id": root.get("id"), "name": root.get("name")}
    nodes = {}
    relationships = []

    # Model concepts live in <element> tags inside folders; diagram objects are
    # <child> tags, so iterating over <element> skips diagram-only content.
    for el in root.iter("element"):
        el_type = strip_prefix(el.get(XSI_TYPE))
        if el_type.endswith("DiagramModel") or el_type == "SketchModel":
            continue
        record = {"id": el.get("id"), "name": get_name(el), "type": el_type,
                  "documentation": get_documentation(el), "properties": get_properties(el)}
        if el_type.endswith("Relationship"):
            record["source"] = el.get("source")
            record["target"] = el.get("target")
            relationships.append(record)
        nodes[record["id"]] = record

    return model, nodes, relationships


def get_node(nodes, node_id):
    return nodes.get(node_id, {"id": node_id, "name": "<unknown>", "type": "?",
                               "documentation": None, "properties": {}})
