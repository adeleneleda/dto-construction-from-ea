# Supervisor Demonstration Guide

A live demonstration of the research contribution in about **20–25 minutes**,
excluding discussion. It shows the method at work, not the code. Each step
names the research question (RQ) or finding (F) it supports; see
[../ARTIFACT.md](../ARTIFACT.md).

The demonstration varies four things, one at a time:

| Variation | Where |
|---|---|
| Operational evidence | Demo 1: no observations → degraded → recovered (→ conflicting) |
| Architectural knowledge | Demo 2: reference → incomplete → corrected EA model |
| DTO purpose | Demo 3 vs Demos 1–2: service exposure vs process performance |
| Analytical policy | Demo 3: Investigate threshold A / B / C |

> **Verification status.** Every command below was executed (Phase C
> rehearsal) from a clean clone of commit `f179e8d`:
> - All commands succeeded, and every expected result in the tables was
>   observed.
> - The fresh outputs matched the committed records: exp-02 identical; exp-04
>   identical except the optional Archi-verification file; exp-06 identical
>   except the provenance in its manifest.
>
> Measured times on a 2020s Apple-silicon Mac:
> - each Demo 1–3 command: about 0.1 s;
> - exp-04 run: 3.2 s;
> - exp-06 run: 0.6 s;
> - exp-02 run: 0.3 s.
>
> **Every step can therefore be run live.** Only the policy variation
> (step 3.7) is a prepared result. Run the preparation checklist before every
> demonstration.

---

## 0. Preparation checklist (before the meeting)

1. **Environment**, from a clone or an extracted source archive (git history
   is optional), at the repository root. Extract an archive **outside any
   other git working tree**; see the README. Commands:
   ```sh
   uv sync --locked
   export S="$(mktemp -d)/demo" && mkdir -p "$S"   # scratch; never write into output/
   py() { uv run --locked python "$@"; }          # works in bash and zsh
   # j FILE EXPR: print a Python expression over the JSON document d
   j() { uv run --locked python -c 'import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps(eval(sys.argv[2], {"d": d}), indent=2, ensure_ascii=False))' "$1" "${2:-d}"; }
   ```
   `j` only uses the Python standard library. `jq` works too, if installed,
   but is optional.
2. **Pre-run the experiments** into scratch. Measured: exp-04 3.2 s,
   exp-02 0.3 s, exp-06 0.6 s. They are fast enough to run live as well;
   pre-running only removes a pause.
   ```sh
   py run_feedback_loop_experiment.py        --output-dir "$S/exp-04"   # expect 46/46
   py run_feedback_experiment.py             --output-dir "$S/exp-02"   # expect 23/23 (optional control)
   py run_process_performance_experiment.py  --output-dir "$S/exp-06"   # expect 58/58
   ```
3. **Archi** (optional, but useful). Open three models side by side:
   - `ArchiSurance.archimate` (reference);
   - `output/experiments/exp-01-removed-serving-relationship/experimental-ea-model.archimate` (incomplete);
   - `output/experiments/exp-04-architectural-feedback-loop/corrected/corrected-ea-model.archimate` (corrected).

   **Do not save** any of them.
4. **Backup.** If anything fails live, every expected output is committed.
   Point `j` at the committed directories instead of `$S`:
   - `output/experiments/exp-01-removed-serving-relationship/`
   - `output/experiments/exp-02-dependency-conformance/`
   - `output/experiments/exp-04-architectural-feedback-loop/`
   - `output/experiments/exp-06-process-performance-operationalisation/`
   - `output/evaluation-cross-purpose/`

   The Demo 1 walkthrough files have no committed equivalent. Use exp-01's
   `reference-*` files, built with the same profile, rules and binding
   (health log: test-01).

**Archi views used.**
- *Application Usage Diagram* (id-37780) shows Claims Administration and
  the Serving relationships to Investigate, Validate and Notify Additional
  Stakeholders.
- *Business Process Diagram (Baseline)* (id-39618) shows Handle Claim and
  its five constituent processes.

---

## Demo 1: Constructing and operationalising a purpose-specific DTO (≈ 9 min)

**Central message:** the constructed digital model specifies *what must be
represented* before any operational evidence establishes *what is happening*.

| # | Step | Command / action | Show | Expected (committed record) | Say | RQ/F | Time |
|---|---|---|---|---|---|---|---|
| 1.1 | Existing EA model and anchor | Archi: *Application Usage Diagram* | Claims Administration (ApplicationService, `id-46909`) | — | "The EA model exists already. The purpose is: which processes are potentially exposed when this service degrades?" | RQ1 | 1 min |
| 1.2 | Purpose profile and traversal rules | `sed -n 1,60p purpose_profiles/service_exposure.yml`; `cat traversal-rules.yml` | `operational_types`, `attribute_schemas`, `binding_requirements`, `behavior`; rules TR1–TR5 | profile `service_exposure` v1.1 | "The purpose is stated declaratively: what to select, what to represent, what is still unknown." | RQ1 | 1 min |
| 1.3 | Activity 1: scoping | `py find_connected_nodes.py ArchiSurance.archimate --traversal-rule --json "$S/scope.json"` then `j "$S/scope.json" '[(e["name"], e["type"]) for e in d["elements"]]'` | the selected subset and the rule that selected each link | 8 elements, 9 relationships (same as exp-01 `reference-selected-scope.json`) | "This is the purpose-specific architectural subset, not the whole model." | RQ1 | 1 min |
| 1.4 | Activity 2: derivation | `py construct_dto.py --scope "$S/scope.json" --output "$S/skeleton.json"` then `j "$S/skeleton.json" '{k: d[k] for k in ("operational_requirements", "attribute_schemas", "architectural_context", "information_gaps")}'` | ServiceInstance specification (`identity_binding: unresolved`), `health_status` (healthy / degraded / unavailable), `directly_served_processes`, gaps | 3 gaps: `GAP01 missing_identity_binding`, `GAP02 missing_observation_source`, `GAP03 unverified_event_semantics` | "The skeleton already knows it needs a runtime identity, a health source and agreed event semantics, before any data exists." | RQ1 | 1.5 min |
| 1.5 | Activity 3: binding validation | `cat bindings/service-monitor.yml`; `py ingest_events.py synthetic-logs/test-03-degradation-recovery.jsonl --scope "$S/scope.json" --skeleton "$S/skeleton.json" --validate-only` | the identity mapping `claims-admin-prod → id-46909`; eligible events | 2 eligible events; "no operational state updated" | "The binding is checked against the skeleton before any observation is accepted." | RQ2 | 0.5 min |
| 1.6 | Integration and identity resolution | `py ingest_events.py synthetic-logs/test-03-degradation-recovery.jsonl --scope "$S/scope.json" --skeleton "$S/skeleton.json" --output "$S/ev-recovery.json"` then `j "$S/ev-recovery.json" '[d["service_instances"][0]["id"], [(a["value"], a["effective_at"], a["known_since"]) for a in d["state_assertions"]]]'` | one ServiceInstance `service-monitor:claims-admin-prod` → `id-46909`; state assertions | degraded (effective 11:00, known 11:01); healthy (effective 11:18, known 11:19) | "This is the operationally connected representation: evidence, instance and time-stamped state." | RQ2 | 1 min |
| 1.7 | Successive conditions: state | `py query_state.py --input "$S/ev-recovery.json" --valid-at 2026-10-30T10:30:00Z`; the same with `--known-at 2026-10-30T11:40:00Z`; then `--valid-at 2026-10-30T11:10:00Z`; then `--valid-at 2026-10-30T11:20:00Z` | `value`, `coverage` | 10:30 → `nothing_known`; 10:30 known at 11:40 → `before_first_observation`; 11:10 → `degraded`; 11:20 → `healthy` | "**Absence of evidence is not a healthy state**: before the first observation the DTO says it doesn't know." | RQ2, F2 | 1 min |
| 1.8 | Activity 4: interpretation | `py interpret.py --input "$S/ev-recovery.json" --scope "$S/scope.json" --skeleton "$S/skeleton.json" --as-of 2026-10-30T11:10:00Z --output "$S/int-1110.json"`; repeat with `--as-of 2026-10-30T11:20:00Z --output "$S/int-1120.json"`; then `j "$S/int-1120.json" '[(i["target_ea_id"], i["status"], i["superseded_by"]) for i in d["interpretations"]]'` | the console summary `Wrote 3 interpretation record(s), N current`; status of each record | 11:10: `3 current`, `potentially_exposed` for Investigate, Validate and Notify Additional Stakeholders. 11:20: `0 current`; the same 3 records are `historical`, `superseded_by` `state:service-monitor:evt-002` (the recovery). | "*Potentially exposed*, not disrupted: `actual_disruption` is always `unknown`. **After recovery nothing is currently exposed.** The three records remain as history of the earlier exposure; they are not current findings. The skeleton and the subset never changed, only the evidence did." | RQ2 | 1 min |
| 1.9 | Trace one finding | `j "$S/int-1110.json" '[{k: i[k] for k in ("target_ea_id", "supporting_relationship_id", "supporting_state_assertion_id", "supporting_evidence_ids", "interpreter", "interpreter_version", "actual_disruption")} for i in d["interpretations"] if i["target_ea_id"] == "id-46627"]'` then `j "$S/scope.json" '[r for r in d["relationships"] if r["id"] == "id-46934"]'` | element → relationship → assertion → evidence → interpreter | `id-46627` (Investigate) via `id-46934` (selected by TR2); `state:service-monitor:evt-001`; `service-monitor:evt-001`; `service_health` 1.0 | "Every finding is traceable to architecture and evidence." | RQ2 | 1 min |
| 1.10 | *Optional:* conflicting observations | `py ingest_events.py synthetic-logs/test-04-conflicting-status.jsonl --scope "$S/scope.json" --skeleton "$S/skeleton.json" --output "$S/ev-conflict.json"`; `py interpret.py --input "$S/ev-conflict.json" --scope "$S/scope.json" --skeleton "$S/skeleton.json" --output "$S/int-conflict.json"` | `state_contradictions`; the `unresolved` record | 1 `current`, `unresolved` record citing both events | "Contradictions are not resolved silently." | RQ2 | (+1 min) |

No fixture holds only "healthy" observations. The *healthy* condition is the
recovered state at 11:20 in `test-03`. *No observations* is shown through
coverage before the first known assertion (step 1.7), not through an empty
log.

---

## Demo 2: Corrective architectural feedback and DTO reconstruction (≈ 8 min)

**Central message:** unchanged operational observations can produce different
analytical coverage when the underlying architectural knowledge changes. The
evidence can in turn motivate a reviewed correction of the EA model.

Use the pre-run `$S/exp-04` (backup: `output/experiments/exp-04-architectural-feedback-loop`).
It contains all three conditions, built with the same purpose profile,
anchor, traversal rules, construction rules and health observations.

| # | Step | Command / action | Show | Expected | Say | RQ/F | Time |
|---|---|---|---|---|---|---|---|
| 2.1 | Reference model and three findings | Archi: reference *Application Usage Diagram*, Serving Claims Administration → Investigate (`id-46934`); `j "$S/exp-04/condition-comparison.json" 'd["table"]'` | the comparison table | reference: 8/9, findings `id-46627`, `id-46643`, `id-46659` | "Baseline: three potentially exposed processes." | F4 | 1 min |
| 2.2 | Incomplete model (prepared) | Archi: the incomplete model, same diagram. The connection is gone; **Investigate is still in the model and in the diagram**. | only `id-46934` was removed (model relationship and its diagram connection) | sha256 `85d6d8e8…` | "We did not delete Investigate, only one relationship. The traversal rules are unchanged." | F4 | 1 min |
| 2.3 | Reconstruction with identical inputs | Unchanged inputs: `for c in reference experimental corrected; do j "$S/exp-04/$c/$c-dto-skeleton.json" '[d["purpose_profile"]["sha256"][:12], d["source"]["traversal_rules_sha256"][:12], d["anchor"]["ea_reference"]["concept_id"], d["source"]["model_sha256"][:12]]'; done` (identical profile `7a58e387c18a`, rules `0d3872d6f952` and anchor `id-46909`; model hash `91b8ee…` / `85d6d8…` / `6f62f8…`). Then `j "$S/exp-04/experimental/experimental-selected-scope.json" 'len(d["elements"]), len(d["relationships"])'`; `j "$S/exp-04/experimental/experimental-interpretations.json" '[i["target_ea_id"] for i in d["interpretations"]]'` | 7 / 7; two findings | `id-46643`, `id-46659` | "Same evidence, same rules, less architectural knowledge: 3 → 2 findings. The DTO cannot notice this from its gaps alone." | F4 | 1 min |
| 2.4 | Independent invocation evidence | `j "$S/exp-04/experimental/experimental-invocation-evidence.json" '[(a["source_event_id"], a["operational_identities"], a["correlation"]) for a in d["accepted"]]'` (raw events: `synthetic-logs/service-invocation.jsonl`) | invocation-001 and -002 (Investigate), invocation-003 (Validate) | 3 accepted | "A second observation type: process tracing shows Investigate actually invokes the service." | RQ3 | 0.5 min |
| 2.5 | Resolution against the full model and classification | `j "$S/exp-04/experimental/experimental-dependency-interpretations.json" '[{k: i[k] for k in ("classification", "identity_resolution", "scope_membership", "relationship_assessment")} for i in d["interpretations"]]'` | `process` resolved in the *originating EA model*, not the subset | Investigate `potential_missing_relationship`; Validate `documented_dependency` | "Investigate exists in the EA but no relationship supports the observed interaction: a *candidate* omission." | RQ3, F5 | 1 min |
| 2.6 | Eligibility and proposal | `j "$S/exp-04/experimental/experimental-proposal-eligibility.json" '[(a["outcome"], [c["criterion"] for c in a["criteria"]]) for a in d["assessments"]]'`; `j "$S/exp-04/feedback/architectural-change-proposals.json" '[(p["proposal_id"], p["relationship"]) for p in d["proposals"]]'` | criteria; the proposed Serving relationship | `eligible`; `proposal:fd3f7288…`, Serving `id-46909 → id-46627` | "The evidence is checked before anything is proposed. The proposal is traceable and content-addressed." | RQ3 | 1 min |
| 2.7 | Simulated approval, revalidation, application | `j "$S/exp-04/feedback/review-decision.json" '{k: d[k] for k in ("reviewer_id", "review_type", "decision", "reviewed_at")}'`; `j "$S/exp-04/feedback/application-result.json" '{k: d[k] for k in ("outcome", "applied", "applied_at")}'` | the review is **simulated**; revalidation runs at application time | `simulated-architecture-reviewer`, `accepted`, 12:00; `applied`, 12:05 | "Nothing changes the EA without an explicit decision, and the proposal is re-checked at application time." | RQ3 | 1 min |
| 2.8 | Corrected model in Archi | Archi: corrected model → *Relations* folder, last child: *Claims Administration – Investigate* (Serving, `id-910d45a6…`), Properties `dto-feedback:*` | **model-level relationship only** | not drawn in *Application Usage Diagram* | "The relationship is in the model, not in any view. View editing is out of scope." | RQ3 | 0.5 min |
| 2.9 | Reconstruction restores coverage | `j "$S/exp-04/corrected/corrected-interpretations.json" '[i["target_ea_id"] for i in d["interpretations"]]'` and the `corrected` column of `condition-comparison.json` | 8/9, three findings | `id-46627`, `id-46643`, `id-46659`; Investigate `documented_dependency`; 0 new proposals | "The restored finding comes from re-running the unchanged method, not from patching the DTO. This restores **analytical coverage**, not organisational performance." | F5 | 1 min |

**Negative control to show if asked: scoping vs modelling omission.** This is
exp-02's `scoping-control` condition, using
[experiments/traversal-rules-scoping-control.yml](../experiments/traversal-rules-scoping-control.yml),
which omits TR2 and TR3.
- The relationship exists in the full model but lies outside the selected
  subset.
- `j "$S/exp-02/scoping-control-dependency-interpretations.json" '[i["classification"] for i in d["interpretations"]]'`
  gives `outside_selected_scope` for both processes.
- The skeleton records `GAP04 missing_ea_context` (`directly_served_processes`).
- In exp-03 (scenario C) eligibility is `not_applicable`.
- Message: the EA is not wrong, the scope is inadequate for the purpose. A
  missing-relationship proposal would be unjustified.

**Optional controls for questions about reliability.** All are committed in
`output/experiments/exp-03-corrective-proposals/` and
`output/experiments/exp-04-architectural-feedback-loop/`.

| Question | Scenario | Result |
|---|---|---|
| Insufficient or disputed evidence? | exp-03 `D-conflict-only`, `E-conflict-and-insufficient` | `insufficient_undisputed_evidence`, no proposal |
| Unresolved or ambiguous identities? | exp-03 `G-negative-controls` | `unresolved_identity` / `ambiguous_identity`, no proposal |
| Alternative architectural explanation? | exp-03 `F1-alternative-realizing-component`, `F2-alternative-composite-parent` | `semantic_investigation_required`, no proposal |
| New conflicting evidence after approval? | exp-04 negative control `late-conflict` (`negative-control-results.json`) | application-time validation `stale`; model not modified; revised proposal needs its own review (`review_mismatch` → `review_required`) |
| Tampering or unsupported changes? | exp-04: 29 controls in `negative-control-results.json` | all refused; originating model unchanged |

---

## Demo 3: Process performance monitoring (≈ 6 min)

**Central message:** the same method yields a different operational
representation for a different purpose. Analytical criteria can be varied
without changing the operational knowledge.

| # | Step | Command / action | Show | Expected | Say | RQ/F | Time |
|---|---|---|---|---|---|---|---|
| 3.1 | Composition-based scoping | Archi: *Business Process Diagram (Baseline)*. `py find_connected_nodes.py ArchiSurance.archimate --traversal-rule traversal-rules-process-performance.yml --name "Handle Claim" --json "$S/pp-scope.json"` | Handle Claim and its 5 constituents via PP1 | 6 elements, 5 Composition relationships | "A different purpose, a different subset, and a BusinessProcess anchor." | RQ1, F1 | 1 min |
| 3.2 | ProcessExecution specification | `py construct_dto.py --profile purpose_profiles/process_performance.yml --scope "$S/pp-scope.json" --output "$S/pp-skeleton.json"` then `j "$S/pp-skeleton.json" '[(r["ea_reference"]["concept_id"], r["applies_via"]) for r in d["operational_requirements"]], [(a["name"], a.get("kind")) for a in d["attribute_schemas"][0]["attributes"]]'` | five ProcessExecution requirements *via the context*; identity / observed / derived attributes | 9 gaps (5 identity mappings, source, two event semantics, correlation) | "Investigate was an exposure target with no operational entity before; here it has executions. Purpose specificity goes beyond scoping." | F1 | 1 min |
| 3.3 | Lifecycle integration and correlation | `j "$S/exp-06/binding-validation.json" '[(m["source_value"], m["target_ea_name"]) for m in d["identity_mappings"]], d["execution_correlation"]'` | definition-key mappings; correlation key (source, definition key, execution id) | 5 mappings resolved; binding `valid` | "Correlation is explicit and source-local; there is no cross-source correlation." | RQ2 | 0.5 min |
| 3.4 | Status and duration established | `j "$S/exp-06/process-executions.json" '[(e["id"].split("/", 2)[2], e["lifecycle_assessment"]["status"], {k: v.get("value") for k, v in e["derived_attributes"].items()}) for e in d["process_executions"]]'` | derived `execution_status` and `duration_seconds` | 8 executions: 7 `complete` with `execution_status: completed` and durations Pay 1200, Investigate 2700 / 3600 / 5400, Capture Information 600, Validate 1200 / 2400 s; 1 `incomplete` (Investigate execution-004: `running`, duration `null`) | "Durations are derived from event times, never supplied by the source. `running` only means no completion is known at `as_of`; it does not establish that the execution is still active, and it is excluded from the statistics." | RQ2 | 1 min |
| 3.5 | Aggregation and threshold interpretation | `cat "$S/exp-06/performance-summary.md"` | the per-process table | Investigate 3 complete, mean 3900 s, 1/3 (5400 s; exactly 3600 s is not an exceedance); Validate 1/2 at 1800 s; Capture Information 0/1; Pay 0/1 | "Interpretation follows an explicit, illustrative policy, not validated SLAs." | RQ2 | 1 min |
| 3.6 | Valid binding, no observations | `j "$S/exp-06/operationalisation-assessment.json" '[(r["requirement"].get("id"), r["assessment"]) for r in d["process-performance-main"]["information_gap_assessments"]]'` | GAP04 (Notify Additional Stakeholders) | `configured_validated_no_evidence_observed`; summary `no_observed_executions`, `insufficient_data` | "Connected does not mean known." | F2 | 0.5 min |
| 3.7 | Policy variation | `j output/evaluation-cross-purpose/policy-variation-results.json '{c: (v["investigate_threshold_seconds"], v["proportion"], v["mean_seconds"], v["investigate_durations"]) for c, v in d["conditions"].items()}'` | A / B / C | 1800 s → 3/3; 3600 s → 1/3; 5400 s → 0/3; durations 2700, 3600, 5400 and mean 3900 s in all three | "Analytical criteria changed; established operational facts did not." | F3 | 1 min |

**Limitation of step 3.7.**
- No standalone command runs the policy variation. It is part of
  `run_cross_purpose_evaluation.py`, which also reruns every experiment and
  the test suite.
- The step therefore shows the committed record. To show a fresh result,
  run `py run_cross_purpose_evaluation.py --output-dir "$S/eval"` before the
  meeting (allow for a long run) and point `j` at
  `"$S/eval/policy-variation-results.json"`.

**Reuse (one sentence, Table 6 of the 6C summary).**
- The EA loader, traversal, scope builder, evidence store, conflict
  assessment and identity resolution are reused unchanged.
- The constructor and profile schema were extended compatibly.
- The lifecycle binding, process-execution runtime, performance interpreter
  and policy are new, purpose-specific code.
- See [reuse-assessment.md](../output/evaluation-cross-purpose/reuse-assessment.md).

**Do not claim** that purpose and anchor were varied independently. Both
change between Demo 1 and Demo 3.

---

## Suggested timing

| Part | Minutes |
|---|---|
| Framing: method, four activities, four representations | 2 |
| Demo 1 | 9 |
| Demo 2 | 8 |
| Demo 3 | 6 |
| **Total** | **≈ 25** |

To shorten to about 20 minutes, skip 1.5, 1.10, 2.4 and 3.3. Each of these
removes a supporting step, not a central one.

The minutes above are speaking time. The commands themselves were measured at
about 0.1 s each (rehearsal from a clean clone at `f179e8d`), so terminal
time is negligible.

### Live or prepared

| Item | How | Why |
|---|---|---|
| Demo 1 (1.3–1.10) | **live** | builds the DTO step by step in scratch |
| exp-04, exp-02, exp-06 runs | prepared (checklist step 2), or live | 3.2 s / 0.3 s / 0.6 s |
| Demo 2 and Demo 3 displays (`j …`) | live, on the prepared outputs | |
| Policy variation (3.7) | **prepared result**: the committed 6C record, or a consolidated evaluation run beforehand (about 50 s, includes the test suite) | no standalone command exists |
| Archi views | prepared: models opened before the meeting | GUI |

### Fallback (verified)

If a live command fails, point `j` at the committed records listed in
checklist step 4.
- The rehearsal confirmed that these committed records hold the same
  results as fresh runs.
- Demo 1 has no committed walkthrough files. Use exp-01's `reference-*`
  files (health log test-01, a single degradation). They show 3 `current`
  findings at 11:01. They cannot show the recovery.

### Archi: inspecting the corrected relationship (manual)

GUI verification has **not** been performed; this needs you at the screen.
The command-line check (Archi 5.9.0) confirmed that the relationship exists
in the model.

1. **File → Open…** and choose
   `output/experiments/exp-04-architectural-feedback-loop/corrected/corrected-ea-model.archimate`.
2. **Model level.**
   - In the Models tree, expand **Relations**. The last direct child is the
     Serving relationship *Claims Administration – Investigate*
     (`id-910d45a6d2c54333311ee0af24798742`).
   - Select it. In **Properties** you should see its documentation and the
     `dto-feedback:proposal_id`, `dto-feedback:review_decision_id`,
     `dto-feedback:review_type` (= `simulated`) and
     `dto-feedback:applied_at` properties.
3. **View level.**
   - Open *Application Usage Diagram*: the connection is **not** drawn.
     Feedback changes the model, not the views.
   - In the incomplete model the original connection was also removed from
     this diagram. In the reference model `ArchiSurance.archimate` it is
     drawn (`id-46934`).
4. **Optional:** to draw the relationship, drag it from the Models tree onto
   the diagram, which already contains both elements. This modifies the
   view. **Close without saving**, or use *Save As* to a scratch location.
5. In the incomplete model, check that **Investigate is still present** in
   the Models tree and in the diagram. Only the relationship is missing.

## Closing message (scope)

- One fictional organisation (ArchiSurance), synthetic observations, two
  predefined purposes.
- Feedback for service exposure only, with simulated approval.
- No live synchronisation, forecasting, simulation or prescriptive
  feedback.
- The results show feasibility within the evaluated scope. They do not
  show organisational effectiveness or practitioner acceptance.
