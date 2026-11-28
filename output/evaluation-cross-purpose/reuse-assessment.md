# Reuse and extensibility assessment (Checkpoint 6C)

Baseline: Checkpoint 5 commit `d19110538a1d`. Generated from `reuse-assessment.json`.

Each component is classified from (a) a byte comparison of its files with the Checkpoint 5 commit and (b) the files actually executed on each purpose's construction-to-assessment path (`evaluation/invocation_probe.py`). A component is not counted as reused because of a shared name or responsibility.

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

## Notes per component

- **Purpose profile schema:** Context-based applicability (context:<name>) and attribute semantics (kind, unit, required, derived_from) added; backward compatible.
- **DTO constructor:** One requirement or gap per resolved context element, applies_via provenance, duplicate-applicability safeguard, implementation provenance.
- **Operational entity applicability:** Anchor applicability (Checkpoint 5) plus context applicability (6A).
- **Attribute specifications:** Observed, derived and identity kinds are declared in the profile; derivation rules live in the purpose-specific runtime.
- **Shared construction entry point:** construct_condition extracted from run_condition; run_condition dispatches through the registry.
- **Binding validation helpers:** check_same_model and REVIEWED_STATUSES reused by the lifecycle validator; BindingValidator itself is service-health specific.
- **Evidence store:** One evidence-kind entry added for (process_monitoring, process_lifecycle); store, duplicate and conflict logic unchanged.
- **Identity resolution:** Used by the lifecycle binding and by corrective feedback (dependency conformance), not by the service health path, which binds a single identity.
- **Runtime orchestration:** Shared steps; steps 2-5 delegate to one runtime per operational entity type.
- **Operationalisation assessment:** Shared representation and summary; purpose-specific assessor rules.
- **Corrective architectural feedback:** Reused unchanged for service exposure (exp-02 to exp-04); not implemented for process performance. runtime/invocation.py also supplies the not-relevant error reused by the lifecycle binding.

## Extension effort (Checkpoint 5 → 6B)

What was required to introduce the process performance purpose, by category. Counts describe the extension; they are not a measure of reuse effectiveness.

| Category | Files | Examples |
|---|---|---|
| purpose specifications | 1 | `purpose_profiles/process_performance.yml` |
| traversal rules | 1 | `traversal-rules-process-performance.yml` |
| observation contracts and bindings | 2 | `bindings/process-lifecycle-negative-controls.yml`, `bindings/process-lifecycle.yml` |
| analytical policy configuration | 1 | `performance_policies/process-performance-thresholds.yml` |
| synthetic evidence fixtures | 3 | `synthetic-logs/process-lifecycle-main.jsonl`, `synthetic-logs/process-lifecycle-negative-controls.jsonl`, `synthetic-logs/process-lifecycle-temporal.jsonl` |
| reusable construction extensions | 3 | `construction/constructor.py`, `construction/profile.py`, `experiments/conditions.py` |
| reusable orchestration and dispatch | 5 | `interpret.py`, `interpreters/registry.py`, `runtime/evidence.py` … |
| purpose-specific runtime logic | 2 | `runtime/lifecycle.py`, `runtime/process_execution.py` |
| purpose-specific interpretation logic | 2 | `interpreters/performance_policy.py`, `interpreters/process_performance.py` |
| experiment specifications and runners | 4 | `experiments/exp-05-process-performance-construction.yml`, `experiments/exp-06-process-performance-operationalisation.yml`, `run_process_construction_experiment.py` … |
| tests | 3 | `tests/test_process_performance_construction.py`, `tests/test_process_performance_operationalisation.py`, `tests/test_research_evaluation.py` |
| documentation | 2 | `.gitignore`, `README.md` |
| committed experiment outputs | 27 | `output/experiments/exp-05-process-performance-construction/construction-evaluation.json`, `output/experiments/exp-05-process-performance-construction/cross-purpose-construction-comparison.json`, `output/experiments/exp-05-process-performance-construction/cross-purpose-construction-comparison.md` … |

## Why the new purpose required implementation

Process performance needed an operational entity whose attributes are derived from correlated lifecycle observations (start, completion, duration). The existing service health runtime holds a single state attribute per bound service instance and has no notion of execution identity or derivation. A lifecycle contract, execution correlation, derivation rules, a threshold policy and an interpreter were therefore implemented; the construction method, evidence store, temporal and conflict assessment, identity resolution and dispatch were reused. The method does not promise that arbitrary analytical capabilities can be added through configuration alone.

## Remaining constraints

- Four ArchiMate element types can be loaded into a scope; traversal follows declared relationship types only.
- Two operational entity types (ServiceInstance, ProcessExecution), each with its own runtime; one entity type per operationalisation path.
- Interpreters are explicitly registered code; no dynamic loading.
- Event contracts (status transition, interaction, lifecycle) are code constants.
- Execution identity is local to a source and process definition.
- One corrective feedback operation (add a ServingRelationship).
- Purposes are configured as profiles; there is no natural-language purpose translation.
