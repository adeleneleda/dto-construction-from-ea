# Cross-purpose research evaluation summary (Checkpoint 6C)

Evaluated implementation: `d87023353c919677637986c6d0e3b8c1be4a96f3` plus 13 working-tree change(s) listed in `evaluation-environment.json` (the 6C safeguards, evaluation code and fixture before they were committed). The commit containing this evaluation is reported separately. Python 3.14.6 on Darwin 25.5.0 (arm64).

Reproduce: `uv run python run_cross_purpose_evaluation.py`.

## Prototype implementation

Construction (Activities 1–2) is one purpose-independent step: a purpose profile, an anchor and traversal rules select an architectural scope from the native ArchiMate model and derive a DTO skeleton (operational requirements, attribute schemas, information gaps, declared interpreter). Operationalisation (Activities 3–4) runs through one orchestration: the skeleton's operational entity type selects a runtime, which validates its binding, registers observations in the shared evidence store, resolves identities and establishes the representation at an explicit assessment time; the declared interpreter is then dispatched through an explicit registry, and a separate assessment records what supports each construction requirement. Evidence management, temporal availability, conflict assessment, identity resolution, dispatch and the assessment structure are shared; bindings, runtime semantics and interpreters are purpose-specific. Corrective architectural feedback (service exposure only) keeps its own pipeline.

## Demonstration 1: service exposure and corrective feedback

Claims Administration (ApplicationService) yields an 8-element, 9-relationship scope and a ServiceInstance with a health attribute. Degraded health marks the directly served processes as potentially exposed. In an incomplete model (one Serving relationship removed) invocation evidence reveals a potential omission; evidence-aware eligibility and validation produce one corrective proposal; a simulated review accepts it; application-time revalidation applies it to a new model version; reconstruction restores the lost exposure finding under unchanged evidence. All of this was re-executed against the current version (Table 2).

## Demonstration 2: process performance

Handle Claim (BusinessProcess) yields a 6-element, 5-relationship scope of its constituent processes; a ProcessExecution specification applies to each constituent (not the composite) through the selected composition context. Lifecycle observations are correlated by source, process-definition key and execution id; status and duration are derived from event times; individual executions and per-process aggregates are compared with an explicitly configured, illustrative threshold policy. Main scenario at 2026-10-30T18:00:00Z (Table 3) was recomputed independently from the raw fixture and matched by the runtime.

Investigate execution-002 lasts exactly 3600 s and is not an exceedance (strictly greater than). The incomplete observed lifecycle (start observed, no completion known at as_of) is excluded from the statistics; it does not establish that the execution is still active. Notify Additional Stakeholders has no observed execution: an absence of evidence, not evidence that none occurred.

## Evaluation methodology

Controlled artificial evaluation on one fictional model (ArchiSurance) with synthetic observations. Expected outcomes are written by hand in `evaluation/cross-purpose-evaluation.yml` (and the experiment specifications) before execution; the runner never derives an expectation from an output. Positive and negative controls, independent recomputation from raw fixtures, requirement-driven criteria with explicit evidence freshness, a component-level reuse assessment from source comparison and actual invocation paths, semantic traceability with forged controls, and repeated execution. Three expectations were corrected after their first execution and are disclosed: the exp-06 execution count (9 → 8, during 6B), and in 6C the replay metadata expectation and the additional-anchor comparison (byte identity → identity except the recorded fingerprints of mechanisms extended in WP2).

## Evaluation results

### Regression of the six experiments (current version)

| Experiment | Expected outcomes | Exit | Runs identical | Differs from committed record |
|---|---|---|---|---|
| exp-01 | 17/17 | 0 | True | none |
| exp-02 | 23/23 | 0 | True | none |
| exp-03 | 121/121 | 0 | True | none |
| exp-04 | 46/46 | 0 | True | none |
| exp-05 | 27/28 | 1 | True | construction-evaluation.json, cross-purpose-construction-comparison.json, cross-purpose-construction-comparison.md |
| exp-06 | 58/58 | 0 | True | experiment-manifest.json |

exp-05's committed record (Checkpoint 6A, 28/28) is preserved. Rerun now, 27/28 of its historical checks pass: the declared process_performance interpreter is now implemented, so a construction-only call is rejected with `missing_runtime_input` instead of `not_implemented`. Version-aware checks confirm the scope and skeletons are unchanged, the declared interpreter is implemented, no other interpreter is substituted and the recorded source fingerprints match the sources. exp-06's committed manifest was generated before the 6B commit (it records `c57f423`, sources modified); only git state and the fingerprints of the two files changed by the 6C safeguards differ.

Test suite: 591 passed. Checkpoint 5 scenarios re-evaluated against the current version: 59/59 passed. Archi command-line verification: performed with Archi 5.9.0: model loaded True, applied relationship present True; interactive GUI verification was not performed.

### Table 1. Purpose-specific DTO representations

| Dimension | Service exposure | Process performance |
|---|---|---|
| Organisational concern | Business processes potentially exposed to degraded application services | Execution durations of the constituent processes of claims handling |
| Purpose profile | service_exposure 1.1 | process_performance 1.0 |
| Anchor | Claims Administration (ApplicationService) | Handle Claim (BusinessProcess) |
| Traversal rules | TR1, TR2, TR3, TR4, TR5 | PP1 |
| Architectural scope | 8 elements, 9 relationships | 6 elements, 5 relationships |
| Relationship types | CompositionRelationship, RealizationRelationship, ServingRelationship | CompositionRelationship |
| Architectural contexts | directly_served_processes, realizing_components | constituent_processes |
| Operational entity type | ServiceInstance | ProcessExecution |
| Operational applicability | anchor (1 element) | context:constituent_processes (5 elements) |
| Operational attributes | health_status | process_execution_id (identity), started_at (observed), completed_at (observed), execution_status (derived), duration_seconds (derived) |
| Construction information gaps | 3 | 9 |
| Declared analytical capability | service_health → potentially_exposed | process_performance → prolonged_execution |

Shared elements:

| Element | Service exposure | Process performance |
|---|---|---|
| Investigate | directly_served_processes via id-46934; no operational entity; potential exposure target: True | constituent_processes via id-46626; ProcessExecution specification |
| Notify Additional Stakeholders | directly_served_processes via id-46986; no operational entity; potential exposure target: True | constituent_processes via id-46642; ProcessExecution specification |
| Validate | directly_served_processes via id-46975; no operational entity; potential exposure target: True | constituent_processes via id-46658; ProcessExecution specification |

### Table 2. Reference, incomplete and corrected architectural conditions

| Condition | Elements / relationships | Potential exposure findings | Investigate dependency classification | Corrective proposals |
|---|---|---|---|---|
| reference | 8 / 9 | Investigate, Notify Additional Stakeholders, Validate | documented_dependency | 0 |
| experimental | 7 / 7 | Notify Additional Stakeholders, Validate | potential_missing_relationship | 1 |
| corrected | 8 / 9 | Investigate, Notify Additional Stakeholders, Validate | documented_dependency | 0 |

### Table 3. Process performance results

| Process | Completed | Incomplete observed lifecycle | Mean completed duration | Threshold | Exceeding |
|---|---|---|---|---|---|
| Investigate | 3 | 1 | 3900 s | 3600 s (default) | 1/3 |
| Validate | 2 | 0 | 1800 s | 1800 s (process-specific) | 1/2 |
| Capture Information | 1 | 0 | 600 s | 3600 s (default) | 0/1 |
| Pay | 1 | 0 | 1200 s | 3600 s (default) | 0/1 |
| Notify Additional Stakeholders | 0 | 0 | unavailable | 3600 s (default) | unavailable (no eligible execution) |

### Table 4. Performance policy variation (Investigate only)

| Policy | Investigate threshold | Durations (s) | Exceeding | Mean | Policy fingerprint |
|---|---|---|---|---|---|
| A | 1800 s | 2700, 3600, 5400 | 3/3 | 3900 s | 9c20fcc94c21 |
| B | 3600 s | 2700, 3600, 5400 | 1/3 | 3900 s | 5b37484942f3 |
| C | 5400 s | 2700, 3600, 5400 | 0/3 | 3900 s | 2befa7b118cd |

Executions, observed attributes, durations, supporting evidence and the mean (3900 s) are identical under all three policies; the other processes' interpretations are analytically identical. Only policy-dependent findings and their policy provenance change.

### Table 5. Operationalisation assessment

| Scenario | Entity type | Binding | Gap records | Coverage records | Assessments |
|---|---|---|---|---|---|
| no-binding | ProcessExecution | none configured | 9 | 5 | unresolved not configured: 14 |
| invalid-binding | ProcessExecution | invalid | 9 | 5 | unresolved binding not validated: 14 |
| valid-binding-no-observations | ProcessExecution | valid | 9 | 5 | configured validated no evidence observed: 14 |
| start-only | ProcessExecution | valid | 9 | 5 | configured validated no evidence observed: 9; evidence insufficient: 1; supported by observed evidence: 4 |
| correlated-lifecycle | ProcessExecution | valid | 9 | 5 | configured validated no evidence observed: 2; supported by observed evidence: 12 |
| completion-without-start | ProcessExecution | valid | 9 | 5 | configured validated no evidence observed: 9; evidence insufficient: 1; supported by observed evidence: 4 |
| conflicting-lifecycle | ProcessExecution | valid | 9 | 5 | configured validated no evidence observed: 8; evidence conflicting: 1; supported by observed evidence: 5 |
| mapped-process-without-observations | ProcessExecution | valid | 9 | 5 | configured validated no evidence observed: 2; supported by observed evidence: 12 |
| service-health-monitoring | ServiceInstance | valid | 3 | 1 | supported by observed evidence: 4 |

| Main scenario (correlated lifecycle) | Records |
|---|---|
| original construction gaps | 9 |
| additional operational coverage criteria | 5 |
| total assessed records | 14 |
| records with validated binding | 14 |
| records with relevant observed evidence | 12 |
| records with insufficient evidence | 0 |
| records configured without evidence | 2 |
| records unresolved | 0 |

The skeleton records 9 construction information gaps. The assessment adds one coverage record per ProcessExecution requirement (5), so 14 records are assessed. Checkpoint 6B's '12 backed by evidence' are 8 gaps plus 4 coverage records; the coverage records are additional assessment criteria, not resolved construction gaps, and no gap is closed in the skeleton.

### Table 6. Reusable versus purpose-specific mechanisms

| Component | Classification | Source vs Checkpoint 5 | Executed on path of |
|---|---|---|---|
| EA loader | reused unchanged | unchanged | service-exposure, process-performance |
| Traversal engine | reused unchanged | unchanged | service-exposure, process-performance |
| Scope builder | reused unchanged | unchanged | service-exposure, process-performance |
| Purpose profile schema | extended reusable implementation | modified | service-exposure, process-performance |
| DTO constructor | extended reusable implementation | modified | service-exposure, process-performance |
| Operational entity applicability | extended reusable implementation | modified | service-exposure, process-performance |
| Attribute specifications | extended reusable implementation | modified | service-exposure, process-performance |
| Shared construction entry point | extended reusable implementation | modified | service-exposure, process-performance |
| Binding validation helpers | reused unchanged | unchanged | service-exposure, process-performance |
| Evidence store | extended reusable implementation | modified | service-exposure, process-performance |
| Evidence conflict assessment and temporal filtering | reused unchanged | unchanged | service-exposure, process-performance |
| Identity resolution | reused unchanged | unchanged | process-performance |
| Runtime orchestration | newly implemented shared | added | service-exposure, process-performance |
| Interpreter registry | newly implemented shared | added | service-exposure, process-performance |
| Operationalisation assessment | newly implemented shared | added | service-exposure, process-performance |
| Service health runtime | reused unchanged | unchanged | service-exposure |
| Lifecycle contract and binding | newly implemented purpose specific | added | process-performance |
| Process execution runtime | newly implemented purpose specific | added | process-performance |
| Service health interpreter | reused unchanged | unchanged | service-exposure |
| Process performance interpreter | newly implemented purpose specific | added | process-performance |
| Performance policy | newly implemented purpose specific | added | process-performance |
| Corrective architectural feedback | not applicable | unchanged | exp-02 to exp-04 feedback pipeline only |

### Table 7. Semantic traceability

| Chain | Checks passed | Checks | Negative controls detected |
|---|---|---|---|
| Service exposure feedback chain | 68 | 68 | 6/6 |
| Process performance interpretation chain | 104 | 104 | 7/7 |

| Control | Forged change (ids recomputed) | Detected by evaluation | First failing checks | Rejected by interpreter |
|---|---|---|---|---|
| start-evidence-of-another-execution | Investigate execution-003 finding cites ['synthetic-process-monitor:pe-001'] (start of execution-001) | True | finding:1d7b56bf82286f60: synthetic-process-monitor:pe-001 supports started_at of this execution; finding:1d7b56bf82286f60: duration from event times | not_an_interpreter_input |
| completion-evidence-of-another-process | Investigate execution-001 finding cites ['synthetic-process-monitor:pe-009'] (completion of Validate) | True | finding:037452495b00b410: synthetic-process-monitor:pe-009 supports completed_at of this execution; finding:037452495b00b410: duration from event times | not_an_interpreter_input |
| duration-inconsistent-with-timestamps | Investigate execution-002 duration 3600 -> 3000 in execution, finding and mean | True | finding:ca30ba1ab9927e3a: duration from event times | False |
| threshold-inconsistent-with-policy | finding threshold 3600 -> 7200 with the same policy fingerprint | True | finding:1765cffc9ddda655: performance policy | not_an_interpreter_input |
| aggregate-includes-incomplete-execution | Investigate summary lists execution-004 (incomplete) as contributing | True | summary:8b071a9907d60dfc: contributions are exactly the complete executions | not_an_interpreter_input |
| interpretation-at-wrong-assessment-time | finding as_of 2026-10-30T18:00:00Z -> 2026-10-30T12:00:00Z | True | finding:4df0619dd63c9ae9: construction or assessment time; finding:4df0619dd63c9ae9: execution established at another time | True |
| interpretation-of-wrong-construction | finding cites the service exposure skeleton fingerprint | True | finding:4c876755f06cd3ed: construction or assessment time | True |

### Table 8. Requirements

| Requirement | Checkpoint 5 | Checkpoint 6C |
|---|---|---|
| REQ1 Systematic and repeatable construction | demonstrated within evaluated scope | demonstrated within evaluated scope |
| REQ2 Operational integration and interpretation | demonstrated within evaluated scope | demonstrated within evaluated scope |
| REQ3 Architectural feedback | demonstrated within evaluated scope | demonstrated within evaluated scope |
| REQ4 Traceability | demonstrated within evaluated scope | demonstrated within evaluated scope |
| REQ5 Configurability, reuse and extensibility | partially demonstrated | partially demonstrated |

### Safeguards and replay

- Interpretation time: executions established at 2026-10-30T18:00:00Z requested as of 2026-10-30T12:00:00Z are now rejected. The 6B interpreter accepted them and reported Investigate as 4 known, 3 complete, denominator 3, mean 3900 s, using completion evidence not yet known at that time; re-established at the requested time the correct result is 3 known, 2 complete, denominator 2, mean 3150 s.
- Duplicate execution records: supplied twice, the 6B interpreter reported 8 known, 6 complete, denominator 6, mean 3900 s for Investigate (counts inflated, mean unchanged); now 4 known, 3 complete, denominator 3, mean 3900 s. Conflicting records under one execution identity are rejected.
- Identity rejections are classified as no mapping, ambiguous, mapped target outside the selected scope, or in-scope target without an operational requirement; existence in the complete model is not asserted.
- Historical replay: 9/9 replays give identical analytical conclusions with only eligible or with all later evidence registered; retrospective metadata and derived record identifiers legitimately differ where later evidence concerns executions already known.
- Redelivery limitation: re-sending pe-002 with a changed ingestion time disputes the evidence identity; Investigate execution-001 becomes disputed and the Investigate mean changes to 4500 s. Separating operational facts from delivery metadata is a possible future improvement.

### Repeatability

Every experiment was run twice: exp-01 identical, exp-02 identical, exp-03 identical, exp-04 identical, exp-05 identical, exp-06 identical. Each evaluation section was computed twice in-process with identical results. Reproduction on another machine, OS or Python version was not evaluated.

## Discussion (interpretation of the results)

The following design knowledge is supported within the evaluated scope; it is not universally validated.

- Purpose specificity concerns both architectural selection and operational representation: the two purposes differ in scope, context, operational entity, attribute kinds and capability, not only in which elements are selected.
- The same architectural element can assume different representational responsibilities (exposure target without operational entity vs. definition of ProcessExecutions).
- Shared methodological responsibilities do not require uniform runtime semantics: the same orchestration, evidence store and assessment structure host different correlation, derivation and interpretation logic.
- Operational knowledge may be observed or derived; derived values are established only when the supporting observations suffice.
- Operational readiness (configured, validated) differs from evidence and from analytical coverage; a valid binding is never treated as evidence.
- Analytical policy is separable from operational facts.
- Operational evidence can challenge architectural knowledge, and architectural feedback requires evidence-aware eligibility and contextual validation (service exposure only).
- Human-mediated architectural evolution can inform DTO reconstruction (simulated review).

## Supported claims (within the stated scope)

- Purpose-specific DTO representations are constructed systematically from EA models through explicit construction specifications. (demonstrated within evaluated scope; Two purpose configurations on ArchiSurance; one environment.)
- Different operational representations (ServiceInstance, ProcessExecution) are derived from the same EA model. (demonstrated within evaluated scope; Purpose and anchor change together.)
- The same purpose is reused for a different anchor without changing mechanisms. (demonstrated within evaluated scope; One additional anchor in the same model.)
- Construction mechanisms are reused across purposes. (demonstrated within evaluated scope; Profile schema and constructor were extended compatibly.)
- Operationalisation mechanisms are reused across purposes. (partially demonstrated; Evidence management, orchestration and dispatch are shared; runtime semantics are purpose-specific.)
- Operational and analytical semantics remain purpose-specific under shared methodological responsibilities. (partially demonstrated; Shown for two purposes.)
- Operational attributes are observed or derived, and derived values are established only from sufficient evidence. (demonstrated within evaluated scope; Lifecycle durations from event times; source-local identity.)
- Analytical policy is separable from operational facts. (demonstrated within evaluated scope; Threshold variation for one process.)
- Operationalisation is assessed per construction requirement, separately from the skeleton. (demonstrated within evaluated scope; Rules per gap kind; synthetic scenarios.)
- Construction, interpretation and feedback are semantically traceable. (demonstrated within evaluated scope; Main scenarios; withheld, refused and disputed cases not traced end to end.)
- Corrective architectural feedback is evidence-aware. (demonstrated within evaluated scope; Service exposure, one semantic rule.)
- Accepted changes are revalidated at application time. (demonstrated within evaluated scope; One supported operation.)
- Human-mediated architectural evolution informs DTO reconstruction. (partially demonstrated; Simulated review; controlled counterfactual replay.)

See `claims-evidence-matrix.md` for unsupported claims and `threats-to-validity.md` for limitations.
