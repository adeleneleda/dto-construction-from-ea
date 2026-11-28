# Threats to validity and limitations

Hand-written assessment of the Checkpoint 5 evaluation. "Method" refers to the
four-activity construction method, "prototype" to this implementation, and
"evaluation" to the evaluation design.

## Construct validity

- **Operationalisation of REQ1–REQ5.** Each requirement is split into criteria
  with observable outcomes (`requirements-assessment.md`). Some criteria
  (scope adequacy, practitioner usefulness, organisational effect) cannot be
  observed in this setting and are marked *not evaluated* rather than inferred.
  The criteria were defined by the developers of the artefact. *(evaluation)*
- **Restored exposure coverage as the indicator of benefit.** Restoring a
  removed potential exposure finding shows that corrected architectural
  knowledge changes what the DTO can conclude. It does not show the finding is
  useful, that exposure equals disruption, or that more findings are better.
  The removed relationship was chosen so that exactly one finding depends on
  it, which makes the indicator clean but narrow. *(evaluation)*
- **Traceability.** Checks go beyond identifier presence: records are located,
  their content fingerprints recomputed, their subjects, evidence, model
  versions and configurations compared, and their decisions reproduced. Forged
  controls with recomputed identifiers are detected by semantic checks. The
  controls were designed by the developers and are not exhaustive. Only the
  main successful scenario is traced end to end. *(evaluation)*
- **Same-purpose anchor demonstration.** It addresses anchor-level reuse
  only, not REQ5's cross-purpose or cross-organisation aspects. *(evaluation)*
- **Information gaps.** Binding requirements stay *unresolved* in the
  skeleton even after bindings are validated, because the skeleton is never
  updated. Gaps therefore describe the skeleton at construction time, not the
  operational DTO. This weakens REQ1.5 (partially demonstrated). *(prototype)*

## Internal validity

- **Controlled intervention.** The incomplete model differs from the reference
  by exactly one relationship and its view connection (verified structurally in
  exp-01). The corrected model differs from the incomplete one by exactly one
  added relationship (exp-04). Other inputs are shown to be identical across
  conditions (`controlled-comparison.md`, isolation). *(evaluation)*
- **Independent expected outcomes.** Expected outcomes were written in the
  experiment specifications before results were generated and are not modified
  to pass. Ground truth is read only by evaluation functions, and tests verify
  that the mechanisms contain no scenario identifiers. *(evaluation)*
- **Scenario-specific assumptions.** The mechanisms were developed alongside
  these scenarios, so they may embody assumptions that suit ArchiSurance and
  the service exposure purpose (e.g. direct Serving semantics, the four
  loadable element types, a single bound service instance). *(prototype)*
- **Synthetic observations.** All observations were written for the
  experiments, so their outcomes are known by design. They test that the
  mechanisms behave as specified, not that real data would produce these
  outcomes. *(evaluation)*
- **Anchor selection.** The tie-break computed both candidates' scopes, so the
  additional anchor's scope was seen before its expected outcomes were written
  down. Criterion C5 had to be relaxed because no candidate met all five
  criteria. *(evaluation)*
- **Simulated review.** Acceptance is declared by the experiment. It shows
  that application requires an explicit decision, not that a practitioner
  would accept the proposal. *(evaluation)*

## External validity

- **Organisation.** ArchiSurance is a fictional reference model. Two
  hand-written fixtures reuse its identifiers. *(evaluation)*
- **Purpose.** One DTO purpose (service exposure), one additional anchor.
  *(evaluation)*
- **Operations and semantics.** One corrective operation (adding a Serving
  relationship ApplicationService → BusinessProcess), two observation types,
  one semantic rule and two alternative patterns. *(method scope as
  prototyped)*
- **Identity mappings** are configured by hand and marked reviewed only for
  synthetic tests. *(prototype)*
- **No deployment.** No real organisation, practitioners, operational sources
  or longitudinal use. *(evaluation)*

## Reliability and reproducibility

- **Determinism.** Every experiment was run twice and compared byte-level and
  semantically with the other run and with the committed outputs; no
  nondeterminism was found (`reproducibility-evaluation.json`). No wall-clock
  time enters experimental outputs. *(evaluation)*
- **Single environment.** Reproduction was performed on one machine (macOS,
  Python 3.14.6, locked dependencies). Other platforms were not tested.
  *(evaluation)*
- **Native format.** Model modification relies on the layout Archi writes
  (one element per line, a top-level Relations folder). The edit is verified
  structurally, so a different layout is refused rather than corrupted.
  Compatibility was checked with Archi 5.9.0's command line only, not
  interactively. *(prototype)*
- **Temporal metadata.** Times are source-reported; there is no independently
  recorded reception time. During this checkpoint, `known_since` and
  `disputed_since` were aligned with the counting rule (the later of ingestion
  and event time). No fixture has ingestion before event time, so no
  experimental output changed. *(prototype)*

## Acknowledged limitations

| Limitation | Concerns |
|---|---|
| No guarantee of complete architectural knowledge; discrepancies only for the semantic rule's candidate relationship | method |
| No guarantee of an adequate or optimal purpose-specific scope | method |
| No general semantic equivalence reasoning; two predefined alternative patterns | prototype |
| Evidence thresholds are design choices, not empirically validated | method / prototype |
| No continuous runtime operation, live synchronisation or DTO state migration; controlled replay only | prototype |
| No automatic organisational intervention; feedback changes the model only | method (by design) |
| No demonstrated improvement of real organisational performance | evaluation |
| No comparison with other DTO construction methods | evaluation |
| No reviewer authentication; content identity does not establish who reviewed | prototype |
| No concurrency control for model application | prototype |
