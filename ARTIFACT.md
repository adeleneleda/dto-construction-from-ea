# Paper-to-Artefact Traceability

This document links the manuscript *"Towards Purpose-Specific Digital Twins of
Organisations: A Systematic Construction Method Using Enterprise
Architecture"* to the evidence in this repository. It lets a reviewer locate
the support for each research question (RQ) and principal finding (F) without
reconstructing the development history.

All paths are relative to the repository root. Commands assume:
- `uv sync --locked` has been run;
- `SCRATCH` points to an empty scratch directory
  (`export SCRATCH="$(mktemp -d)"`).

Git history is optional; see
[README §4](README.md#4-installation-and-requirements). Never write into
`output/`: it holds the committed research records.

**Status of the evidence cited here.**
- Every result quoted below comes from the committed Checkpoint 6C record
  (`cc740d2`) or from the committed experiment records it references.
- The consolidated evaluation was re-executed in Phase B2 in three isolated
  modes on the same machine: git baselines, snapshot baselines, and no
  `.git`. Every scientific output was byte-identical to the committed record
  (§5.6).
- The individual experiment and demonstration commands are verified by
  source inspection. The experiments ran inside the consolidated evaluation.

---

## 1. Terminology: manuscript ↔ repository

The repository was developed in checkpoints. Its records use development
identifiers, which this table maps to the manuscript's terms.

| Manuscript | Repository identifiers |
|---|---|
| Activity 1: Purpose-driven architectural scoping | traversal rules (`traversal-rules*.yml`), `selection/`, `find_connected_nodes.py`; "Activity 1" in records |
| Activity 2: Digital model derivation | purpose profiles (`purpose_profiles/`), `construction/`, `construct_dto.py`; "Activity 2" |
| Activity 3: Operationalisation | `bindings/`, `runtime/`, `ingest_events.py`; "Activity 3" |
| Activity 4: Operational interpretation | `interpreters/service_health.py`, `interpreters/process_performance.py`, `interpret.py`; "Activity 4" |
| Activity 4: Architectural feedback | `interpreters/dependency_conformance.py`, `feedback/`, `archimate/model_update.py`; "Activity 4b" in the development history |
| Existing EA model | `ArchiSurance.archimate` (and controlled variants, §8) |
| Purpose-specific architectural subset | `*-selected-scope.json` (`artifact_type: selected_ea_subgraph`) |
| DTO skeleton | `*-dto-skeleton.json` |
| Operationally connected digital representation | ServiceInstance + evidence + state assertions (`*-evidence.json`); ProcessExecution records (`process-executions.json`) with evidence and the operationalisation assessment |
| Service exposure monitoring purpose | `service_exposure` profile v1.1 (v1.0 in early walkthrough outputs) |
| Process performance monitoring purpose | `process_performance` profile v1.0 |
| Controlled experiments | exp-01 … exp-06 (`experiments/*.yml`) |
| Evaluation stages | Checkpoint 5 (`output/evaluation/`), Checkpoint 6C (`output/evaluation-cross-purpose/`, final) |
| — | REQ1–REQ5: the evaluation's requirement framework, which predates the manuscript's RQ1–RQ3 and F1–F5 (reconciled in §6) |

Commit identifiers: `d191105` = Checkpoint 5, `c57f423` = Checkpoint 6A,
`d870233` = Checkpoint 6B, `cc740d2` = Checkpoint 6C (final research
baseline).

---

## 2. Research questions and findings: evidence map

### RQ1. What constitutes the underlying digital model of a purpose-specific DTO, and how can it be derived from an existing EA model?

| Aspect | Evidence |
|---|---|
| Activities | 1 (scoping), 2 (derivation) |
| Components | [selection/traversal.py](selection/traversal.py), [selection/rules.py](selection/rules.py), [selection/scope_file.py](selection/scope_file.py), [construction/profile.py](construction/profile.py), [construction/constructor.py](construction/constructor.py), [archimate/archi_file.py](archimate/archi_file.py), [archimate/model.py](archimate/model.py) |
| Specifications | [traversal-rules.yml](traversal-rules.yml) (TR1–TR5), [traversal-rules-process-performance.yml](traversal-rules-process-performance.yml) (PP1), [purpose_profiles/service_exposure.yml](purpose_profiles/service_exposure.yml), [purpose_profiles/process_performance.yml](purpose_profiles/process_performance.yml) |
| Experiments | exp-01 (reference condition), exp-05 (both purposes from one model) |
| Commands | `uv run --locked python run_process_construction_experiment.py --output-dir "$SCRATCH/exp-05"` (exits 1 by design, §5.4); individual steps in [docs/supervisor-demo.md](docs/supervisor-demo.md) |
| Outputs | `output/experiments/exp-05-process-performance-construction/{service-exposure,process-performance}-{selected-scope,dto-skeleton}.json`, `cross-purpose-construction-comparison.md` |
| Evaluation | Checkpoint 5 scenario group A (8 scenarios); 6C checks `construction.*` (33); Table 1 of [research-evaluation-summary.md](output/evaluation-cross-purpose/research-evaluation-summary.md) |
| Observed | Service exposure: 8 elements / 9 relationships, one ServiceInstance specification (anchor), 1 attribute, 3 information gaps. Process performance: 6 elements / 5 relationships, five ProcessExecution specifications (via the `constituent_processes` context), 5 attributes (identity / observed / derived), 9 information gaps. |
| Limitations | Scope adequacy or optimality is not evaluated (REQ1.6). One EA model. Constructor determinism is shown by repeated runs on one platform. |

### RQ2. How can the underlying digital model be operationalised through the integration and interpretation of operational evidence?

| Aspect | Evidence |
|---|---|
| Activities | 3 (operationalisation), 4 (operational interpretation) |
| Components | [runtime/validator.py](runtime/validator.py), [runtime/binding.py](runtime/binding.py), [runtime/evidence.py](runtime/evidence.py), [runtime/evidence_assessment.py](runtime/evidence_assessment.py), [runtime/identity.py](runtime/identity.py), [runtime/state.py](runtime/state.py), [runtime/service_instance.py](runtime/service_instance.py), [runtime/lifecycle.py](runtime/lifecycle.py), [runtime/process_execution.py](runtime/process_execution.py), [runtime/orchestration.py](runtime/orchestration.py), [runtime/operationalisation.py](runtime/operationalisation.py), [interpreters/registry.py](interpreters/registry.py), [interpreters/service_health.py](interpreters/service_health.py), [interpreters/process_performance.py](interpreters/process_performance.py), [interpreters/performance_policy.py](interpreters/performance_policy.py) |
| Fixtures | [bindings/service-monitor.yml](bindings/service-monitor.yml), [bindings/process-lifecycle.yml](bindings/process-lifecycle.yml), `synthetic-logs/test-0*.jsonl`, `synthetic-logs/process-lifecycle-{main,temporal,negative-controls}.jsonl`, [performance_policies/process-performance-thresholds.yml](performance_policies/process-performance-thresholds.yml) |
| Experiments | exp-01 (health evidence and exposure findings), exp-06 (lifecycle evidence, executions, performance interpretation, operationalisation assessment) |
| Commands | `uv run --locked python run_experiment.py --output-dir "$SCRATCH/exp-01"`; `uv run --locked python run_process_performance_experiment.py --output-dir "$SCRATCH/exp-06"` |
| Outputs | exp-01 `reference-{evidence,interpretations}.json`; exp-06 `process-executions.json`, `performance-interpretations.json`, `operationalisation-assessment.json`, `performance-summary.md` |
| Evaluation | Checkpoint 5 group B (12 scenarios); 6C checks `process_performance.*` (7), `operationalisation_paths.*` (20), `operationalisation_assessment.*` (34), `replay.*` (10), `safeguards.*` (9); Tables 3 and 5; [process-performance-results.json](output/evaluation-cross-purpose/process-performance-results.json) (independent recomputation from the raw fixture) |
| Observed | Degraded health yields `potentially_exposed` findings for Investigate, Validate and Notify Additional Stakeholders; actual disruption is always `unknown`. exp-06 main scenario at 2026-10-30T18:00Z: 8 executions (7 complete, 1 incomplete); Investigate 3 complete, mean 3900 s, 1/3 exceeding the default 3600 s threshold (3600 s exactly is not an exceedance); exp-06 58/58 expected outcomes. |
| Limitations | Synthetic observations replayed at explicit times (not stream processing). One source per binding, and no cross-source or case-level correlation. Conflicts are detected but not resolved. A redelivery with a changed `ingestion_time` is treated as a conflict (documented in 6C). |

### RQ3. How can insights derived from the DTO inform the maintenance and evolution of the underlying EA model?

| Aspect | Evidence |
|---|---|
| Activities | 4 (architectural feedback), then 1–2 re-executed on the corrected model |
| Components | [runtime/invocation.py](runtime/invocation.py), [runtime/identity.py](runtime/identity.py), [interpreters/dependency_conformance.py](interpreters/dependency_conformance.py), [feedback/eligibility.py](feedback/eligibility.py), [feedback/proposals.py](feedback/proposals.py), [feedback/proposal_validation.py](feedback/proposal_validation.py), [feedback/review.py](feedback/review.py), [feedback/application.py](feedback/application.py), [archimate/model_update.py](archimate/model_update.py), [experiments/feedback_loop.py](experiments/feedback_loop.py), [experiments/feedback_conditions.py](experiments/feedback_conditions.py) |
| Fixtures | [semantic_rules/service-invocation-to-serving.yml](semantic_rules/service-invocation-to-serving.yml), [proposal_policies/corrective-relationship-addition.yml](proposal_policies/corrective-relationship-addition.yml), [purpose_profiles/service_exposure.feedback.yml](purpose_profiles/service_exposure.feedback.yml), [bindings/process-tracing.yml](bindings/process-tracing.yml), `synthetic-logs/service-invocation*.jsonl`, [experiments/fixtures/](experiments/fixtures/) |
| Experiments | exp-02 (discrepancy detection, scoping control), exp-03 (eligibility, proposals, validation), exp-04 (simulated review, application, reconstruction) |
| Commands | `uv run --locked python run_feedback_experiment.py --output-dir "$SCRATCH/exp-02"`; `… run_proposal_experiment.py --output-dir "$SCRATCH/exp-03"`; `… run_feedback_loop_experiment.py --output-dir "$SCRATCH/exp-04"` |
| Outputs | exp-02 `discrepancy-comparison.json`; exp-03 `proposal-eligibility.json`, `architectural-change-proposals.json`; exp-04 `feedback/`, `corrected/corrected-ea-model.archimate`, `condition-comparison.json`, `feedback-loop-trace.json` |
| Evaluation | Checkpoint 5 groups C–F (7 + 10 + 12 + 10 scenarios); semantic traceability of the feedback chain (68 checks, 6 negative controls); Table 2 |
| Observed | Invocation evidence classifies Investigate as `potential_missing_relationship` in the incomplete model, `documented_dependency` in the reference model and `outside_selected_scope` in the scoping control. One proposal is generated (`proposal:fd3f7288…`), accepted by a simulated review and applied as `id-910d45a6d2c54333311ee0af24798742`. Reconstruction restores the third exposure finding. exp-02 23/23, exp-03 121/121, exp-04 46/46. |
| Limitations | Service exposure only, with one supported operation (adding an ApplicationService → BusinessProcess Serving relationship) and one semantic rule. The review is simulated, with no authentication. This is controlled counterfactual replay, not a model of organisational change. Feedback is not reused for process performance (REQ3.8 *not demonstrated*). |

### Principal findings

These findings are supported **within the evaluated scope**: one fictional
model, synthetic observations, two predefined purposes. They are not
universally validated principles.

| Finding | Activities | Primary evidence | Observed result | Key limitation |
|---|---|---|---|---|
| **F1** Purpose specificity extends beyond architectural scoping | 1–3 | Table 1 and the shared-elements table in [research-evaluation-summary.md](output/evaluation-cross-purpose/research-evaluation-summary.md); [cross-purpose-comparison.md](output/evaluation-cross-purpose/cross-purpose-comparison.md); exp-05 `cross-purpose-construction-comparison.md`; checks `construction.*` | Investigate, Validate and Notify Additional Stakeholders appear in both scopes. Under service exposure they are exposure targets with no operational entity (via `directly_served_processes`). Under process performance each gets a ProcessExecution specification (via `constituent_processes`). The operational entity types differ (ServiceInstance vs ProcessExecution), as do applicability (anchor vs context) and attribute kinds. | Purpose and anchor change together, so the purpose's effect is not isolated. Two purposes. |
| **F2** Operational connectivity does not guarantee sufficient operational knowledge | 3 | Table 5; [operationalisation-assessment-results.json](output/evaluation-cross-purpose/operationalisation-assessment-results.json); exp-06 `operationalisation-assessment.json`, `performance-summary.md` | `valid-binding-no-observations`: 14/14 records *configured, validated, no evidence observed*. Main scenario: the Notify Additional Stakeholders gap (GAP04) and its coverage record are *configured, validated, no evidence observed*. Its summary reports `no_observed_executions` and `insufficient_data`, not zero. | Relevance rules are design decisions per gap kind; readiness judgements have not been validated with practitioners. |
| **F3** Operational knowledge and analytical criteria can be separated | 3–4 | Table 4; [policy-variation-results.json](output/evaluation-cross-purpose/policy-variation-results.json); checks `policy_variation.*` (25) | Investigate threshold 1800 / 3600 / 5400 s → 3/3, 1/3, 0/3 exceeding. Durations (2700, 3600, 5400 s), the mean (3900 s), the executions and their supporting evidence are identical under all three policies. | One process varied through a process-specific override. Illustrative thresholds. A threshold-based notion of "prolonged" only. |
| **F4** Architectural knowledge influences analytical coverage | 1–2, 4 | exp-01 `baseline-comparison.json`; exp-04 `condition-comparison.json` (experimental column); Table 2 | With identical health evidence, removing Serving `id-46934` reduces the scope from 8/9 to 7/7 and the findings from 3 to 2. The Investigate finding becomes `no_longer_established`, meaning there is no architectural basis for it, which is not the same as "not exposed". | One deliberately removed relationship. Real omissions may be less clean. |
| **F5** Operational evidence can inform architectural evolution | 4, then 1–2 | exp-02–exp-04; Table 2 (corrected column); `feedback-loop-trace.json`; feedback-chain traceability (68 checks) | The evidence-supported proposal is accepted (simulated) and revalidated at application time, and the change is applied to a new model version. Reconstruction with unchanged rules, profile and evidence restores 8/9 and 3 findings. | This restores analytical coverage, not organisational performance. Simulated review. Service exposure only. |

---

## 3. DTO skeleton: conceptual components and their implementation

The six conceptual components are not six JSON structures. Each skeleton field
is derived from the purpose profile by
[construction/constructor.py](construction/constructor.py). Example skeletons:
`output/experiments/exp-01-removed-serving-relationship/reference-dto-skeleton.json`
(service exposure) and
`output/experiments/exp-05-process-performance-construction/process-performance-dto-skeleton.json`.

| Conceptual component | In the skeleton (contained) | Referenced by the skeleton | Retained only in the purpose profile | Established / assessed during operationalisation | Assessment |
|---|---|---|---|---|---|
| 1. Architectural structure | `anchor.ea_reference`; `architectural_context` (per named context: `element_id`, `relationship_id`) | `source`: model id and sha256; selected-scope file name and sha256; traversal rules and sha256. The full subset (elements, relationships, selecting rule) is in `*-selected-scope.json`. | `behavior.required_ea_relationships` definitions (type, direction, target type) | Bindings are validated against the scope and skeleton (same model) | **Partially contained, fully referenced.** The skeleton holds the anchor and the purpose-relevant contexts. The complete subset is a separate, hash-referenced artefact. |
| 2. Operational entity specifications | `operational_requirements`: `type`, `ea_reference`, `identity_binding` (`unresolved` / `not_required`), `applies_via` for context-based applicability | — | `operational_types[].description`; `corresponds_to` as written (`anchor` / `context:<name>`) | ServiceInstance / ProcessExecution records; per-requirement coverage records in the operationalisation assessment | **Implemented.** |
| 3. Operational attribute specifications | `attribute_schemas`: name, datatype, allowed values, `evidence_required`; optional `kind`, `unit`, `required`, `derived_from` | — | attribute `description` text | Observed and derived attribute values on operational entities (`observed_attributes`, `derived_attributes`) | **Implemented.** Free-text descriptions are not carried into the skeleton. |
| 4. Binding requirements | **No separate list.** Each profile `binding_requirements` entry is materialised as one information gap per applicable element: `kind`, `requirement` (the requirement's name), `target` (resolved element id) and/or `attribute`, `status: unresolved`. Operational requirements also carry `identity_binding: unresolved`. | `purpose_profile` id, version, file name and sha256 | the unexpanded target expression (e.g. `context:constituent_processes`); gap records do not carry `applies_via` | Binding files (`bindings/*.yml`) are validated against the skeleton. The operationalisation assessment records, per gap, *configured / validated / relevant evidence* | **Implemented as gaps, not as a distinct structure.** See the analysis below. |
| 5. Analytical and behavioural specifications | `behavior`: `interpreter`, `on_state`, `interpretation` (output type), `limitations` | — | — | The interpreter is resolved through [interpreters/registry.py](interpreters/registry.py). Thresholds come from a separate performance policy, not from the skeleton. The analytical logic is in code. | **Declarative part implemented.** The skeleton names the capability. It does not contain the analytical criteria, which are deliberately kept outside it (see F3). |
| 6. Information gaps and limitations | `information_gaps` (binding-requirement gaps plus `missing_ea_context` when a required context is empty); `behavior.limitations` | — | — | The separate operationalisation assessment ([runtime/operationalisation.py](runtime/operationalisation.py)); the skeleton is never modified and its gaps remain `unresolved` | **Implemented.** Limitations are stored under `behavior`, not alongside the gaps. |

**Binding requirements: are they sufficiently preserved?**

- **Identification: yes, within the implemented kinds.** Every binding
  requirement yields at least one gap with its name, kind and resolved target
  or attribute. A context-based requirement such as
  `process_definition_identity` yields one gap per element (GAP01–GAP05 in
  the process performance skeleton). With the profile reference (id,
  version, sha256), the original declaration can be recovered from the
  profile file.
- **Assessment: yes, but the rules are in code, not declared.** The
  operationalisation assessment reads each gap and decides per gap *kind*
  and entity type which binding element and which evidence is relevant
  (e.g. a `process_started` observation supports `started_at` but not
  `completed_at`). New requirement kinds therefore need code.
- **Limits:**
  - Gaps do not record which context a requirement applied through.
  - Gaps from binding requirements are distinguished from scoping gaps
    (`missing_ea_context`) only by `kind`.
  - The skeleton cannot express that a requirement is already satisfied.
    This is by design: satisfaction is assessed separately, at an explicit
    `as_of`.

**Manuscript reconciliation issues.** These apply if the manuscript describes
the skeleton more strongly than the implementation supports:

- **Architectural structure:** the skeleton *references* the full
  architectural subset by hash; it does not contain it.
- **Binding requirements:** they are represented as information gaps (plus
  `identity_binding`), not as a separate structure.
- **Analytical specifications:** the skeleton declares the interpreter and
  output type. Analytical criteria (thresholds) and analytical logic are
  outside it.
- **Limitations:** these are `behavior.limitations`.

---

## 4. Kinds of evidence

These categories overlap: one execution can contribute to several. **They
are not independent empirical observations and must not be summed.**

| Kind | What it is | Count (committed 6C record) | Where |
|---|---|---|---|
| Research experiments | Controlled experiments with hand-written expected outcomes, each run against fixed inputs | 6 (exp-01 … exp-06), with 17, 23, 121, 46, 28 (historical; 27/28 now, §5.4) and 58 expected outcomes | `experiments/*.yml`; `output/experiments/*/` |
| Scenario-based evaluation (Checkpoint 5) | 59 scenarios in groups A–F (construction 8, operationalisation and interpretation 12, discrepancy detection 7, corrective proposals 10, architectural application 12, reconstruction and feedback closure 10), re-evaluated against the current version | 59/59 passed | `output/evaluation/scenario-catalogue.json`; `output/evaluation-cross-purpose/scenario-results.json` |
| Consolidated cross-purpose checks (6C) | Expected-versus-observed checks from [evaluation/cross-purpose-evaluation.yml](evaluation/cross-purpose-evaluation.yml): reuse 45, regression 39, operationalisation assessment 34, construction 33, policy variation 25, reproducibility 21, operationalisation paths 20, traceability 12, replay 10, safeguards 9, process performance 7 | 255/255 passed | `scenario-results.json` → `cross_purpose_checks` |
| Semantic traceability checks | Checks that follow referenced records and recompute identifiers, durations, thresholds and aggregates | feedback chain 68 (presence 8, resolution 12, consistency 38, reconstructability 10); process performance chain 103 semantic + 1 aggregated provenance = 104; together 172 | [semantic-traceability-evaluation.json](output/evaluation-cross-purpose/semantic-traceability-evaluation.json); Table 7 |
| Forged negative controls (traceability) | Deliberately introduced inconsistencies, with identifiers recomputed so that only semantic checks can catch them | 13 detected of 13 (6 feedback chain + 7 process performance chain) | same file; Table 7 |
| Other negative controls | Rejection and withholding scenarios inside the experiments (e.g. exp-02 invalid / not-relevant events, exp-03 scenario G, exp-04's 29 application controls, exp-06 temporal, negative and policy controls) | per experiment | each experiment's `*-evaluation.json` / `negative-control-results.json` |
| Automated implementation tests | pytest suite. Several tests rerun experiments into temporary directories, so they overlap with the experiments. | 591 passed, 0 failed, 0 skipped | `tests/`; `reproducibility-evaluation.json` → `test_suite` |

**How the counts nest.**
- The 12 `traceability.*` checks among the 255 are aggregates over the
  68 + 104 traceability checks.
- `regression.*` aggregates the six experiments.
- `reproducibility.*` includes the test-suite result.
- The 172 traceability checks examine records produced by exp-04 and exp-06.
  They are not additional experiments.

---

## 5. Evaluation integrity

### 5.1 The evaluated implementation and commit `cc740d2`

- [evaluation-manifest.json](output/evaluation-cross-purpose/evaluation-manifest.json)
  records the evaluated implementation as base commit `d870233` (6B) plus 13
  working-tree files. The evaluation ran before those files were committed.
- The sha256 of each of the 13 files equals the corresponding file in
  `cc740d2`. All 13 were verified.
- `git diff --name-status d870233 cc740d2` lists exactly those 13 files plus
  the generated `output/evaluation-cross-purpose/` record.
- **`cc740d2` is therefore the evaluated implementation together with its
  evaluation record.**
- One of the 13 is `README.md`. Its recorded hash refers to the development
  README, which is preserved as `cc740d2:README.md`; a link-adjusted copy is
  [docs/development-history.md](docs/development-history.md).

### 5.2 Historical records are preserved

- Checkpoint 5 (`output/evaluation/`) and every experiment record are
  compared with fresh reruns, never regenerated.
- Expectations were written by hand before execution. Three were corrected
  after their first execution, and each correction is disclosed:
  - the exp-06 execution count, 9 → 8 (an arithmetic slip, noted in the
    exp-06 specification);
  - the 6C replay-metadata expectation;
  - the 6C additional-anchor comparison.

  See [threats-to-validity.md](output/evaluation-cross-purpose/threats-to-validity.md).

### 5.3 Independent recomputation and reuse assessment

- The process performance main scenario is recomputed from the raw fixture,
  independently of the runtime, and compared
  ([process-performance-results.json](output/evaluation-cross-purpose/process-performance-results.json)).
- Reuse is classified per component in
  [reuse-assessment.md](output/evaluation-cross-purpose/reuse-assessment.md).
  It is based on byte comparison with the Checkpoint 5 commit and on the
  files actually executed on each purpose's path
  (`evaluation/invocation_probe.py`).
- Unsupported claims are listed in
  [claims-evidence-matrix.md](output/evaluation-cross-purpose/claims-evidence-matrix.md).

### 5.4 Experiment 5 (version-aware)

- The committed exp-05 record (Checkpoint 6A) reports **28/28**. At 6A the
  declared `process_performance` interpreter was not implemented, so a
  construction-only dispatch returned `not_implemented`.
- The interpreter was implemented in 6B. The same call now returns
  `missing_runtime_input`: it is implemented but has no runtime inputs.
- Run on its own today, `run_process_construction_experiment.py` reports
  **27/28 and exits with status 1**. It prints
  `error: expected outcomes not met: process-performance: dispatch status`.
- **This is intended.** The historical expectation is preserved rather than
  rewritten.
- The consolidated evaluation accounts for the difference with 12
  `regression.exp-05.*` checks. They confirm that:
  - the historical record is preserved;
  - the dispatch status is the only differing outcome;
  - scope and skeletons are byte-identical;
  - no other interpreter is substituted;
  - the recorded source fingerprints match the sources.
- `tests/test_process_performance_construction.py::test_exp05_is_reproducible`
  asserts the same.

### 5.5 Environment dependence

- Archi verification is optional and looks for the macOS path
  `/Applications/Archi.app`.
- When Archi is absent the check is recorded as *skipped*. Under the 6C
  assessment rule, skipped evidence caps a linked criterion at *partially
  demonstrated*.
- The committed record was produced with Archi 5.9.0 present. Phase C
  measured the effect of its absence:
  - Archi verification is recorded as skipped;
  - scenario F1 becomes `passed_with_skipped_evidence` (58/59);
  - criterion REQ3.6 becomes *partially demonstrated*;
  - the overall REQ1–REQ5 assessments and all 255 checks are unchanged.
- Interactive verification in the Archi GUI was not performed.

### 5.6 Historical baselines: git or standalone

Several evaluation operations compare the current implementation with three
historical commits:
- reuse classification against Checkpoint 5 and 6B;
- the exp-05 and exp-06 reuse records against Checkpoint 5 and 6A;
- the Checkpoint 5 → 6B extension diff;
- the 6B interpreter executed by the safeguard checks.

These comparisons are still computed on every run, against the current
files. Only the historical side comes from either the original git commits
or the byte-exact snapshots in
[research-baselines/](research-baselines/README.md). Both sources are
verified against one manifest of sha256 values and git blob ids.

Missing or inconsistent baseline information stops the evaluation; it is
never treated as "added" or "no difference". Without git metadata, the
commit and working-tree status are recorded as unavailable, never as clean.

Phase B2 verification (same machine as the 6C record, Archi available in
every mode):

| Result | 6C record | git baselines | snapshot baselines | no `.git` (auto → snapshot) |
|---|---|---|---|---|
| Cross-purpose checks | 255/255 | 255/255 | 255/255 | 255/255 |
| Checkpoint 5 scenarios | 59/59 | 59/59 | 59/59 | 59/59 |
| exp-01 … exp-06 | 17, 23, 121, 46, 27/28, 58 | same | same | same |
| Tests | 591 passed | 637 passed | 637 passed | 632 passed, 2 skipped |

- 17 scientific output files are byte-identical across all four columns.
- The remaining differences are provenance: commit, working tree, baseline
  source and current-source hashes.
- The test count differs because of the 46 new baseline tests. Without git,
  the two snapshot-versus-git tests skip.

Phase C repeated this from the committed candidate (`f179e8d`) with the same
17 files identical to the 6C record. The locations were:
- a fresh full clone, run twice and byte-identical;
- a ZIP archive with no git repository visible;
- a real shallow clone.

See [docs/standalone-artifact-assessment.md §9 and §11](docs/standalone-artifact-assessment.md#11-final-verification-phase-c).

---

## 6. Reconciling REQ1–REQ5 with RQ1–RQ3 and F1–F5

The evaluation records assess five requirements (REQ1–REQ5) defined at
Checkpoint 5 (see
[requirements-assessment.md](output/evaluation-cross-purpose/requirements-assessment.md)).
The manuscript's RQs and findings were formulated later. The correspondence
below is an interpretive mapping made for this document. It is **not**
recorded in, and does not alter, the evaluation outputs. The 6C summary
itself notes that "the manuscript wording is to be reconciled separately".

| Requirement (6C assessment) | Corresponds to | Notable criteria |
|---|---|---|
| REQ1 Systematic and repeatable construction (*demonstrated within evaluated scope*) | RQ1; F1, F4 | REQ1.2 follows architectural changes (F4); REQ1.5 gaps vs operational status (F2); REQ1.7 distinct purposes (F1); REQ1.6 scope adequacy *not evaluated* |
| REQ2 Operational integration and interpretation (*demonstrated*) | RQ2; F2, F3 | REQ2.8 observed/derived attributes; REQ2.10 readiness vs evidence (F2); REQ2.6 continuous operation and REQ2.7 practitioner meaning *not evaluated* |
| REQ3 Architectural feedback (*demonstrated*) | RQ3; F5 | REQ3.1 omission vs scoping; REQ3.4 human-mediated *partially* (simulated); REQ3.7 acceptance/improvement *not evaluated*; REQ3.8 feedback across purposes *not demonstrated* |
| REQ4 Traceability (*demonstrated*) | cross-cutting support for RQ2, RQ3 | REQ4.3 forged inconsistencies detected; REQ4.5 every operation *partially* |
| REQ5 Configurability, reuse and extensibility (*partially demonstrated*) | cross-cutting; F1, F3 | REQ5.9 policy separability (F3); REQ5.4 other organisations *not evaluated*; REQ5.6 other observation types or feedback operations *partially* |

---

## 7. Limitations by claim

| Claim area | Limitation |
|---|---|
| All | One fictional organisation (ArchiSurance), synthetic observations, fixed replay times. Expectations were written by the same researcher who implemented the artefact. Run on one environment (macOS arm64, Python 3.14.6). |
| Construction (RQ1, F1) | Two predefined purposes; purpose and anchor co-vary. Scope adequacy not evaluated. Cross-purpose reuse does not establish unrestricted extensibility: the second purpose needed purpose-specific runtime and interpreter code. |
| Operationalisation (RQ2, F2, F3) | Not continuous or near-real-time (a potential extension, not evaluated). Illustrative thresholds. No forecasting, simulation, causal analysis, conflict resolution or cross-source correlation. |
| Feedback (RQ3, F4, F5) | Service exposure only; one operation; simulated approval. Restoration of analytical coverage, not improvement of organisational performance. No prescriptive feedback. Not reused for process performance. |
| External validity | Cross-organisation generalisability, organisational effectiveness and practitioner acceptance are not established. |

Full list: [threats-to-validity.md](output/evaluation-cross-purpose/threats-to-validity.md)
(6C) and [output/evaluation/threats-to-validity.md](output/evaluation/threats-to-validity.md)
(Checkpoint 5).

---

## 8. Third-party material

The following tracked files contain or derive from the ArchiSurance model.
It states *"Copyright (c) 2020, The Open Group. See document Y194 for the
copyright notice"* and includes a diagram note attributed to Strategyzer.com
under CC BY-SA 3.0. **Redistribution permission has not been confirmed. This
is an open release blocker.**

| File | Relation to ArchiSurance |
|---|---|
| `ArchiSurance.archimate` | the model ("ArchiSurance 3.1 Case Study (revised)"), sha256 `91b8ee81…` |
| `output/experiments/exp-01-removed-serving-relationship/experimental-ea-model.archimate` | full copy with one relationship removed (contains the notice) |
| `output/experiments/exp-04-architectural-feedback-loop/corrected/corrected-ea-model.archimate` | full copy with one relationship added (contains the notice) |
| `experiments/fixtures/alt-composite-parent.archimate`, `alt-realizing-component.archimate` | small hand-written fixtures reusing ArchiSurance element IDs and names |
| `*-selected-scope.json`, `*-dto-skeleton.json` and other outputs, tests and specifications | contain ArchiSurance element IDs and names as extracted data |

No licence is asserted for these files. Software dependencies (PyYAML,
pytest) are installed from PyPI and are not redistributed.
