# Controlled comparison

Generated from `controlled-comparison.json`, computed from a fresh rerun of exp-04.

| Property | Reference EA | Incomplete EA | Corrected EA |
|---|---|---|---|
| Anchor Serving relationships to BusinessProcesses | id-46934 → Investigate (id-46627), id-46975 → Validate (id-46659), id-46986 → Notify Additional Stakeholders (id-46643) | id-46975 → Validate (id-46659), id-46986 → Notify Additional Stakeholders (id-46643) | id-46975 → Validate (id-46659), id-46986 → Notify Additional Stakeholders (id-46643), id-910d45a6d2c54333311ee0af24798742 → Investigate (id-46627) |
| Relationship to Investigate (id-46627) and its provenance | id-46934 (original model content) | absent | id-910d45a6d2c54333311ee0af24798742 (dto-feedback: proposal:fd3f728811522…) |
| Selected elements | 8 | 7 | 8 |
| Selected relationships | 9 | 7 | 9 |
| Operational requirements | ServiceInstance for id-46909 | ServiceInstance for id-46909 | ServiceInstance for id-46909 |
| Attribute schemas | ServiceInstance.health_status | ServiceInstance.health_status | ServiceInstance.health_status |
| Construction information gaps | missing_identity_binding, missing_observation_source, unverified_event_semantics | missing_identity_binding, missing_observation_source, unverified_event_semantics | missing_identity_binding, missing_observation_source, unverified_event_semantics |
| Operational state (instances / evidence / assertions / coverage) | 1 / 1 / 1 / covered | 1 / 1 / 1 / covered | 1 / 1 / 1 / covered |
| Service health at as_of | degraded | degraded | degraded |
| Potential exposure targets | Investigate (id-46627) via id-46934, Notify Additional Stakeholders (id-46643) via id-46986, Validate (id-46659) via id-46975 | Notify Additional Stakeholders (id-46643) via id-46986, Validate (id-46659) via id-46975 | Investigate (id-46627) via id-910d45a6d2c54333311ee0af24798742, Notify Additional Stakeholders (id-46643) via id-46986, Validate (id-46659) via id-46975 |
| Dependency conformance | Investigate (id-46627): documented_dependency, Validate (id-46659): documented_dependency | Investigate (id-46627): potential_missing_relationship, Validate (id-46659): documented_dependency | Investigate (id-46627): documented_dependency, Validate (id-46659): documented_dependency |
| Proposal eligibility | Investigate (id-46627): not_applicable, Validate (id-46659): not_applicable | Investigate (id-46627): eligible, Validate (id-46659): not_applicable | Investigate (id-46627): not_applicable, Validate (id-46659): not_applicable |
| Corrective proposals | 0 | 1 | 0 |

## Findings preserved, lost and restored

|  | Targets |
|---|---|
| Preserved in all conditions | Notify Additional Stakeholders (id-46643), Validate (id-46659) |
| Lost without correction | Investigate (id-46627) |
| Restored by correction | Investigate (id-46627) |
| New in corrected (not in reference) | – |
| Preserved findings keep their supporting relationship | yes |
| Restored finding cites the applied relationship (id-910d45a6d2c54333311ee0af24798742) | yes |
| Restored finding does not cite the removed relationship (id-46934) | yes |

## Ablation-style comparison

The same incomplete architecture operated without corrective feedback (experimental condition) and after the complete feedback loop (corrected condition), with identical evidence and configuration.

| Property | Without corrective feedback | With corrective feedback |
|---|---|---|
| anchor serving relationships | id-46975: Validate (id-46659), id-46986: Notify Additional Stakeholders (id-46643) | id-46975: Validate (id-46659), id-46986: Notify Additional Stakeholders (id-46643), id-910d45a6d2c54333311ee0af24798742: Investigate (id-46627) |
| selected elements | id-46608, id-46630, id-46643, id-46659, id-46667, id-46909, id-46918 | id-46608, id-46627, id-46630, id-46643, id-46659, id-46667, id-46909, id-46918 |
| selected relationships | id-46642, id-46658, id-46973, id-46975, id-46984, id-46986, id-46995 | id-46626, id-46642, id-46658, id-46973, id-46975, id-46984, id-46986, id-46995, id-910d45a6d2c54333311ee0af24798742 |
| exposure | Notify Additional Stakeholders (id-46643): id-46986, Validate (id-46659): id-46975 | Investigate (id-46627): id-910d45a6d2c54333311ee0af24798742, Notify Additional Stakeholders (id-46643): id-46986, Validate (id-46659): id-46975 |
| dependency | Investigate (id-46627): potential_missing_relationship, Validate (id-46659): documented_dependency (id-46975) | Investigate (id-46627): documented_dependency (id-910d45a6d2c54333311ee0af24798742), Validate (id-46659): documented_dependency (id-46975) |
| eligibility | Investigate (id-46627): eligible, Validate (id-46659): not_applicable | Investigate (id-46627): not_applicable, Validate (id-46659): not_applicable |
| corrective proposals | 1 | 0 |

Unchanged between the two: operational_requirements, attribute_schemas, information_gaps, operational_state.

Controlled component-level (ablation-style) comparison of the contribution of corrective feedback. Not a comparison with other DTO construction methods.

## Experimental isolation

| Held constant across the three conditions | Constant |
|---|---|
| purpose profile | yes |
| anchor | yes |
| traversal rules | yes |
| operational specifications | yes |
| health observation binding | yes |
| invocation observation binding and identity mappings | yes |
| health evidence | yes |
| invocation evidence | yes |
| semantic rule | yes |
| feedback configuration and proposal policy | yes |
| analytical replay time | yes |

| Necessarily changing | Differs in every condition |
|---|---|
| EA model sha256 | yes |
| selected scope fingerprint | yes |
| DTO skeleton fingerprint | yes |
| dependency interpretation ids | yes |

Controlled counterfactual replay: the same historical evidence interpreted against three architectural representations at the same analytical time. Not live synchronisation. The construction_id is the profile id in every condition; constructions are distinguished by their model, scope and skeleton fingerprints.
