# Cross-purpose construction comparison

Generated from `cross-purpose-construction-comparison.json`. Purpose and anchor both differ between the two constructions; differences are intended consequences of the change of purpose and anchor, not the isolated effect of the purpose alone.

| Dimension | Service exposure | Process performance |
|---|---|---|
| Organisational concern | Business processes potentially exposed to degraded application services | Execution durations of the constituent processes of claims handling |
| Anchor | Claims Administration (ApplicationService, id-46909) | Handle Claim (BusinessProcess, id-46608) |
| Traversal rules | traversal-rules.yml | traversal-rules-process-performance.yml |
| Selected elements | 8: Handle Claim (BusinessProcess), Investigate (BusinessProcess), Underwriting (BusinessFunction), Notify Additional Stakeholders (BusinessProcess), Validate (BusinessProcess), Claims Handling (BusinessFunction), Claims Administration (ApplicationService), Home & Away Policy Administration (ApplicationComponent) | 6: Pay (BusinessProcess), Handle Claim (BusinessProcess), Investigate (BusinessProcess), Capture Information (BusinessProcess), Notify Additional Stakeholders (BusinessProcess), Validate (BusinessProcess) |
| Selected relationships | 9: CompositionRelationship, RealizationRelationship, ServingRelationship | 5: CompositionRelationship |
| Relationship semantics | Service dependencies (realization, serving, parent process context) | Process decomposition (composition) |
| Operational entity | ServiceInstance | ProcessExecution |
| Operational requirements | 1 (anchor) | 5 (one per constituent process) |
| Operational attributes | health_status | process_execution_id [identity], started_at [observed], completed_at [observed], execution_status [derived], duration_seconds [derived, seconds] |
| Evidence requirements (information gaps) | 3: missing_identity_binding, missing_observation_source (health_status), unverified_event_semantics (health_status) | 9: missing_correlation_binding (process_execution_id), missing_identity_binding, missing_observation_source (started_at), unverified_event_semantics (completed_at), unverified_event_semantics (started_at) |
| Analytical capability | service_health → potentially_exposed | process_performance → prolonged_execution |
| Interpreter dispatch | completed | not_implemented |
| Construction mechanism | construct_condition (traversal, scope, skeleton) | the same construct_condition |

## Elements represented differently

| Element | Service exposure | Process performance |
|---|---|---|
| Handle Claim (id-46608) | selected by TR3; no operational entity | selected by anchor; anchor, no operational entity |
| Investigate (id-46627) | selected by TR2; architectural context: directly_served_processes, no operational entity | selected by PP1; architectural context: constituent_processes, operational entity: ProcessExecution |
| Notify Additional Stakeholders (id-46643) | selected by TR2; architectural context: directly_served_processes, no operational entity | selected by PP1; architectural context: constituent_processes, operational entity: ProcessExecution |
| Validate (id-46659) | selected by TR2; architectural context: directly_served_processes, no operational entity | selected by PP1; architectural context: constituent_processes, operational entity: ProcessExecution |

Shared relationships: id-46626 (CompositionRelationship; service-exposure: TR3, process-performance: PP1), id-46642 (CompositionRelationship; service-exposure: TR3, process-performance: PP1), id-46658 (CompositionRelationship; service-exposure: TR3, process-performance: PP1)

## Reuse

| Component | Status relative to the Checkpoint 5 commit |
|---|---|
| archimate/archi_file.py | unchanged |
| archimate/model.py | unchanged |
| selection/traversal.py | unchanged |
| selection/rules.py | unchanged |
| selection/scope_file.py | unchanged |
| construction/constructor.py | extended |
| construction/profile.py | extended |
| experiments/conditions.py | extended |
| fingerprint.py | unchanged |
| interpreters/service_health.py | unchanged |
| interpreters/registry.py | added |
| purpose_profiles/process_performance.yml | added |
| purpose_profiles/service_exposure.yml | unchanged |
| traversal-rules-process-performance.yml | added |
| traversal-rules.yml | unchanged |

Construction evaluation: 28/28 expected outcomes met (`construction-evaluation.json`). No operational interpretation is reported for process performance: its interpreter is declared, not implemented.
