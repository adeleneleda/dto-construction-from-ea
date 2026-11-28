# Configurability, reuse and extensibility (REQ5)

Hand-written assessment based on inspection of the implementation, the
existing experiments and the additional-anchor demonstration
(`additional-anchor/additional-anchor-result.json`). It separates what was
**demonstrated by execution** from what is an **architectural assessment** of
extensibility. REQ5 is assessed as *partially demonstrated*.

## 1. Implementation-to-concept mapping

| Category | Component | Responsibility | Fixed in code |
|---|---|---|---|
| Generic construction mechanism | `selection/traversal.py`, `selection/rules.py` | Breadth-first, rule-driven scope selection from any anchor | Rule actions (`include`, `include_parent_only`, `optional`) |
| Generic construction mechanism | `selection/scope_file.py` | Fingerprinted selected subgraph | Only ApplicationComponent, ApplicationService, BusinessProcess and BusinessFunction can be loaded into a scope (`archimate/model.py: ELEMENT_CLASSES`); a rule selecting any other type makes loading fail |
| Generic construction mechanism | `construction/constructor.py`, `construction/profile.py` | Skeleton from scope + purpose profile: operational types, attribute schemas, required EA relationships, information gaps | Profile references can only name the `anchor` (`SUPPORTED_REFERENCES`) |
| Generic evidence management | `runtime/evidence.py`, `runtime/evidence_assessment.py`, `runtime/state.py`, `runtime/identity.py` | Evidence identity, duplicates, conflicts, bitemporal state, identity resolution | Evidence kinds and state bases are tables keyed by source type and contract |
| Configurable within supported semantics | `runtime/validator.py`, `runtime/binding.py` | Health observation bindings validated against scope and skeleton | One event contract (`status_transition`) |
| Configurable within supported semantics | `runtime/invocation.py` | Interaction observation bindings and identity mappings | One event contract (`interaction_observation`); relevance only via the anchor |
| Configurable within supported semantics | `feedback/config.py` | Feedback configuration, semantic rules (candidate relationship, evidence requirements, alternative patterns), proposal policy | Feedback type `corrective`, operation `add_relationship` |
| Generic within supported semantics | `feedback/eligibility.py`, `feedback/proposals.py`, `feedback/proposal_validation.py`, `feedback/review.py` | Eligibility, generation, validation, review: driven by rule and policy | Relationship-addition proposals only |
| Generic within supported semantics | `feedback/application.py`, `archimate/model_update.py` | Revalidated, verified addition of one relationship to a native model | Adding a relationship is the only operation |
| Purpose-specific interpreter | `interpreters/service_health.py` | Potential exposure of directly served processes | ApplicationService anchor, ServingRelationship, BusinessProcess targets and the `health_status` attribute are constants; it reads the graph directly rather than the profile's declared `required_ea_relationships` |
| Purpose-specific interpreter | `interpreters/dependency_conformance.py` | Observed interaction vs direct relationship in scope and complete model | Generic over the semantic rule's candidate relationship and patterns, but limited to two identity roles and direct relationships plus predefined paths |
| Purpose-specific specification | `purpose_profiles/service_exposure.yml`, `.feedback.yml`, `semantic_rules/*.yml`, `proposal_policies/*.yml`, `traversal-rules.yml` | What the purpose needs and may conclude | – |
| Organisation-specific input | `ArchiSurance.archimate`, `bindings/*.yml` (identity mappings), `synthetic-logs/*.jsonl` | The EA model, runtime identities, observations | – |
| Scenario-specific orchestration | `experiments/*.py`, `run_*_experiment.py`, `evaluation/*` | Conditions, controls, comparisons, evaluation | `experiments/conditions.py` fixes the `health_status` attribute and calls the health interpreter directly |

There is no interpreter registry. The skeleton names its interpreter
(`behavior.interpreter: service_health`), but the orchestration calls the
service health interpreter directly instead of dispatching on that name.

## 2. What a change would require

| Change | Configuration only | New implementation |
|---|---|---|
| Another architectural anchor (ApplicationService) | New binding (identity mapping) and observations. **Demonstrated** for Customer Administration. | None |
| Same purpose, another organisation | New EA model, traversal rules if its modelling conventions differ, bindings, observations, semantic-rule patterns for its conventions | None expected for Archi models whose scope uses the four supported element types; otherwise extend `ELEMENT_CLASSES`. **Not evaluated.** |
| Another DTO purpose | New purpose profile, traversal rules, bindings | A new interpreter; an interpreter dispatch step; probably new event contracts and evidence kinds; profile references beyond `anchor` if the purpose needs other roles |
| Another observation type | Binding | New event contract in `EVENT_CONTRACTS`/`INVOCATION_CONTRACTS`, evidence kind, and state basis or interpretation path |
| Another semantic rule (same observation type, other relationship) | Semantic rule YAML; policy entry if proposals should follow | Possibly none for another direct relationship between two roles; alternative paths beyond the supported step syntax need implementation |
| Another feedback operation (e.g. deletion, element creation) | – | New feedback types/operations in `feedback/config.py`, generation, validation checks, model update and verification. Deliberately out of scope. |

## 3. Configuration variation evidenced by execution

| Variation | Evidence | Observed effect |
|---|---|---|
| Traversal rules | exp-02 scoping control (scenario A3) | Restricted rules select 4 elements / 3 relationships and add a `missing_ea_context` gap; the same evidence becomes `outside_selected_scope` |
| Architectural knowledge | exp-01, exp-04 (A2, A4) | Removing and restoring one relationship removes and restores Investigate in scope, skeleton and findings |
| Semantic rule, binding, policy | exp-03 I2/I3, exp-04 controls (D8, E7) | Changed configuration is detected by fingerprint and makes proposals stale |
| Identity mappings | negative-control binding (exp-02/exp-03 G), additional-anchor binding | Different mappings resolve, leave unresolved or make ambiguous the same operational identities; a second service identity is bound to a different anchor |
| Mechanism reuse across conditions | every experiment | The same unchanged pipeline runs on reference, incomplete, restricted, fixture and corrected models |

Architectural model variation alone is not evidence of cross-purpose reuse.

## 4. Additional-anchor demonstration (same purpose)

- **Selection:** criteria fixed in advance (`evaluation/additional-anchor.yml`).
  No ApplicationService satisfied all five; criterion C5 was relaxed explicitly.
  Customer Administration (id-46904) won the tie-break against Policy
  Administration Services (1 vs 2 elements shared with the Claims
  Administration scope).
- **Unchanged:** construction engine, purpose profile, traversal rules,
  binding validator, state model, service health interpreter (fingerprints in
  the result file).
- **Changed:** anchor id, one binding
  (`bindings/service-monitor-customer-administration.yml`) and one synthetic
  log (degradation, recovery, one Claims Administration event).
- **Result:** 13/13 expected outcomes. Scope of 6 elements and 5 relationships
  (General CRM System realizes; Underwrite Risk and Capture Information served;
  parents Issue New Policy and Handle Claim). Both processes potentially exposed
  at 11:01; findings historical after recovery at 11:31. The foreign Claims
  Administration event is rejected.
- **Limitations:** same purpose, organisation and observation type; scope seen
  during selection; no invocation evidence or feedback for this anchor.

This is anchor-level reuse, not a second-purpose evaluation.

## 5. Cross-purpose extensibility (architectural assessment, not demonstrated)

Example: **business process performance monitoring** (e.g. cycle time of
Handle Claim and its sub-processes).

- **Unchanged:** traversal engine and rule format; scope file; skeleton
  constructor; evidence store, conflict assessment and bitemporal state; identity
  resolution; fingerprinting and provenance; feedback eligibility, validation,
  review and application (if the feedback remains a supported relationship
  addition).
- **New specifications:** a purpose profile anchored on a BusinessProcess with
  operational types such as process instances and attributes such as duration;
  traversal rules following composition and triggering; bindings for a process
  mining or workflow source.
- **New runtime mechanisms:** an event contract for process execution events
  (start/end, case id); evidence aggregation over instances (durations), which
  the current state model (last transition wins) does not provide; a new
  evidence kind.
- **New interpreter:** performance interpretation (e.g. threshold or trend over
  instances) and an interpreter dispatch step.
- **Interfaces:** the profile format can express the anchor type, operational
  types and attribute schemas, but references other than `anchor` and
  aggregated or numeric attributes are not supported; the scope loader would
  need further element types (e.g. BusinessEvent for triggers).

Assessment: the construction and evidence management layers appear reusable,
but a second purpose needs new interpreter, contract and aggregation code. The
current interfaces are probably adequate for construction and inadequate for
interpretation without extension.

## 6. Recommendation

A separate second-purpose demonstration is warranted **before claiming
cross-purpose generality** in the paper. Without it, REQ5 should be reported as
partially demonstrated: configuration-driven reuse within one purpose is shown;
cross-purpose and cross-organisation reuse are not. If the paper only claims
same-purpose configurability with an architectural argument for extensibility,
the current evidence is sufficient for that narrower claim.
