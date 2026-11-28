# dto-construction-from-ea

Builds a DTO skeleton from an ArchiMate model in two steps:

1. **Select a scope**: starting from one element, follow the links allowed by
   [traversal-rules.yml](traversal-rules.yml) and write the selected subgraph to
   `output/selected-scope.json`.
2. **Construct the DTO skeleton**: apply a purpose profile from
   [purpose_profiles/](purpose_profiles/) to that scope and write
   `output/dto-skeleton.json`.

## Setup

```sh
uv sync
```

Run all commands below from the repository root.

## 1. Select the scope

Preview what the traversal rules select, without writing a file:

```sh
uv run python find_connected_nodes.py ArchiSurance.archimate --traversal-rule
```

Write the selected scope to `output/selected-scope.json`:

```sh
uv run python find_connected_nodes.py ArchiSurance.archimate --traversal-rule --json
```

The start element and purpose come from `start_element` and `purpose` in
`traversal-rules.yml`. Other options:

```sh
# Use a different rules file
uv run python find_connected_nodes.py ArchiSurance.archimate --traversal-rule my-rules.yml --json

# Start from an element by name instead of the rules file's start_element
uv run python find_connected_nodes.py ArchiSurance.archimate --traversal-rule --name "Claims Administration"

# Without rules: follow every link, 1 level deep (--depth N, 0 = no limit)
uv run python find_connected_nodes.py ArchiSurance.archimate --depth 2
```

Inspect a selected scope as it is loaded into the EA classes:

```sh
uv run python -m selection.scope_file                     # output/selected-scope.json
uv run python -m selection.scope_file path/to/scope.json
```

## 2. Construct the DTO skeleton

Using the default purpose profile (`purpose_profiles/service_exposure.yml`) and
`output/selected-scope.json`, write `output/dto-skeleton.json`:

```sh
uv run python construct_dto.py
```

The anchor defaults to the scope's start element, and the construction ID to
the profile ID. Everything can be set explicitly:

```sh
uv run python construct_dto.py \
    --profile purpose_profiles/service_exposure.yml \
    --scope output/selected-scope.json \
    --anchor id-46909 \
    --construction-id q2-service-exposure \
    --output output/dto-skeleton.json
```

The command prints the information gaps it found, for example missing runtime
bindings or EA context that the selection did not include.

## 3. Ingest runtime events as evidence

Using the binding `bindings/service-monitor.yml`, validate the events in
`synthetic-logs/service-health.jsonl` against `output/selected-scope.json` and
`output/dto-skeleton.json`, and print the resulting service instances and
evidence records:

```sh
uv run python ingest_events.py
uv run python ingest_events.py path/to/events.jsonl --binding bindings/service-monitor.yml \
    --scope output/selected-scope.json --skeleton output/dto-skeleton.json
```

The binding is checked first: its review status, that its EA target is in the
scope, has the purpose profile's anchor type and is the skeleton's anchor, and
that its event contract and allowed values fit the skeleton. Each event is then
checked against the binding (source, identity, allowed value, required fields
and timezone-aware times) before anything is created; invalid bindings or
events produce an explicit error. To only check which events are eligible,
without creating service instances or evidence:

```sh
uv run python ingest_events.py --validate-only
```

Events with the same verified identity share one service instance. Evidence
is deduplicated by source and event ID: a repeated event is ignored, and a
different payload under the same key is reported as a conflict.

The run writes `output/evidence.json` (use `--output` to change it) with the
service instances, evidence records, state assertions, conflicts and rejected
events.

## 4. Query the state history

Each new evidence record adds a state assertion: what the DTO asserts under
the source's event contract, when it took effect (`effective_at`) and when it
became known (`known_since`). Assertions are kept, never overwritten, so state
can be reconstructed at a valid time as it was known at a known time:

```sh
uv run python query_state.py --valid-at 2026-10-30T11:20:00Z --known-at 2026-10-30T11:40:00Z
```

`--known-at` defaults to `--valid-at`. The result cites the assertion and
evidence behind the value, its coverage (`covered`, `before_first_observation`
or `nothing_known`), and how long the source has been silent; with
`--max-silence SECONDS` it also says whether that makes the state stale.

Two assertions for the same service and attribute, effective at the same time
but with different values, are a contradiction. `ingest_events.py` lists them
under `state_contradictions` in its output, and a query whose value has a
known contradiction lists the competing assertions in `contradicted_by`.

## 5. Interpret service health

The service health interpreter ([interpreters/service_health.py](interpreters/service_health.py))
reads each `health_status` assertion against the selected scope. When the
value is one the skeleton's `behavior.on_state` triggers on (`degraded`,
`unavailable`), every BusinessProcess the anchor ApplicationService serves
directly (outgoing ServingRelationship) gets a `potentially_exposed` finding
citing the assertion, its evidence and the relationship. Actual disruption is
always `unknown`. A contradicted assertion yields one `unresolved` record
instead, since neither value is authoritative.

Using `output/evidence.json`, `output/selected-scope.json` and
`output/dto-skeleton.json`, write `output/interpretations.json`:

```sh
uv run python interpret.py
```

All inputs and the output can be set explicitly:

```sh
uv run python interpret.py \
    --input output/evidence.json \
    --scope output/selected-scope.json \
    --skeleton output/dto-skeleton.json \
    --output output/interpretations.json
```

`--as-of` (default: the latest `known_since` in the input) limits the
interpretation to assertions known and effective by then. Findings are never
dropped after a recovery: each is marked `current` if its assertion is
effective at the latest effective time, or `historical` otherwise, with the
next assertion in `superseded_by` when there is exactly one. `current` only
says when a record applies: a contradiction at the latest time gives a
`current` but `unresolved` record. The status holds at `as_of` only, so each
record carries it, along with the interpreter and its version; the output file
also names the purpose profile and its version. For
example, with the recovery test log, the findings are current at 11:10 and
historical at 11:20:

```sh
uv run python ingest_events.py synthetic-logs/test-03-degradation-recovery.jsonl \
    --output output/test-03-degradation-recovery-evidence.json
uv run python interpret.py --input output/test-03-degradation-recovery-evidence.json \
    --as-of 2026-10-30T11:10:00Z --output output/test-03-degradation-recovery-interpretations.json
uv run python interpret.py --input output/test-03-degradation-recovery-evidence.json \
    --as-of 2026-10-30T11:20:00Z --output output/test-03-degradation-recovery-interpretations.json
```

### Interpreting all synthetic test logs

Each test log in [synthetic-logs/](synthetic-logs/) is first ingested into its
own evidence file, then interpreted into `output/interpreter/`:

```sh
# Ingest each test log into its evidence file
uv run python ingest_events.py synthetic-logs/test-01-single-degradation.jsonl --output output/test-01-single-degradation-evidence.json
uv run python ingest_events.py synthetic-logs/test-02-repeated-degradation.jsonl --output output/test-02-repeated-degradation-evidence.json
uv run python ingest_events.py synthetic-logs/test-03-degradation-recovery.jsonl --output output/test-03-degradation-recovery-evidence.json
uv run python ingest_events.py synthetic-logs/test-04-conflicting-status.jsonl --output output/test-04-conflicting-status-evidence.json
uv run python ingest_events.py synthetic-logs/test-05-duplicate-event-ids.jsonl --output output/test-05.json

# Interpret each evidence file
mkdir -p output/interpreter
uv run python interpret.py --input output/test-01-single-degradation-evidence.json --output output/interpreter/test-01-single-degradation.json
uv run python interpret.py --input output/test-02-repeated-degradation-evidence.json --output output/interpreter/test-02-repeated-degradation.json
uv run python interpret.py --input output/test-03-degradation-recovery-evidence.json --output output/interpreter/test-03-degradation-recovery.json
uv run python interpret.py --input output/test-04-conflicting-status-evidence.json --output output/interpreter/test-04-conflicting-status.json
uv run python interpret.py --input output/test-05.json --output output/interpreter/test-05-duplicate-event-ids.json
```

Without `--as-of`, each is interpreted as of the last time one of its events
became known, so the expected results are:

| Test | Interpretation |
|---|---|
| test-01 single degradation | 3 `current` findings: Investigate, Validate, Notify Additional Stakeholders |
| test-02 repeated degradation | 6 `current` findings, 3 per degraded report |
| test-03 degradation and recovery | 3 `historical` findings, superseded by the recovery (`current` with `--as-of 2026-10-30T11:10:00Z`) |
| test-04 conflicting status | 1 `current`, `unresolved` record citing both events |
| test-05 duplicate event IDs | 3 `current` findings; the duplicate event was ignored at ingestion |

## 6. Controlled architectural discrepancy experiment

To study how incomplete EA knowledge affects the DTO (Activity 4b), an
experiment removes one existing relationship from a generated copy of the
ArchiSurance model. It then runs the unchanged pipeline (steps 1–5) on the
original model (the reference condition) and on the copy (the experimental
condition), with the same purpose profile, anchor, binding, events and
interpretation time:

```sh
uv run python run_experiment.py
uv run python run_experiment.py experiments/exp-01-removed-serving-relationship.yml \
    --output-dir output/experiments/exp-01-removed-serving-relationship
```

The experiment is specified in
[experiments/exp-01-removed-serving-relationship.yml](experiments/exp-01-removed-serving-relationship.yml).
It removes the ServingRelationship `id-46934` from Claims Administration
(`id-46909`) to Investigate (`id-46627`), the only relationship that serves
Investigate. The specification pins the original model's sha256, and its
`expected_outcomes` were written in advance from the traversal rules and the
interpreter. Its `ground_truth` section (the removed relationship) is
evaluation metadata only. It must never be an input to discrepancy detection.

[experiments/model_variant.py](experiments/model_variant.py) makes the
experimental model by editing the file text. It removes the relationship, the
diagram connections that show it, and their IDs in `targetConnections`, so all
other bytes stay the same. It then checks the result against the same removal
applied to the parsed XML. A relationship that another relationship refers to
is refused, not removed together with its dependants. `ArchiSurance.archimate`
itself is never modified.

The run writes to `output/experiments/<experiment id>/`:

| File | Content |
|---|---|
| `experiment-manifest.json` | experiment ID, both models with sha256, purpose profile and version, anchor, inputs, ground truth, expected outcomes |
| `experimental-ea-model.archimate` | the generated experimental model (opens in Archi) |
| `{reference,experimental}-selected-scope.json` | purpose-specific architectural subset |
| `{reference,experimental}-dto-skeleton.json` | DTO skeleton |
| `{reference,experimental}-evidence.json` | service instance, evidence, state assertions, state at `as_of` |
| `{reference,experimental}-interpretations.json` | service exposure interpretations |
| `baseline-comparison.json` | differences between the conditions, and each expected outcome checked |

The comparison is computed from the two conditions' outputs alone. Only its
`evaluation` section uses the manifest. For exp-01, Claims Administration is
`degraded` in both conditions. The experimental scope loses Investigate and
two relationships: `id-46934` and the composition Handle Claim → Investigate
(`id-46626`), which was selected only from Investigate. Handle Claim stays,
because it is still reached from Validate and Notify Additional Stakeholders.
The `potentially_exposed` finding for Investigate is
`no_longer_established`, and the findings for Validate and Notify Additional
Stakeholders are unchanged. "No longer established" means the DTO has no
architectural basis for the finding. It does not mean Investigate is not
exposed: the interpreter has no "not exposed" outcome.

## 7. Dependency conformance: discrepancies from operational evidence

Checkpoint 1 showed that a missing relationship in the EA silently removes a
finding from the DTO. The DTO cannot notice this on its own: its information
gaps (identity binding, observation source, event semantics) are
requirements of the purpose profile, not a check of whether the EA model is
complete, and they stay the same. A DTO can be correctly built and still
rest on incomplete architectural knowledge.

The `dependency_conformance` interpreter (Activity 4b) uses operational
evidence to examine the EA. It compares observed interactions with the
architecture and reports possible discrepancies as traceable findings. It
never changes the EA model, the selected scope or the DTO skeleton, and it
never proposes a change.

### Three boundaries

| Boundary | What it contains | Where it is set |
|---|---|---|
| Architectural scope | Elements and relationships selected in Activity 1 and built into the skeleton in Activity 2 | traversal rules, `*-selected-scope.json`, `*-dto-skeleton.json` (unchanged) |
| Operational observation scope | Observations the DTO accepts for its purpose | the observation binding ([bindings/process-tracing.yml](bindings/process-tracing.yml)) and the `relevance` setting of the feedback configuration |
| Architectural resolution context | Architectural knowledge consulted when interpreting an observation, per identity role | `identity_resolution` in [purpose_profiles/service_exposure.feedback.yml](purpose_profiles/service_exposure.feedback.yml), and the complete model loaded by `load_resolution_context` |

The feedback configuration is a separate file attached to `service_exposure`
v1.1, so neither the profile nor any skeleton built from it changes. In it,
the `service` role is resolved in the `selected_scope`, and it must map to
the DTO anchor. The `process` role is resolved in the
`originating_ea_model`, the complete model the DTO was built from. That
model is loaded only after its model ID and sha256 have been checked against
the selected scope and the skeleton. A DTO built from one model version is
therefore never compared with another. The complete model is read only to
resolve identities and to look up relationships. Nothing from it is added to
the selected scope.

### Evidence, state and interpretation

| | Created from | Example |
|---|---|---|
| Evidence | a validated event | `service-monitor:evt-001` (health), `synthetic-process-tracing:invocation-001` (invocation) |
| State assertion | health evidence, under the `status_transition` contract | `ServiceInstance.health_status = degraded` |
| Interpretation | state assertions or evidence, read against the EA | `potentially_exposed` (service health), `potential_missing_relationship` (dependency conformance) |

A `service_invocation` records an interaction observed at one point in time.
It does not create a state assertion or a service instance, and it does not
create an entity for the process. It is checked and registered by
[runtime/invocation.py](runtime/invocation.py), which reuses the existing
`EvidenceStore` (deduplication by source and event ID, with conflicts flagged)
and `parse_timestamp` (ISO 8601 times with a timezone). Records use the same
evidence ID format, `<source>:<event_id>`, keep the raw event for provenance,
and are labelled `synthetic_` because the mappings are only reviewed for
synthetic tests. An invocation event is rejected by the health binding, and
health events are rejected by the invocation binding.

An event ([synthetic-logs/service-invocation.jsonl](synthetic-logs/service-invocation.jsonl)):

```json
{"event_id": "invocation-001", "event_type": "service_invocation", "source_id": "synthetic-process-tracing",
 "process_execution_id": "investigate-execution-001", "process_definition_key": "investigate",
 "service_instance_id": "claims-admin-prod",
 "event_time": "2026-10-30T10:00:00Z", "ingestion_time": "2026-10-30T10:00:05Z"}
```

It contains no information about relationships. An event is **rejected** and
not registered in these cases:

- `invalid`: a required field is missing, the source is not the bound one,
  `event_type` is not `service_invocation`, or a time is missing its
  timezone.
- `not_relevant`: the service identity is not mapped to the DTO anchor.
  This also applies when it is mapped to another application service.

The process identity is not checked against the selected scope. That is the
part of the observation that may lie outside the scope.

### Identity resolution

Identity mappings in the binding link an operational identity to an EA
element by its stable ID, for example `investigate → id-46627`. They say
nothing about relationships. [runtime/identity.py](runtime/identity.py)
returns one of these results:

- `resolved`: exactly one mapped element is present in the resolution context.
- `unresolved`: there is no mapping, or the mapped element is not in the
  context.
- `ambiguous`: the identity is mapped to more than one element.

Element names are never used for matching.

### Semantic rule

[semantic_rules/service-invocation-to-serving.yml](semantic_rules/service-invocation-to-serving.yml)
(`service-invocation-to-serving` v1.0) defines the following:

- Observation type: `service_invocation`.
- Required identities: `service`, an ApplicationService, and `process`, a
  BusinessProcess.
- Candidate relationship: a `ServingRelationship` from service to process.
  Only this direction counts. A Serving relationship in the opposite
  direction is reported but does not match.
- Evidence requirements: `process_execution_id` must be present, and there
  must be at least one distinct process execution. A single valid
  observation is enough to raise a discrepancy for investigation. It is
  never enough to establish a durable dependency. No numerical confidence is
  computed.
- Alternative patterns: either a component that realizes the service serves
  the process, or the service serves a parent process that is composed of
  the observed process. These patterns are checked in the scope and in the
  complete model and reported. They do not change the classification.
- Limitations: an invocation does not establish architectural necessity, it
  may be exceptional, the interaction may be represented in other ways, and
  semantic review is needed before any change is made.

The interpreter checks only direct relationships and these two patterns. It
does not implement ArchiMate relationship derivation. If no direct Serving
relationship exists, that does not mean the dependency is absent from every
possible architectural representation.

### Classifications

| Classification | Meaning | Relationship conclusion |
|---|---|---|
| `documented_dependency` | the candidate relationship is in the selected scope | none needed |
| `outside_selected_scope` | the relationship is in the complete model but not in the selected scope; this is about scoping, not necessarily a modelling error | none: no missing relationship |
| `potential_missing_relationship` | both identities resolve, the evidence meets the rule, and the relationship is not in the complete model | a candidate discrepancy for investigation, not a conclusion that the model is wrong |
| `unresolved_identity` / `ambiguous_identity` | an identity cannot be resolved unambiguously | none |
| `insufficient_evidence` | the accepted evidence does not meet the rule's requirements | none |
| `unsupported_relationship_pattern` | no rule applies, or the elements have the wrong types | none |

The interpreter produces one interpretation per subject. The subject is the
resolved service and process, or the operational identities when they do
not resolve. Each interpretation lists all of its evidence IDs, so duplicate
observations do not produce duplicate findings. Each interpretation records
the following:

- Classification, and the interpreter and its version.
- Purpose profile, construction ID and feedback configuration.
- Model ID and sha256 of the originating model.
- Semantic rule.
- Operational identities and how they were resolved, including candidates
  and mapping IDs.
- Architectural subjects and whether they are in the scope.
- Relationship IDs found in the scope and in the model.
- Supporting and insufficient evidence, and process executions.
- Observation times.
- Rationale, limitations and unresolved conditions.

Interpretations are separate from service exposure findings. The service
health interpreter is unchanged and never reads invocation evidence.

### Run it

On one DTO, using the defaults: `output/selected-scope.json`,
`output/dto-skeleton-v1.1.json` and `ArchiSurance.archimate`. The default
skeleton is the v1.1 file because `output/dto-skeleton.json` was built with
profile v1.0, and the feedback configuration refuses it.

```sh
uv run python detect_discrepancies.py
uv run python detect_discrepancies.py synthetic-logs/service-invocation.jsonl \
    --binding bindings/process-tracing.yml \
    --feedback purpose_profiles/service_exposure.feedback.yml \
    --scope output/selected-scope.json --skeleton output/dto-skeleton-v1.1.json \
    --model ArchiSurance.archimate --as-of 2026-10-30T11:01:00Z
```

The controlled experiment is
[experiments/exp-02-dependency-conformance.yml](experiments/exp-02-dependency-conformance.yml).
It needs the exp-01 experimental model, so run `run_experiment.py` first if
that model is missing:

```sh
uv run python run_experiment.py            # Checkpoint 1, unchanged
uv run python run_feedback_experiment.py   # Checkpoint 2
```

The same three observations are used in every condition. `invocation-001`
and `invocation-002` are two executions of Investigate; `invocation-003` is
an execution of Validate.

| Condition | EA model | Traversal rules | Investigate → Claims Administration | Validate (control) |
|---|---|---|---|---|
| `reference` | ArchiSurance | `traversal-rules.yml` | `documented_dependency` (id-46934 in subset and EA) | `documented_dependency` |
| `experimental` | exp-01 model without id-46934 | `traversal-rules.yml` | `potential_missing_relationship` (in neither) | `documented_dependency` |
| `scoping-control` | ArchiSurance (unchanged) | [experiments/traversal-rules-scoping-control.yml](experiments/traversal-rules-scoping-control.yml) | `outside_selected_scope` (id-46934 in EA only) | `outside_selected_scope` |

The scoping control uses the standard rules without TR2
(ApplicationService → served BusinessProcess). TR3 is also left out, because
it only applies to processes that TR2 selects. The resulting scope is
Claims Administration, its realizing component and the two business
functions that component serves. Every one of these elements exists in
ArchiSurance, and the model itself is not changed. This scope is
deliberately inadequate for service exposure, and the skeleton reports this
as a `missing_ea_context` information gap. The result shows that the two
mechanisms are different: the information gap reports missing context in
the scope, while dependency conformance distinguishes context that is
missing from the scope from context that is missing from the EA.

Negative controls are run under the experimental condition, using
[bindings/process-tracing-negative-controls.yml](bindings/process-tracing-negative-controls.yml)
and
[synthetic-logs/service-invocation-negative-controls.jsonl](synthetic-logs/service-invocation-negative-controls.jsonl).

Rejected events:

- 4 are `invalid`: missing service identity, a time without a timezone, an
  unbound source, and the wrong event type.
- 2 are `not_relevant`: another mapped service, and an unmapped service.

Accepted events:

- One exact duplicate and one conflicting payload; each is registered only
  once.
- Investigate without `process_execution_id`, giving `insufficient_evidence`.
- An unmapped process and a mapping to a missing element, each giving
  `unresolved_identity`.
- An ambiguous process key, giving `ambiguous_identity`.
- A key mapped to a BusinessFunction, giving
  `unsupported_relationship_pattern`.

None of the negative controls produces `potential_missing_relationship`.

The run writes the following to
`output/experiments/exp-02-dependency-conformance/`:

| File | Content |
|---|---|
| `experiment-manifest.json` | conditions with model and rule fingerprints, input fingerprints, ground truth, expected outcomes |
| `invocation-bindings.json` | the observation bindings and identity mappings used |
| `<condition>-{selected-scope,dto-skeleton,evidence,interpretations}.json` | the Checkpoint 1 pipeline per condition, unchanged |
| `<condition>-invocation-evidence.json` | accepted, registration outcomes (created/duplicate/conflict), rejected (`invalid`/`not_relevant`) |
| `<condition>-dependency-interpretations.json` | dependency conformance interpretations |
| `negative-controls-*.json` | the same for the negative controls |
| `discrepancy-comparison.json` | per subject, each condition's classification; service exposure, information gaps, and sha256 before and after detection of model, scope, skeleton and health outputs |
| `discrepancy-evaluation.json` | each expected outcome checked |

The conditions are run from a specification that has no `ground_truth` and
no `expected_outcomes`. The removed relationship is never an input to the
detector. Only `evaluate_feedback` reads the expected outcomes.

### Responsibilities of Activities 3 and 4

- **Activity 3 (operationalisation)** now also defines an operational
  observation scope for feedback evidence. It accepts invocations whose
  service maps to the anchor, even when the process lies outside the DTO
  skeleton. It does not instantiate the process and does not extend the
  skeleton.
- **Activity 4 (interpretation and feedback)** may now consult the complete
  originating model, but only as a resolution context. The model version
  must match the DTO's, and the access is read-only. The output is a
  discrepancy interpretation. Deciding whether and how the EA should change
  is left to later checkpoints.

All of the evidence is synthetic and was built for this controlled
experiment. It is not organisational data. The results show that the
mechanism can tell the three situations apart. They do not show that any
real EA model is complete, and they do not show that an observed invocation
proves a Serving relationship.

## Purpose profiles

A purpose profile states what the skeleton needs: the anchor's ArchiMate type,
the operational types and attribute schemas, the bindings, and the interpreter
configuration. To check that a profile is valid and see what it contains:

```sh
uv run python -c "from construction.profile import load_profile; print(load_profile('purpose_profiles/service_exposure.yml'))"
```

## Tests

```sh
uv run pytest
```

The tests for dependency conformance are in
`tests/test_invocation_evidence.py`, `tests/test_identity_resolution.py`,
`tests/test_dependency_conformance.py` and `tests/test_feedback_experiment.py`.
The last of these reruns exp-02 into a temporary directory and checks the
result against the committed outputs.


uv run python ingest_events.py synthetic-logs/test-05-duplicate-event-ids.jsonl --output output/test-05.json
