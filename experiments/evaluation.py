"""Check an experiment's observed results against the expected outcomes in its manifest.

This is the only place the ground truth (the removed relationship) meets the
results; the conditions and their comparison are produced without it.
"""

from archimate.archi_file import load_model


def _check(name, expected, observed):
    return {"check": name, "expected": expected, "observed": observed,
            "passed": expected == observed}


def evaluate(spec, experimental_model, reference, experimental, comparison):
    """[{check, expected, observed, passed}] for each expected outcome."""
    expected = spec["expected_outcomes"]
    removed = spec["ground_truth"]["removed_relationship"]
    _, exp_nodes, _ = load_model(experimental_model)

    def scope_ids(condition, key):
        return sorted(item["id"] for item in condition["selected-scope"][key])

    def served(condition):
        return [e["element_id"] for e in
                condition["dto-skeleton"]["architectural_context"]["directly_served_processes"]]

    def exposed(condition):
        return sorted(r["target_ea_id"] for r in condition["interpretations"]["interpretations"]
                      if r["type"] == "potentially_exposed" and r["status"] == "current")

    def health(condition):
        (state,) = condition["evidence"]["state_at_as_of"]
        return state["value"]

    findings = comparison["exposure_findings"]
    concepts = comparison["ea_model"]["concepts"]
    model = expected["experimental_model"]
    scope, skeleton, exposure = (expected["selected_scope"], expected["dto_skeleton"],
                                 expected["exposure_findings"])
    return [
        _check("reference anchor health_status", expected["anchor_health_status"]["reference"],
               health(reference)),
        _check("experimental anchor health_status",
               expected["anchor_health_status"]["experimental"], health(experimental)),
        _check("removed relationship present in experimental model",
               model["removed_relationship_present"], removed["id"] in exp_nodes),
        _check("relationship endpoints present in experimental model",
               sorted(model["endpoints_present"]),
               sorted(i for i in model["endpoints_present"] if i in exp_nodes)),
        _check("other concepts unchanged", model["other_concepts_unchanged"],
               concepts["only_in_reference"] == [removed["id"]]
               and not concepts["only_in_experimental"] and not concepts["changed_in_both"]),
        _check("reference selected elements", scope["reference"]["elements"],
               scope_ids(reference, "elements")),
        _check("reference selected relationships", scope["reference"]["relationships"],
               scope_ids(reference, "relationships")),
        _check("experimental selected elements", scope["experimental"]["elements"],
               scope_ids(experimental, "elements")),
        _check("experimental selected relationships", scope["experimental"]["relationships"],
               scope_ids(experimental, "relationships")),
        _check("reference directly served processes",
               skeleton["directly_served_processes"]["reference"], served(reference)),
        _check("experimental directly served processes",
               skeleton["directly_served_processes"]["experimental"], served(experimental)),
        _check("information gaps unchanged", skeleton["information_gaps_unchanged"],
               comparison["dto_skeleton"]["information_gaps"]["unchanged"]),
        _check("reference potentially exposed", exposure["reference"]["potentially_exposed"],
               exposed(reference)),
        _check("experimental potentially exposed", exposure["experimental"]["potentially_exposed"],
               exposed(experimental)),
        _check("findings no longer established", exposure["no_longer_established"],
               [f["target_ea_id"] for f in findings["no_longer_established"]]),
        _check("findings unchanged", exposure["unchanged"], findings["unchanged"]),
        _check("findings newly established", exposure["newly_established"],
               [f["target_ea_id"] for f in findings["newly_established"]]),
    ]
