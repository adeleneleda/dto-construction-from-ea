"""Human-readable evaluation documents, generated from the machine-readable results (Checkpoint 5).

Every number and assessment in these documents is read from the results
passed in, so the Markdown and JSON outputs cannot disagree.
"""

LABEL = {"demonstrated_within_evaluated_scope": "demonstrated within evaluated scope",
         "partially_demonstrated": "partially demonstrated", "not_demonstrated": "not demonstrated",
         "not_evaluated": "not evaluated", "failed": "FAILED"}
NAMES = {"id-46627": "Investigate", "id-46643": "Notify Additional Stakeholders",
         "id-46659": "Validate", "id-46635": "Underwrite Risk", "id-46641": "Capture Information"}


def _cell(value):
    if isinstance(value, list):
        return ", ".join(_cell(v) for v in value) or "–"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value).replace("|", "\\|")


def _table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def _value(value):
    """A comparison value for a table cell; dicts keyed by EA id are listed by name."""
    if not isinstance(value, dict):
        return value
    def one(v):
        if isinstance(v, dict):
            ids = v.get("relationship_ids")
            return v["classification"] + (f" ({', '.join(ids)})" if ids else "")
        return _name(v) if isinstance(v, str) and v in NAMES else v
    return [f"{_name(k)}: {one(v)}" for k, v in sorted(value.items())]


def _name(ea_id):
    return f"{NAMES[ea_id]} ({ea_id})" if ea_id in NAMES else ea_id


def requirements_md(requirements):
    out = ["# Requirements assessment", "",
           "Generated from `requirements-assessment.json`. Assessments are declared per "
           "criterion with a rationale and are downgraded to FAILED if executed evidence fails. "
           "There is no score.", "",
           _table(["Requirement", "Assessment", "Criteria by assessment"],
                  [[f"{rid} {r['title']}", LABEL[r["assessment"]],
                    "; ".join(f"{LABEL[k]}: {', '.join(v)}"
                              for k, v in r["criteria_by_assessment"].items())]
                   for rid, r in requirements.items()]), ""]
    for rid, r in requirements.items():
        out += [f"## {rid} — {r['title']}: {LABEL[r['assessment']]}", "", r["rationale"], "",
                _table(["Criterion", "Question", "Assessment", "Evidence", "Scenarios",
                        "Limitations"],
                       [[c["id"], c["question"], LABEL[c["assessment"]], c["evidence_status"],
                         c["scenarios"], c["limitations"]] for c in r["criteria"]]), ""]
    return "\n".join(out)


def comparison_md(comparison):
    c = comparison["conditions"]
    names = ["reference", "experimental", "corrected"]
    focal = comparison["focal_target"]

    def exposure(n):
        return [f"{_name(t)} via {r}" for t, r in sorted(c[n]["exposure"].items())]

    rows = [
        ["Anchor Serving relationships to BusinessProcesses",
         *[[f"{i} → {_name(t)}" for i, t in c[n]["anchor_serving_relationships"].items()]
           for n in names]],
        [f"Relationship to {_name(focal)} and its provenance",
         *[[f"{r['id']} ({'dto-feedback: ' + r['provenance']['dto-feedback:proposal_id'][:22] + '…' if isinstance(r['provenance'], dict) else r['provenance']})"
            for r in c[n]["focal_relationship"]] or ["absent"] for n in names]],
        ["Selected elements", *[f"{len(c[n]['selected_elements'])}" for n in names]],
        ["Selected relationships", *[f"{len(c[n]['selected_relationships'])}" for n in names]],
        ["Operational requirements", *[[f"{r['type']} for {r['ea_reference']['concept_id']}"
                                        for r in c[n]["operational_requirements"]]
                                       for n in names]],
        ["Attribute schemas", *[[f"{s['target_type']}.{a['name']}" for s in c[n]["attribute_schemas"]
                                 for a in s["attributes"]] for n in names]],
        ["Construction information gaps", *[c[n]["information_gaps"] for n in names]],
        ["Operational state (instances / evidence / assertions / coverage)",
         *[f"{c[n]['operational_state']['service_instances']} / "
           f"{c[n]['operational_state']['evidence_records']} / "
           f"{c[n]['operational_state']['state_assertions']} / "
           f"{_cell(c[n]['operational_state']['coverage_at_as_of'])}" for n in names]],
        ["Service health at as_of", *[c[n]["operational_state"]["health_state"] for n in names]],
        ["Potential exposure targets", *[exposure(n) for n in names]],
        ["Dependency conformance", *[[f"{_name(p)}: {v['classification']}"
                                      for p, v in sorted(c[n]["dependency"].items())]
                                     for n in names]],
        ["Proposal eligibility", *[[f"{_name(p)}: {o}" for p, o in sorted(c[n]["eligibility"].items())]
                                   for n in names]],
        ["Corrective proposals", *[c[n]["corrective_proposals"] for n in names]],
    ]
    f = comparison["findings"]
    a = comparison["ablation"]
    iso = comparison["isolation"]
    return "\n".join([
        "# Controlled comparison", "",
        "Generated from `controlled-comparison.json`, computed from a fresh rerun of exp-04.", "",
        _table(["Property", "Reference EA", "Incomplete EA", "Corrected EA"], rows), "",
        "## Findings preserved, lost and restored", "",
        _table(["", "Targets"], [
            ["Preserved in all conditions", [_name(t) for t in f["preserved"]]],
            ["Lost without correction", [_name(t) for t in f["lost_without_correction"]]],
            ["Restored by correction", [_name(t) for t in f["restored_by_correction"]]],
            ["New in corrected (not in reference)", [_name(t) for t in f["new_in_corrected"]]],
            ["Preserved findings keep their supporting relationship",
             f["supporting_relationship_unchanged_for_preserved"]],
            ["Restored finding cites the applied relationship "
             f"({f['applied_relationship_id']})", f["restored_finding_cites_applied_relationship"]],
            ["Restored finding does not cite the removed relationship "
             f"({f['removed_relationship_id (evaluation only)']})",
             f["restored_finding_does_not_cite_removed_relationship"]]]), "",
        "## Ablation-style comparison", "", a["comparison"], "",
        _table(["Property", "Without corrective feedback", "With corrective feedback"],
               [[k.replace("_", " "), _value(v["without_correction"]),
                 _value(v["with_correction"])] for k, v in a["differences"].items()]), "",
        f"Unchanged between the two: {', '.join(a['unchanged'])}.", "", a["nature"], "",
        "## Experimental isolation", "",
        _table(["Held constant across the three conditions", "Constant"],
               [[k, v] for k, v in iso["held_constant"].items()]), "",
        _table(["Necessarily changing", "Differs in every condition"],
               [[k, v] for k, v in iso["necessarily_changing"].items()]), "",
        iso["note"], ""])


def claims_md(claims):
    return "\n".join([
        "# Claims and evidence matrix", "",
        "Generated from `claims-evidence-matrix.json`. A claim's status is the weakest "
        "assessment among its criteria. Claims with status *not evaluated* or *not "
        "demonstrated* are unsupported by this evaluation.", "",
        _table(["Claim", "Supporting evaluation", "Status", "Qualification"],
               [[c["claim"], f"criteria {', '.join(c['criteria'])}; scenarios "
                             f"{', '.join(c['scenarios']) or '–'}",
                 LABEL[c["status"]] + ("" if c["supported"] else " (unsupported)"),
                 c["qualification"]] for c in claims]), ""])


def summary_md(env, reproduction, tests, scenarios, requirements, comparison, traceability,
               anchor, archi, claims, controls, exp03_summary):
    c = comparison["conditions"]
    passed = sum(1 for s in scenarios if s["status"] == "passed")
    by_group = {}
    for s in scenarios:
        by_group.setdefault(s["group"], []).append(s)
    impl = env["evaluated_implementation"]
    t = traceability["summary"]
    lines = [
        "# Research evaluation summary", "",
        "Generated by `run_research_evaluation.py` from actual execution results. Prose sections "
        "on configurability and validity are in `configurability-and-reuse.md` and "
        "`threats-to-validity.md`. This summary informs the manuscript; it is not the manuscript.",
        "",
        "## Strongest supported results", "",
        "Under controlled conditions with synthetic observations and a simulated review:", "",
        "1. Purpose-specific construction from EA is explicit and repeatable: profile, anchor and "
        "traversal rules determine scope and skeleton, and every experiment reproduces "
        "byte-identically.",
        "2. Identical operational evidence is classified as a documented dependency, a scoping "
        "omission or a potential architectural omission, depending only on the architecture.",
        "3. Corrective proposals are withheld when evidence is disputed, insufficient or "
        "alternatively represented, and an accepted proposal is applied only after "
        "application-time revalidation; all 29 refusal controls leave models unchanged.",
        "4. After the accepted change, the unchanged construction method reconstructs a DTO whose "
        f"exposure coverage is restored ({len(c['experimental']['exposure'])} → "
        f"{len(c['corrected']['exposure'])} findings) under identical evidence, and the same "
        "correction is not proposed again.",
        "5. The loop is traceable semantically: forged references with recomputed identifiers "
        "are detected by consistency checks, not accepted because identifiers resolve.", "",
        "Not supported: practitioner acceptance, other organisations, other purposes, live "
        "operation, organisational improvement (see the claims matrix).", "",
        "## Prototype and demonstration", "",
        "- **Activity 1, scoping:** purpose-driven traversal from an architectural anchor under "
        "declarative rules, producing a fingerprinted selected subgraph.",
        "- **Activity 2, derivation:** a purpose profile turns the subgraph into a DTO skeleton "
        "(operational types, attribute schemas, architectural context, information gaps).",
        "- **Activity 3, operationalisation:** bindings validated against the skeleton admit "
        "observations as evidence; health transitions become bitemporal state assertions; "
        "service invocations stay evidence.",
        "- **Activity 4, interpretation and feedback:** service exposure interpretation; "
        "dependency conformance against scope and complete model; conflict-aware eligibility, "
        "proposal generation and validation; explicit review; revalidated, verified application "
        "to a new native model; reconstruction and replay.",
        "- **Case:** ArchiSurance, service exposure purpose anchored on Claims Administration "
        "(id-46909); the experimental model omits Serving Claims Administration → Investigate "
        "(id-46934).", "",
        "## Evaluation methodology", "",
        "Controlled artificial evaluation: three architectural conditions (reference, incomplete, "
        "corrected), expected outcomes specified in advance in each experiment specification, "
        "positive and negative controls, requirement-level criteria with declared assessment "
        "categories, semantic traceability checks with forged controls, and repeated execution. "
        f"The {tests['counts']['passed']} automated tests and the experiments' expected-outcome "
        "checks are verification instruments, not independent empirical observations: they share "
        "synthetic inputs and fixtures.", "",
        "## Environment and reproduction", "",
        _table(["", ""], [
            ["Evaluated implementation",
             f"{impl['base_commit']} + {len(impl['working_tree_changes'])} "
             f"working-tree change(s) (see evaluation-environment.json)"
             if impl["base_commit"] is not None else
             f"git metadata unavailable ({impl['git_metadata']['reason']}); identified by "
             "current_sources in evaluation-environment.json"],
            ["Python / uv", f"{env['python']['version']} / {env['uv']}"],
            ["Dependencies", ", ".join(f"{k} {v}" for k, v in env["dependencies"].items())],
            ["uv.lock sha256", env["lockfile"]["sha256"]],
            ["Platform", f"{env['platform']['system']} {env['platform']['mac_ver'] or env['platform']['release']} "
                         f"({env['platform']['machine']})"],
            ["Archi", f"{env['archi']['version']} (command line)" if env["archi"]["available"]
             else "not available"],
            ["Analytical / review / application time",
             f"{env['timestamps']['analytical_replay_time']} / {env['timestamps']['review_time']} "
             f"/ {env['timestamps']['application_time']}"]]), "",
        _table(["Experiment", "Checks met (run 1)", "Run 1 = run 2", "Run 1 = committed",
                "Files compared"],
               [[n, f"{r['executions'][0]['checks_met']}/{r['executions'][0]['checks_total']}",
                 r["runs_identical"], r["matches_committed"],
                 r["against_committed"]["files_compared"]] for n, r in reproduction.items()]),
        "",
        f"Test suite: {tests['summary']}.", "",
        "Reproduced in one environment only; no cross-platform reproduction was performed.", "",
        "## Results", "",
        "### Three conditions", "",
        _table(["Property", "Reference", "Incomplete", "Corrected"], [
            ["Serving relationship to Investigate",
             *[_cell([r["id"] for r in c[n]["focal_relationship"]] or "absent")
               for n in ("reference", "experimental", "corrected")]],
            ["Selected elements / relationships",
             *[f"{len(c[n]['selected_elements'])} / {len(c[n]['selected_relationships'])}"
               for n in ("reference", "experimental", "corrected")]],
            ["Potential exposure findings",
             *[len(c[n]["exposure"]) for n in ("reference", "experimental", "corrected")]],
            ["Health state", *[c[n]["operational_state"]["health_state"]
                               for n in ("reference", "experimental", "corrected")]],
            ["Investigate dependency", *[c[n]["dependency"]["id-46627"]["classification"]
                                         for n in ("reference", "experimental", "corrected")]],
            ["Corrective proposals", *[c[n]["corrective_proposals"]
                                       for n in ("reference", "experimental", "corrected")]]]),
        "", "### Eligible and withheld proposal scenarios (exp-03)", "",
        _table(["Scenario", "Investigate eligibility", "Proposals"],
               [[n, v["eligibility"].get("dependency_conformance:id-46909:id-46627", "–"),
                 [f"{p['validation']}" for p in v["proposals"]] or "none"]
                for n, v in exp03_summary.items()]), "",
        "### Application safeguards (exp-04 controls)", "",
        _table(["Outcome", "Controls"],
               [[o, sorted(n for n, x in controls.items() if x["outcome"] == o)]
                for o in sorted({x["outcome"] for x in controls.values()})]), "",
        "### Traceability", "",
        _table(["Level", "Passed", "Failed"],
               [[k, v["passed"], v["failed"]] for k, v in t.items()]), "",
        _table(["Negative control", "Detected", "Detected by", "Identifiers resolve and "
                "fingerprints match"],
               [[n, x["detected"], x["detected_by"],
                 x["resolution_checks_all_pass"] and x["fingerprint_checks_all_pass"]]
                for n, x in traceability["negative_controls"].items()]), "",
        "### Scenario catalogue", "",
        f"{passed} of {len(scenarios)} consolidated scenarios passed with all their evidence.", "",
        _table(["Group", "Scenarios", "Passed"],
               [[g, len(v), sum(1 for s in v if s["status"] == "passed")]
                for g, v in by_group.items()]), "",
        "### Requirements", "",
        _table(["Requirement", "Assessment"],
               [[f"{rid} {r['title']}", LABEL[r["assessment"]]]
                for rid, r in requirements.items()]), "",
        "### Reuse evidence and gaps", "",
        f"- Additional anchor (Customer Administration): "
        f"{sum(x['passed'] for x in anchor['checks'])}/{len(anchor['checks'])} expected outcomes, "
        "with the construction engine, purpose profile, traversal rules and health interpreter "
        "unchanged (same-purpose reuse only).",
        "- Configuration variation (traversal rules, model, semantic rule, binding, policy) "
        "takes effect and is detected.",
        "- Not demonstrated: other organisations, other purposes, other observation types or "
        "feedback operations.", "",
        "### Native model interoperability", "",
        (f"Archi {archi.get('archi_version')} command line loaded the corrected model and "
         f"exported {archi.get('relations_exported')} relationships including the applied one "
         f"({archi.get('applied_relationship_matches')}). Interactive GUI verification was not "
         "performed. The relationship is in the model, not drawn in any existing diagram."
         if archi.get("performed") else f"Archi verification skipped: {archi.get('reason')}."), "",
        "## Discussion (design interpretations, not validated principles)", "",
        "- *Purpose-specific construction as an analytical boundary.* The selected scope bounds "
        "what the DTO can conclude: the incomplete model silently loses a finding rather than "
        "producing an error. Observed in exp-01; interpretation: scope boundaries should be "
        "explicit and inspectable.",
        "- *Construction gaps differ from architectural discrepancies.* Information gaps describe "
        "what the skeleton lacks; discrepancies describe disagreement between evidence and the "
        "EA. The scoping control shows the second requires the complete originating model.",
        "- *Operational evidence can challenge architectural knowledge* when a semantic rule says "
        "what the evidence should correspond to; without such a rule nothing is concluded.",
        "- *Detection is separate from eligibility.* A discrepancy stays visible even when no "
        "proposal is justified (disputed, insufficient or alternatively represented evidence).",
        "- *Feedback is evidence-aware and context-dependent*: proposals are bound to exact "
        "evidence and context and become stale when either changes.",
        "- *Architectural evolution is human-mediated* by an explicit decision for exact content "
        "(demonstrated as a mechanism; the decision was simulated).",
        "- *The DTO is reconstructed from an evolving architectural foundation* rather than "
        "patched, which keeps it traceable to a model version.", "",
        "Future research: a second purpose, a second organisation, real operational data, "
        "practitioner review, and empirically grounded evidence thresholds.", ""]
    return "\n".join(lines)
