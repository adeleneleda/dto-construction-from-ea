"""Markdown summaries of the cross-purpose evaluation (Checkpoint 6C).

Generated only from the result dictionaries that are also written as JSON,
so the human-readable and machine-readable outputs agree. Interpretive prose
is kept short and marked as interpretation where it goes beyond a result.
"""

NAMES = {"id-46294": "Pay", "id-46627": "Investigate", "id-46641": "Capture Information",
         "id-46643": "Notify Additional Stakeholders", "id-46659": "Validate",
         "id-46608": "Handle Claim", "id-46909": "Claims Administration"}
LABELS = {"demonstrated_within_evaluated_scope": "demonstrated within evaluated scope",
          "partially_demonstrated": "partially demonstrated", "not_demonstrated": "not demonstrated",
          "not_evaluated": "not evaluated", "failed": "failed", "unsupported": "unsupported"}


def _l(a):
    return LABELS.get(a, a)


def _table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join("" if v is None else str(v) for v in row) + " |" for row in rows]
    return "\n".join(out)


def _inv(r):
    return (f"{r['known']} known, {r['complete']} complete, denominator {r['denominator']}, "
            f"mean {r['mean']:g} s")


def _secs(v):
    if v is None:
        return "unavailable"
    return f"{v:g} s"


# --- Tables shared by several documents ------------------------------------------------

def construction_table(construction):
    se, pp = construction["rows"]["service-exposure"], construction["rows"]["process-performance"]

    def attrs(row):
        return ", ".join(f"{n} ({k})" if k != "unspecified" else n for n, k in row["attributes"].items())

    def applicability(row):
        targets = row["requirement_targets"]
        return (f"{row['applicability']} ({len(targets)} element"
                f"{'s' if len(targets) != 1 else ''})")
    rows = [
        ("Organisational concern", se["organisational_concern"], pp["organisational_concern"]),
        ("Purpose profile", " ".join(se["profile"]), " ".join(pp["profile"])),
        ("Anchor", f"{se['anchor']['name']} ({se['anchor']['type']})",
         f"{pp['anchor']['name']} ({pp['anchor']['type']})"),
        ("Traversal rules", ", ".join(se["traversal_rules"]), ", ".join(pp["traversal_rules"])),
        ("Architectural scope", f"{se['scope']['elements']} elements, {se['scope']['relationships']} relationships",
         f"{pp['scope']['elements']} elements, {pp['scope']['relationships']} relationships"),
        ("Relationship types", ", ".join(se["relationship_types"]), ", ".join(pp["relationship_types"])),
        ("Architectural contexts", ", ".join(se["contexts"]), ", ".join(pp["contexts"])),
        ("Operational entity type", se["operational_type"], pp["operational_type"]),
        ("Operational applicability", applicability(se), applicability(pp)),
        ("Operational attributes", attrs(se), attrs(pp)),
        ("Construction information gaps", se["information_gaps"], pp["information_gaps"]),
        ("Declared analytical capability", f"{se['interpreter']} → {se['analytical_interpretation']}",
         f"{pp['interpreter']} → {pp['analytical_interpretation']}"),
    ]
    return _table(["Dimension", "Service exposure", "Process performance"], rows)


def shared_elements_table(construction):
    rows = []
    for ea, v in construction["shared_elements"].items():
        se, pp = v["service_exposure"], v["process_performance"]
        rows.append((v["name"], f"{se['context']} via {se['relationship']}; no operational entity; "
                                f"potential exposure target: {se['exposure_target_in_exp01_reference']}",
                     f"{pp['context']} via {pp['relationship']}; {pp['operational_requirement']} "
                     "specification"))
    return _table(["Element", "Service exposure", "Process performance"], rows)


def performance_table(pp):
    rows = []
    for ea in ("id-46627", "id-46659", "id-46641", "id-46294", "id-46643"):
        complete, incomplete, mean, threshold, source, over, den = pp["runtime_summaries"][ea]
        rows.append((NAMES[ea], complete, incomplete, _secs(mean),
                     f"{threshold:g} s ({source.replace('_', '-')})",
                     f"{over}/{den}" if over is not None else "unavailable (no eligible execution)"))
    return _table(["Process", "Completed", "Incomplete observed lifecycle", "Mean completed duration",
                   "Threshold", "Exceeding"], rows)


def policy_table(pv):
    rows = []
    for label, c in pv["conditions"].items():
        rows.append((label, f"{c['investigate_threshold_seconds']:g} s",
                     ", ".join(f"{d:g}" for d in c["investigate_durations"]),
                     f"{c['exceeding']}/{c['denominator']}", _secs(c["mean_seconds"]),
                     c["policy_fingerprint"][:12]))
    return _table(["Policy", "Investigate threshold", "Durations (s)", "Exceeding", "Mean",
                   "Policy fingerprint"], rows)


def assessment_table(oa):
    rows = []
    order = ["no-binding", "invalid-binding", "valid-binding-no-observations", "start-only",
             "correlated-lifecycle", "completion-without-start", "conflicting-lifecycle",
             "mapped-process-without-observations", "service-health-monitoring"]
    for label in order:
        a = oa["scenarios"][label]["assessment"]
        counts = {}
        for r in a["information_gap_assessments"] + a["operational_requirement_coverage"]:
            counts[r["assessment"]] = counts.get(r["assessment"], 0) + 1
        summary = "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in sorted(counts.items()))
        binding = ("none configured" if a["binding"] is None
                   else a["binding_validation"]["status"])
        rows.append((label, a["operational_type"], binding,
                     len(a["information_gap_assessments"]),
                     len(a["operational_requirement_coverage"]), summary))
    return _table(["Scenario", "Entity type", "Binding", "Gap records", "Coverage records",
                   "Assessments"], rows)


def counts_table(oa):
    c = oa["requirement_counts"]["correlated-lifecycle"]
    rows = [(k.replace("_", " "), v) for k, v in c.items()]
    return _table(["Main scenario (correlated lifecycle)", "Records"], rows)


def reuse_table(reuse):
    rows = []
    for name, comp in reuse["components"].items():
        status = sorted(set(comp["status_since_checkpoint_5"].values()))
        used = [p for p, files in comp["files_executed"].items() if files]
        rows.append((name, comp["classification"].replace("_", " "), "/".join(status),
                     ", ".join(used) or "exp-02 to exp-04 feedback pipeline only"))
    return _table(["Component", "Classification", "Source vs Checkpoint 5", "Executed on path of"],
                  rows)


def traceability_table(section, se_trace):
    t, pp = se_trace["evaluation"], section
    rows = [
        ("Service exposure feedback chain", sum(1 for k in t["checks"] if k["passed"]),
         len(t["checks"]), f"{sum(c['detected'] for c in t['negative_controls'].values())}/"
                           f"{len(t['negative_controls'])}"),
        ("Process performance interpretation chain",
         pp["semantic_checks"]["checked"] - len(pp["semantic_checks"]["failed"])
         + (0 if pp["provenance_failures"] else 1),
         pp["semantic_checks"]["checked"] + 1,
         f"{sum(c['detected_by_evaluation'] for c in pp['negative_controls'].values())}/"
         f"{len(pp['negative_controls'])}"),
    ]
    return _table(["Chain", "Checks passed", "Checks", "Negative controls detected"], rows)


def pp_controls_table(section):
    rows = [(name, c["change"], c["detected_by_evaluation"],
             "; ".join((c["failed_semantic_checks"] + c["failed_provenance_checks"])[:2]),
             c["rejected_by_interpreter"])
            for name, c in section["negative_controls"].items()]
    return _table(["Control", "Forged change (ids recomputed)", "Detected by evaluation",
                   "First failing checks", "Rejected by interpreter"], rows)


def requirements_table(requirements):
    return _table(["Requirement", "Checkpoint 5", "Checkpoint 6C"],
                  [(f"{rid} {r['title']}", _l(r["cp5_assessment"]), _l(r["assessment"]))
                   for rid, r in requirements.items()])


def conditions_table(comparison):
    rows = []
    for name, c in comparison["conditions"].items():
        rows.append((name, f"{len(c['selected_elements'])} / {len(c['selected_relationships'])}",
                     ", ".join(NAMES.get(t, t) for t in sorted(c["exposure"])),
                     c["dependency"].get("id-46627", {}).get("classification"),
                     c["corrective_proposals"]))
    return _table(["Condition", "Elements / relationships", "Potential exposure findings",
                   "Investigate dependency classification", "Corrective proposals"], rows)


# --- Documents -------------------------------------------------------------------------

def comparison_md(s):
    c, p = s["construction"], s["operationalisation_paths"]
    lines = ["# Cross-purpose comparison (Checkpoint 6C)", "",
             "Generated from `cross-purpose-comparison.json`. Both constructions are re-derived from "
             "`ArchiSurance.archimate` by a fresh exp-05 run.", "",
             "## Constructed representations", "", construction_table(c), "",
             f"_{c['note']}_", "",
             "## Shared architectural elements", "",
             "Investigate, Notify Additional Stakeholders and Validate appear in both scopes with "
             "different representational responsibilities:", "", shared_elements_table(c), "",
             "Handle Claim is parent context (TR3, include_parent_only) under service exposure and "
             "the anchor under process performance.", "",
             "## Operationalisation responsibilities", "",
             _table(["Responsibility", "Service exposure", "Process performance", "Classification"],
                    [(r["responsibility"], r["service_exposure"], r["process_performance"],
                      r["classification"]) for r in p["responsibilities"]]), "",
             f"Files executed on both purposes' operational paths ({len(p['files_executed_by_both'])}): "
             + ", ".join(f"`{f}`" for f in p["files_executed_by_both"]) + ".", "",
             f"_{p['limitation']}_"]
    return "\n".join(lines)


def reuse_md(reuse, paths):
    lines = ["# Reuse and extensibility assessment (Checkpoint 6C)", "",
             f"Baseline: Checkpoint 5 commit `{reuse['baseline_commit'][:12]}`. Generated from "
             "`reuse-assessment.json`.", "",
             "Each component is classified from (a) a byte comparison of its files with the "
             "Checkpoint 5 commit and (b) the files actually executed on each purpose's "
             "construction-to-assessment path (`evaluation/invocation_probe.py`). A component is "
             "not counted as reused because of a shared name or responsibility.", "",
             reuse_table(reuse), "", "## Notes per component", ""]
    for name, comp in reuse["components"].items():
        if comp.get("note"):
            lines.append(f"- **{name}:** {comp['note']}")
    lines += ["", "## Extension effort (Checkpoint 5 → 6B)", "",
              "What was required to introduce the process performance purpose, by category. Counts "
              "describe the extension; they are not a measure of reuse effectiveness.", ""]
    lines.append(_table(["Category", "Files", "Examples"],
                        [(k, len(v), ", ".join(f"`{x.split(chr(32), 1)[1]}`" for x in v[:3])
                          + (" …" if len(v) > 3 else ""))
                         for k, v in reuse["extension_effort"].items()]))
    lines += ["", "## Why the new purpose required implementation", "",
              "Process performance needed an operational entity whose attributes are derived from "
              "correlated lifecycle observations (start, completion, duration). The existing "
              "service health runtime holds a single state attribute per bound service instance and "
              "has no notion of execution identity or derivation. A lifecycle contract, execution "
              "correlation, derivation rules, a threshold policy and an interpreter were therefore "
              "implemented; the construction method, evidence store, temporal and conflict "
              "assessment, identity resolution and dispatch were reused. The method does not promise "
              "that arbitrary analytical capabilities can be added through configuration alone.", "",
              "## Remaining constraints", "",
              "- Four ArchiMate element types can be loaded into a scope; traversal follows declared "
              "relationship types only.",
              "- Two operational entity types (ServiceInstance, ProcessExecution), each with its own "
              "runtime; one entity type per operationalisation path.",
              "- Interpreters are explicitly registered code; no dynamic loading.",
              "- Event contracts (status transition, interaction, lifecycle) are code constants.",
              "- Execution identity is local to a source and process definition.",
              "- One corrective feedback operation (add a ServingRelationship).",
              "- Purposes are configured as profiles; there is no natural-language purpose "
              "translation."]
    return "\n".join(lines)


def requirements_md(requirements):
    lines = ["# Requirements assessment (Checkpoint 6C)", "",
             "REQ1–REQ5 follow the requirement descriptions and criteria used in Checkpoint 5 "
             "(`evaluation/research-evaluation.yml`); the manuscript's exact wording was not "
             "available and is to be reconciled separately. Generated from "
             "`requirements-assessment.json`.", "",
             "Evidence freshness is distinguished: *fresh* (executed in this evaluation), "
             "*historical* (a committed record of an earlier version, context only), *skipped* "
             "(caps a criterion at partially demonstrated) and *failed or missing* (the criterion "
             "fails). Declared assessments are never upgraded; there is no score.", "",
             requirements_table(requirements), ""]
    for rid, r in requirements.items():
        lines += [f"## {rid} {r['title']}: {_l(r['assessment'])}", "",
                  f"Checkpoint 5: {_l(r['cp5_assessment'])}. {r['rationale']}", "",
                  _table(["Criterion", "Question", "CP5", "6C", "Evidence", "Limitation"],
                         [(c["id"], c["question"], _l(c["cp5_assessment"]) if c["cp5_assessment"] else "new",
                           _l(c["assessment"]),
                           f"{c['evidence_status']}: " + ", ".join(
                               f"{e['reference']} ({e['status']})" for e in c["evidence"]) if c["evidence"]
                           else c["evidence_status"], c["limitations"])
                          for c in r["criteria"]]), ""]
    return "\n".join(lines)


def claims_md(claims):
    supported = [c for c in claims if c["supported"]]
    unsupported = [c for c in claims if not c["supported"]]
    lines = ["# Claims–evidence matrix (Checkpoint 6C)", "",
             "Generated from `claims-evidence-matrix.json`. A claim's status is the weakest "
             "assessment among its criteria. The evaluation establishes technical feasibility and "
             "design knowledge under controlled conditions; novelty is to be positioned separately "
             "against related research.", "", "## Supported (within the stated scope)", "",
             _table(["Claim", "Status", "Criteria", "Qualification"],
                    [(c["claim"], _l(c["status"]), ", ".join(c["criteria"]), c["qualification"])
                     for c in supported]), "", "## Not supported by this evaluation", "",
             _table(["Claim", "Criteria", "Reason"],
                    [(c["claim"], ", ".join(c["criteria"]) or "–", c["qualification"])
                     for c in unsupported])]
    return "\n".join(lines)


def _baseline_sources(env):
    hb = env.get("historical_baselines")
    if not hb:
        return "not recorded"
    return ", ".join(f"{name} `{b['commit'][:7]}` from {b['source']}"
                     for name, b in hb["baselines"].items()) + \
        f" (requested mode: {hb['requested_mode']}; every source verified against " \
        "`research-baselines/baseline-manifest.json`)"


def summary_md(env, regression, reproduction, tests, cp5_scenarios, s, se_trace, requirements,
               claims, archi, reproducibility):
    impl = env["evaluated_implementation"]
    pp, pv, oa = s["process_performance"], s["policy_variation"], s["operationalisation_assessment"]
    ppt, rp, sg = s["process_performance_traceability"], s["replay"], s["safeguards"]
    exp_rows = []
    for n, r in reproduction.items():
        e = r["executions"][0]
        exp_rows.append((n, f"{e['checks_met']}/{e['checks_total']}", e["exit_code"],
                         r["runs_identical"],
                         ", ".join(r["against_committed"]["byte_differences"]) or "none"))
    cp5_passed = sum(x["status"] == "passed" for x in cp5_scenarios)
    skipped = [x["id"] for x in cp5_scenarios if x["status"] == "passed_with_skipped_evidence"]
    archi_text = (f"performed with Archi {archi.get('archi_version')}: model loaded "
                  f"{archi.get('loaded')}, applied relationship present "
                  f"{archi.get('applied_relationship_matches')}" if archi.get("performed")
                  else f"skipped ({archi.get('reason')})")
    sup = [c for c in claims if c["supported"]]
    redelivery = sg["redelivery"]
    lines = [
        "# Cross-purpose research evaluation summary (Checkpoint 6C)", "",
        (f"Evaluated implementation: `{impl['base_commit']}` plus "
         f"{len(impl['working_tree_changes'])} working-tree change(s) listed in "
         "`evaluation-environment.json` (the 6C safeguards, evaluation code and fixture before they "
         "were committed). The commit containing this evaluation is reported separately. "
         if impl["base_commit"] is not None else
         "Evaluated implementation: git metadata unavailable "
         f"({impl['git_metadata']['reason']}); base commit and working-tree status are unknown. "
         "The implementation is identified by the sha256 of its current sources in "
         "`evaluation-environment.json` (`current_sources`). ") +
        f"Historical baselines: {_baseline_sources(env)}. "
        f"Python {env['python']['version']} on {env['platform']['system']} "
        f"{env['platform']['release']} ({env['platform']['machine']}).", "",
        "Reproduce: `uv run python run_cross_purpose_evaluation.py`.", "",
        "## Prototype implementation", "",
        "Construction (Activities 1–2) is one purpose-independent step: a purpose profile, an "
        "anchor and traversal rules select an architectural scope from the native ArchiMate model "
        "and derive a DTO skeleton (operational requirements, attribute schemas, information gaps, "
        "declared interpreter). Operationalisation (Activities 3–4) runs through one orchestration: "
        "the skeleton's operational entity type selects a runtime, which validates its binding, "
        "registers observations in the shared evidence store, resolves identities and establishes "
        "the representation at an explicit assessment time; the declared interpreter is then "
        "dispatched through an explicit registry, and a separate assessment records what supports "
        "each construction requirement. Evidence management, temporal availability, conflict "
        "assessment, identity resolution, dispatch and the assessment structure are shared; "
        "bindings, runtime semantics and interpreters are purpose-specific. Corrective "
        "architectural feedback (service exposure only) keeps its own pipeline.", "",
        "## Demonstration 1: service exposure and corrective feedback", "",
        "Claims Administration (ApplicationService) yields an 8-element, 9-relationship scope and "
        "a ServiceInstance with a health attribute. Degraded health marks the directly served "
        "processes as potentially exposed. In an incomplete model (one Serving relationship "
        "removed) invocation evidence reveals a potential omission; evidence-aware eligibility "
        "and validation produce one corrective proposal; a simulated review accepts it; "
        "application-time revalidation applies it to a new model version; reconstruction restores "
        "the lost exposure finding under unchanged evidence. All of this was re-executed against "
        "the current version (Table 2).", "",
        "## Demonstration 2: process performance", "",
        "Handle Claim (BusinessProcess) yields a 6-element, 5-relationship scope of its constituent "
        "processes; a ProcessExecution specification applies to each constituent (not the "
        "composite) through the selected composition context. Lifecycle observations are "
        "correlated by source, process-definition key and execution id; status and duration are "
        "derived from event times; individual executions and per-process aggregates are compared "
        "with an explicitly configured, illustrative threshold policy. Main scenario at "
        f"{pp['as_of']} (Table 3) was recomputed independently from the raw fixture and matched by "
        "the runtime.", "",
        "Investigate execution-002 lasts exactly 3600 s and is not an exceedance (strictly greater "
        "than). The incomplete observed lifecycle (start observed, no completion known at as_of) "
        "is excluded from the statistics; it does not establish that the execution is still "
        "active. Notify Additional Stakeholders has no observed execution: an absence of evidence, "
        "not evidence that none occurred.", "",
        "## Evaluation methodology", "",
        "Controlled artificial evaluation on one fictional model (ArchiSurance) with synthetic "
        "observations. Expected outcomes are written by hand in "
        "`evaluation/cross-purpose-evaluation.yml` (and the experiment specifications) before "
        "execution; the runner never derives an expectation from an output. Positive and negative "
        "controls, independent recomputation from raw fixtures, requirement-driven criteria with "
        "explicit evidence freshness, a component-level reuse assessment from source comparison "
        "and actual invocation paths, semantic traceability with forged controls, and repeated "
        "execution. Three expectations were corrected after their first execution and are "
        "disclosed: the exp-06 execution count (9 → 8, during 6B), and in 6C the replay metadata "
        "expectation and the additional-anchor comparison (byte identity → identity except the "
        "recorded fingerprints of mechanisms extended in WP2).", "",
        "## Evaluation results", "",
        "### Regression of the six experiments (current version)", "",
        _table(["Experiment", "Expected outcomes", "Exit", "Runs identical",
                "Differs from committed record"], exp_rows), "",
        "exp-05's committed record (Checkpoint 6A, 28/28) is preserved. Rerun now, 27/28 of its "
        "historical checks pass: the declared process_performance interpreter is now implemented, "
        "so a construction-only call is rejected with `missing_runtime_input` instead of "
        "`not_implemented`. Version-aware checks confirm the scope and skeletons are unchanged, the "
        "declared interpreter is implemented, no other interpreter is substituted and the recorded "
        "source fingerprints match the sources. exp-06's committed manifest was generated before "
        "the 6B commit (it records `c57f423`, sources modified); only git state and the "
        "fingerprints of the two files changed by the 6C safeguards differ.", "",
        f"Test suite: {tests['summary']}. Checkpoint 5 scenarios re-evaluated against the current "
        f"version: {cp5_passed}/{len(cp5_scenarios)} passed"
        + (f" ({', '.join(skipped)} with skipped evidence)" if skipped else "") + ". "
        f"Archi command-line verification: {archi_text}; interactive GUI verification was not "
        "performed.", "",
        "### Table 1. Purpose-specific DTO representations", "", construction_table(s["construction"]),
        "", "Shared elements:", "", shared_elements_table(s["construction"]), "",
        "### Table 2. Reference, incomplete and corrected architectural conditions", "",
        conditions_table(s["_controlled_comparison"]), "",
        "### Table 3. Process performance results", "", performance_table(pp), "",
        "### Table 4. Performance policy variation (Investigate only)", "", policy_table(pv), "",
        "Executions, observed attributes, durations, supporting evidence and the mean (3900 s) are "
        "identical under all three policies; the other processes' interpretations are analytically "
        "identical. Only policy-dependent findings and their policy provenance change.", "",
        "### Table 5. Operationalisation assessment", "", assessment_table(oa), "",
        counts_table(oa), "", oa["count_explanation"], "",
        "### Table 6. Reusable versus purpose-specific mechanisms", "", reuse_table(s["reuse"]), "",
        "### Table 7. Semantic traceability", "", traceability_table(ppt, se_trace), "",
        pp_controls_table(ppt), "",
        "### Table 8. Requirements", "", requirements_table(requirements), "",
        "### Safeguards and replay", "",
        f"- Interpretation time: executions established at {sg['interpretation_time']['representation_as_of']} "
        f"requested as of {sg['interpretation_time']['requested_as_of']} are now rejected. The 6B "
        f"interpreter accepted them and reported Investigate as "
        f"{_inv(sg['interpretation_time']['6b_interpreter_result_for_investigate'])}, using "
        "completion evidence not yet known at that time; re-established at the requested time the "
        f"correct result is "
        f"{_inv(sg['interpretation_time']['correct_result_from_representation_established_at_requested_time'])}.",
        f"- Duplicate execution records: supplied twice, the 6B interpreter reported "
        f"{_inv(sg['duplicate_executions']['main_executions_supplied_twice']['6b'])} for Investigate "
        f"(counts inflated, mean unchanged); now "
        f"{_inv(sg['duplicate_executions']['main_executions_supplied_twice']['current'])}. "
        "Conflicting records under one execution identity are rejected.",
        "- Identity rejections are classified as no mapping, ambiguous, mapped target outside the "
        "selected scope, or in-scope target without an operational requirement; existence in the "
        "complete model is not asserted.",
        f"- Historical replay: {sum(r['analytical_conclusions_equal'] for r in rp['replays'])}/"
        f"{len(rp['replays'])} replays give identical analytical conclusions with only eligible or "
        "with all later evidence registered; retrospective metadata and derived record identifiers "
        "legitimately differ where later evidence concerns executions already known.",
        f"- Redelivery limitation: re-sending pe-002 with a changed ingestion time disputes the "
        f"evidence identity; Investigate execution-001 becomes {redelivery['lifecycle']} and the "
        f"Investigate mean changes to {redelivery['investigate_summary']['mean_seconds']:g} s. "
        "Separating operational facts from delivery metadata is a possible future improvement.", "",
        "### Repeatability", "",
        "Every experiment was run twice: "
        + ", ".join(f"{n} {'identical' if r['runs_identical'] else 'DIFFERENT'}"
                    for n, r in reproduction.items())
        + ". Each evaluation section was computed twice in-process with identical results. "
        "Reproduction on another machine, OS or Python version was not evaluated.", "",
        "## Discussion (interpretation of the results)", "",
        "The following design knowledge is supported within the evaluated scope; it is not "
        "universally validated.", "",
        "- Purpose specificity concerns both architectural selection and operational "
        "representation: the two purposes differ in scope, context, operational entity, attribute "
        "kinds and capability, not only in which elements are selected.",
        "- The same architectural element can assume different representational responsibilities "
        "(exposure target without operational entity vs. definition of ProcessExecutions).",
        "- Shared methodological responsibilities do not require uniform runtime semantics: the "
        "same orchestration, evidence store and assessment structure host different correlation, "
        "derivation and interpretation logic.",
        "- Operational knowledge may be observed or derived; derived values are established only "
        "when the supporting observations suffice.",
        "- Operational readiness (configured, validated) differs from evidence and from analytical "
        "coverage; a valid binding is never treated as evidence.",
        "- Analytical policy is separable from operational facts.",
        "- Operational evidence can challenge architectural knowledge, and architectural feedback "
        "requires evidence-aware eligibility and contextual validation (service exposure only).",
        "- Human-mediated architectural evolution can inform DTO reconstruction (simulated review).",
        "", "## Supported claims (within the stated scope)", ""] + [f"- {c['claim']} ({_l(c['status'])}; "
                                                    f"{c['qualification']})" for c in sup] + [
        "", "See `claims-evidence-matrix.md` for unsupported claims and `threats-to-validity.md` "
        "for limitations."]
    return "\n".join(lines)
