# Cross-purpose comparison (Checkpoint 6C)

Generated from `cross-purpose-comparison.json`. Both constructions are re-derived from `ArchiSurance.archimate` by a fresh exp-05 run.

## Constructed representations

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

_Purpose and anchor change together; the comparison shows systematic construction under two distinct purpose configurations, not the isolated effect of purpose._

## Shared architectural elements

Investigate, Notify Additional Stakeholders and Validate appear in both scopes with different representational responsibilities:

| Element | Service exposure | Process performance |
|---|---|---|
| Investigate | directly_served_processes via id-46934; no operational entity; potential exposure target: True | constituent_processes via id-46626; ProcessExecution specification |
| Notify Additional Stakeholders | directly_served_processes via id-46986; no operational entity; potential exposure target: True | constituent_processes via id-46642; ProcessExecution specification |
| Validate | directly_served_processes via id-46975; no operational entity; potential exposure target: True | constituent_processes via id-46658; ProcessExecution specification |

Handle Claim is parent context (TR3, include_parent_only) under service exposure and the anchor under process performance.

## Operationalisation responsibilities

| Responsibility | Service exposure | Process performance | Classification |
|---|---|---|---|
| Loading and validating construction artefacts | runtime.orchestration.load_construction | runtime.orchestration.load_construction | shared implementation |
| Binding configuration and validation | runtime.binding + runtime.validator.BindingValidator | runtime.lifecycle.LifecycleValidator (reuses check_same_model, REVIEWED_STATUSES) | shared implementation |
| Operational identity resolution | single bound identity (runtime.validator.BindingValidator) | runtime.identity.resolve_identity via LifecycleValidator | conceptually equivalent, purpose-specific implementation |
| Observation validation | BindingValidator.validate_event | LifecycleValidator.validate_event | conceptually equivalent, purpose-specific implementation |
| Evidence registration | runtime.evidence.EvidenceStore | runtime.evidence.EvidenceStore | shared implementation |
| Duplicate and conflict assessment | EvidenceStore; runtime.state contradictions | EvidenceStore; runtime.evidence_assessment.assess_evidence | shared implementation |
| Temporal availability | runtime.state (bitemporal known_since) | runtime.evidence_assessment.is_known | conceptually equivalent, purpose-specific implementation |
| Runtime representation construction | ServiceInstanceRegistry + StateHistory | runtime.process_execution.establish_executions | conceptually equivalent, purpose-specific implementation |
| Interpreter selection | interpreters.registry.dispatch | interpreters.registry.dispatch | shared implementation |
| Traceable interpretation generation | interpreters.service_health | interpreters.process_performance + performance_policy | conceptually equivalent, purpose-specific implementation |
| Operationalisation assessment | runtime.operationalisation (ServiceInstanceAssessor) | runtime.operationalisation (ProcessExecutionAssessor) | shared implementation |

Files executed on both purposes' operational paths (15): `archimate/archi_file.py`, `archimate/model.py`, `construction/constructor.py`, `construction/profile.py`, `experiments/conditions.py`, `fingerprint.py`, `interpreters/registry.py`, `runtime/evidence.py`, `runtime/evidence_assessment.py`, `runtime/operationalisation.py`, `runtime/orchestration.py`, `runtime/validator.py`, `selection/rules.py`, `selection/scope_file.py`, `selection/traversal.py`.

_One operational entity type per skeleton (multiple instances of it are supported). The corrective feedback pipeline (exp-02 to exp-04) keeps its previous execution path._
