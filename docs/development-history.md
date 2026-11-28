> **Historical document.** This is the development README of the research
> prototype, as it stood at commit `cc740d2` (Checkpoint 6C, the completed
> research baseline). The original is `cc740d2:README.md`
> (sha256 `a18a7adbd8c27c7acc9bec68a9f6e136174d55dd0c27348d62bd90470393f15c`;
> retrieve it with `git show cc740d2:README.md`). That hash is the one recorded
> for `README.md` in
> [`output/evaluation-cross-purpose/evaluation-manifest.json`](../output/evaluation-cross-purpose/evaluation-manifest.json).
>
> The only changes in this copy are this note and relative links rewritten
> to point from `docs/` to the repository root (34 links). The content is
> otherwise unchanged. It uses the chronological development vocabulary
> (Checkpoints 1–6C, WP2, Activity 4b, REQ1–REQ5). For the manuscript's
> terminology and the paper-to-artefact mapping, see [`../README.md`](../README.md)
> and [`../ARTIFACT.md`](../ARTIFACT.md).
>
> Some commands below use default output paths under `output/`, which hold
> committed records and test fixtures. To avoid overwriting them, follow the
> scratch-directory instructions in [`../README.md`](../README.md).

# dto-construction-from-ea

Builds a DTO skeleton from an ArchiMate model in two steps:

1. **Select a scope**: starting from one element, follow the links allowed by
   [traversal-rules.yml](../traversal-rules.yml) and write the selected subgraph to
   `output/selected-scope.json`.
2. **Construct the DTO skeleton**: apply a purpose profile from
   [purpose_profiles/](../purpose_profiles/) to that scope and write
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

The service health interpreter ([interpreters/service_health.py](../interpreters/service_health.py))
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

Each test log in [synthetic-logs/](../synthetic-logs/) is first ingested into its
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
[experiments/exp-01-removed-serving-relationship.yml](../experiments/exp-01-removed-serving-relationship.yml).
It removes the ServingRelationship `id-46934` from Claims Administration
(`id-46909`) to Investigate (`id-46627`), the only relationship that serves
Investigate. The specification pins the original model's sha256, and its
`expected_outcomes` were written in advance from the traversal rules and the
interpreter. Its `ground_truth` section (the removed relationship) is
evaluation metadata only. It must never be an input to discrepancy detection.

[experiments/model_variant.py](../experiments/model_variant.py) makes the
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
| Operational observation scope | Observations the DTO accepts for its purpose | the observation binding ([bindings/process-tracing.yml](../bindings/process-tracing.yml)) and the `relevance` setting of the feedback configuration |
| Architectural resolution context | Architectural knowledge consulted when interpreting an observation, per identity role | `identity_resolution` in [purpose_profiles/service_exposure.feedback.yml](../purpose_profiles/service_exposure.feedback.yml), and the complete model loaded by `load_resolution_context` |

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
[runtime/invocation.py](../runtime/invocation.py), which reuses the existing
`EvidenceStore` (deduplication by source and event ID, with conflicts flagged)
and `parse_timestamp` (ISO 8601 times with a timezone). Records use the same
evidence ID format, `<source>:<event_id>`, keep the raw event for provenance,
and are labelled `synthetic_` because the mappings are only reviewed for
synthetic tests. An invocation event is rejected by the health binding, and
health events are rejected by the invocation binding.

An event ([synthetic-logs/service-invocation.jsonl](../synthetic-logs/service-invocation.jsonl)):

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
nothing about relationships. [runtime/identity.py](../runtime/identity.py)
returns one of these results:

- `resolved`: exactly one mapped element is present in the resolution context.
- `unresolved`: there is no mapping, or the mapped element is not in the
  context.
- `ambiguous`: the identity is mapped to more than one element.

Element names are never used for matching.

### Semantic rule

[semantic_rules/service-invocation-to-serving.yml](../semantic_rules/service-invocation-to-serving.yml)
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
- Since Checkpoint 3 (interpreter v1.1): `subject_id`, `interpretation_id`,
  `analytical_context` and `evidence_assessment` (see section 8).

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
[experiments/exp-02-dependency-conformance.yml](../experiments/exp-02-dependency-conformance.yml).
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
| `scoping-control` | ArchiSurance (unchanged) | [experiments/traversal-rules-scoping-control.yml](../experiments/traversal-rules-scoping-control.yml) | `outside_selected_scope` (id-46934 in EA only) | `outside_selected_scope` |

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
[bindings/process-tracing-negative-controls.yml](../bindings/process-tracing-negative-controls.yml)
and
[synthetic-logs/service-invocation-negative-controls.jsonl](../synthetic-logs/service-invocation-negative-controls.jsonl).

Rejected events:

- 4 are `invalid`: missing service identity, a time without a timezone, an
  unbound source, and the wrong event type.
- 2 are `not_relevant`: another mapped service, and an unmapped service.

Accepted events:

- One exact duplicate and one conflicting payload; each is registered only
  once. Since Checkpoint 3 the interpreter reads both distinct payloads of
  `nc-validate` and reports the identity as disputed. Its classification is
  unchanged.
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
  discrepancy interpretation. Deciding whether a discrepancy justifies a
  candidate change is Checkpoint 3 (section 8). Applying a change is left to
  later checkpoints.

All of the evidence is synthetic and was built for this controlled
experiment. It is not organisational data. The results show that the
mechanism can tell the three situations apart. They do not show that any
real EA model is complete, and they do not show that an observed invocation
proves a Serving relationship.

## 8. Corrective architectural change proposals (Checkpoint 3)

A discrepancy interpretation says what the evidence and the architecture
show. It does not say that the EA model should change. Checkpoint 3 adds
three separate steps after interpretation. Each step can stop the chain,
and none of them modifies the EA model, the selected scope or the DTO
skeleton:

```
operational observation → evidence validation and registration (runtime/invocation.py)
  → conflict-aware evidence assessment (runtime/evidence_assessment.py)
  → identity resolution → semantic rule → discrepancy interpretation (interpreters/dependency_conformance.py)
  → alternative-pattern assessment → proposal eligibility assessment (feedback/eligibility.py)
  → architectural change proposal (feedback/proposals.py)
  → proposal validation (feedback/proposal_validation.py)
```

The final output is a **candidate** change, validated within the supported
constraints and pending practitioner review. Nothing is applied.

### Why a discrepancy does not justify a change on its own

A `potential_missing_relationship` may rest on evidence that the source
itself contradicts. The interaction may already be represented in another
way, or the analytical context may have changed since the interpretation
was made. A proposal is therefore generated only after an explicit
eligibility assessment. A valid proposal is still only a candidate:
semantic appropriateness and approval are left to the practitioner.

These policies are conservative design decisions for this prototype. They
are not empirically established architectural rules.

### Conflict-aware evidence assessment

`EvidenceStore` keeps the first payload it receives for an evidence
identity (source, event ID) and flags different payloads as conflicts. For
feedback, the first payload must not win. `EvidenceStore.versions()`
returns every distinct payload, and `assess_evidence(records, as_of)`
classifies each identity at `as_of`:

| Evidence condition | Treatment |
|---|---|
| one distinct payload known at `as_of` | `undisputed`; may count towards the semantic rule |
| identical repeats | one payload; no additional support |
| two or more distinct payloads known at `as_of` | `disputed`; never counts; every payload kept with its fingerprint |
| a payload known only after `as_of` | listed under `payloads_known_after_as_of`; not counted |

The result depends only on the set of payloads, not on their arrival order.
A payload is known when its own ingestion time and event time are not later
than `as_of`. A historical assessment therefore does not see conflicts
discovered later, and a later revalidation does. Conflicts are not resolved.

Where the responsibility lies:

- The **interpreter** reads every distinct payload, so each account is
  interpreted for the subject it names. It keeps the Checkpoint 2
  classification as a historical record of what was inferred, and reports
  `evidence_assessment.disputed_evidence_ids` and the competing payload
  fingerprints.
- The **eligibility assessment** removes disputed evidence and checks
  whether the remaining undisputed evidence alone meets the semantic rule.

Limitation: the store does not record its own arrival time, so "known at"
uses the ingestion time each payload reports.

### Interpretation identity and provenance

| Field | Identifies | Changes when |
|---|---|---|
| `id` = `subject_id` (`dependency_conformance:<service>:<process>`) | the architectural concern | the subjects change; stable across conditions for comparison |
| `interpretation_id` (`interpretation:<sha256>`) | one exact analytical record | anything in the record changes: classification, evidence payloads and dispute status, `as_of`, or the analytical context |

`analytical_context` records the interpreter version, the originating model
(model ID and sha256), the selected scope (content fingerprint plus the
traversal rules sha256), the DTO skeleton (content fingerprint), the purpose
profile (sha256), the feedback configuration, the semantic rule and the
observation binding (content fingerprints), and `as_of`.

Canonicalisation (`fingerprint.py`): `content_fingerprint(value)` is the
sha256 of `json.dumps(value, sort_keys=True, separators=(",", ":"),
ensure_ascii=False)` encoded as UTF-8. Parsed configuration is fingerprinted
from its dataclass content (`feedback.config.config_fingerprint`), so YAML
comments and formatting do not matter. Any change of content does matter,
even when the declared version stays the same. In-memory changes count too.
Existing file sha256 values (model, traversal rules, purpose profile) are
reused. No generation timestamp is included anywhere, so equivalent inputs
give the same ids. A fingerprint establishes content identity. It does not
establish correctness. A configuration cannot be reconstructed from its
fingerprint alone, so the experiment manifest also records each input file
with its sha256.

### Proposal eligibility policy

The policy is
[proposal_policies/corrective-relationship-addition.yml](../proposal_policies/corrective-relationship-addition.yml).
It is referenced from the feedback configuration (`corrective_feedback`),
which is now v1.1 because its content changed. The loader refuses
anything the generator does not implement: another feedback type or
operation, counting disputed evidence, or proposals without review.

`assess_eligibility()` checks ten criteria, records each one, and returns
one outcome. When several criteria fail, the outcome is the first failing
one in precedence order. Its `assessment_id` is
`eligibility:<sha256>`.

| # | Criterion | Outcome if not satisfied |
|---|---|---|
| 1 | the record matches its `interpretation_id` | `inconsistent_provenance` |
| 2 | its analytical context equals the current one (model, scope, skeleton, profile, configuration, rule, binding) | `stale_context` |
| 3 | the classification is `potential_missing_relationship` | `not_applicable` (documented / outside scope), `unresolved_identity`, `insufficient_undisputed_evidence`, `unsupported_relationship_pattern` |
| 4 | both identities resolve, with the rule's types | `unresolved_identity` / `unsupported_relationship_pattern` |
| 5 | every supporting payload is available | `inconsistent_provenance` |
| 6 | the service is the DTO anchor, and the evidence was accepted under this binding | `not_applicable` |
| 7 | undisputed, relevant, complete evidence meets the rule (≥ 1 distinct process execution, each counted once) | `insufficient_undisputed_evidence` |
| 8 | the policy supports the relationship addition, and it is the relationship the interpretation assessed | `unsupported_relationship_pattern` |
| 9 | no equivalent direct relationship exists in the complete model | `not_applicable` |
| 10 | none of the rule's alternative patterns is found in the complete model | `semantic_investigation_required` |

Precedence: `stale_context`, `inconsistent_provenance`, `not_applicable`,
`unresolved_identity`, `unsupported_relationship_pattern`,
`insufficient_undisputed_evidence`, `semantic_investigation_required`, then
`eligible`. Every interpretation gets an assessment, so a withheld
discrepancy stays in the results with its reasons. Evidence that is not
counted is listed under `evidence.excluded`, with its kind (`disputed`,
`unavailable`, `not_relevant_to_subjects` or `incomplete_observation`) and
the reason. The threshold of one execution comes from the Checkpoint 2
rule. It establishes eligibility to *propose* a candidate, not the validity
of the relationship. There is no confidence score.

**Alternative patterns.** If a supported alternative pattern is found, the
direct relationship is still reported as `potential_missing_relationship`,
but no proposal is generated. The assessment reports
`alternative_representation_detected`, with the pattern ID and the
relationships and elements on each path. A detected pattern is not claimed
to be equivalent to the candidate relationship.
`no_supported_alternative_detected` does not mean that no other
representation exists.

### Proposal schema and identity

A proposal (`feedback/proposals.py`, schema 1.0) contains:

- Identity: `proposal_id` and `candidate_key`.
- Classification: `feedback_type` (`corrective`) and `operation`
  (`add_relationship`).
- `originating_ea_model` (model ID and sha256).
- `relationship`: type, and source and target with their IDs, types and
  names.
- `support`: subject ID, the exact `interpretation_id`, the
  `eligibility_assessment_id`, the eligible evidence IDs with their payload
  fingerprints, the distinct executions and the excluded evidence.
- `semantic_rule` and `proposal_policy`, each with id, version and
  fingerprint.
- `configuration_provenance`: purpose profile, feedback configuration,
  binding, scope, skeleton and interpreter.
- `alternative_pattern_assessment`, `rationale`, `limitations`.
- Status: `validation` and `review` (`pending`,
  `semantic_review_required: true`).

- `candidate_key` names the modification: operation, type, source, target
  and model sha256.
- `proposal_id` is `proposal:<sha256>` of the content without
  `proposal_id`, `validation` and `review`. Different evidence or
  configuration gives a different `proposal_id` for the same
  `candidate_key`, so a later review decision can cite the exact content it
  reviewed.
- `ProposalRegistry` keeps one active proposal per candidate key and
  reports each addition as `created`, `duplicate` or `revision`.

The generator is generic. It uses no element names or IDs and never sees
the reference model or the ground truth. Only ApplicationService →
BusinessProcess `ServingRelationship` additions are supported.

### Proposal validation

`validate_proposal(proposal, interpretations, assessments, records,
binding, feedback, scope, skeleton, context, as_of)` reassesses a proposal
in the context it is given. It can be run again later. Checkpoint 4 will
call it immediately before an accepted proposal is applied. Its checks:

| Category | Checks |
|---|---|
| architectural | `model_identity`, `model_fingerprint`, `source/target_endpoint_exists`, `relationship_type_supported`, `source/target_type`, `relationship_direction`, `no_equivalent_direct_relationship` |
| evidential | `evidence_references_present`, `evidence_resolvable`, `evidence_undisputed` (at the validation time), `evidence_accepted_under_binding` (each payload is revalidated), `evidence_relevant_to_subjects`, `evidence_meets_rule` |
| interpretation | `interpretation_exists`, `interpretation_intact`, `interpretation_concerns_subjects`, `interpretation_supports_candidate`, `interpretation_context_current` |
| eligibility | `eligibility_exists`, `eligibility_intact`, `eligibility_authorises`, `proposal_consistent_with_eligibility`, `alternative_patterns_not_ignored`, `eligibility_reproducible` (the assessment is run again now) |
| configuration | fingerprints of the purpose profile, feedback configuration, semantic rule, observation binding, selected scope, DTO skeleton and proposal policy |
| integrity | `proposal_record_intact` |

**Status model.** If any failed check marks the proposal wrong in itself,
the status is `invalid`. That covers an inadmissible structure, an
inconsistency with its support, or an altered record. Otherwise, if any
check failed because the context changed, the status is `stale` and the
proposal must be reassessed. That covers a different model or
configuration, a relationship documented since, and evidence that is
missing or disputed since. Only when every check passes is the status
`valid_within_supported_constraints`. The result reports the dimensions
`structural_admissibility`, `evidential_sufficiency` and
`provenance_consistency`. `semantic_appropriateness` is always
`not_assessed: requires practitioner review`, and `practitioner_approval`
is always `pending`. This is not an ArchiMate compliance validator.

### Run the experiment

```sh
uv run python run_experiment.py             # Checkpoint 1 (creates the experimental model)
uv run python run_feedback_experiment.py    # Checkpoint 2
uv run python run_proposal_experiment.py    # Checkpoint 3
```

The specification is
[experiments/exp-03-corrective-proposals.yml](../experiments/exp-03-corrective-proposals.yml).
Scenarios D–H use new logs in [synthetic-logs/](../synthetic-logs/)
(`service-invocation-conflict-*`, `-duplicates-*` and `-late-conflict`).
F uses two hand-written fixture models in
[experiments/fixtures/](../experiments/fixtures/). Each fixture reuses
ArchiSurance element IDs so that the standard bindings apply, but neither
is derived from ArchiSurance. Scenario I validates a generated proposal
again after the experiment changes one input. It uses a modified copy of
the rule and of the binding, each keeping its id and version.

| Scenario | Investigate → Claims Administration | Eligibility | Proposal |
|---|---|---|---|
| A reference | `documented_dependency` | `not_applicable` | none |
| B experimental (exp-01 model) | `potential_missing_relationship` | `eligible` | Serving id-46909 → id-46627, `valid_within_supported_constraints`, review pending |
| C scoping control | `outside_selected_scope` | `not_applicable` (may motivate reconsidering scope) | none |
| D conflict only, both orders | `potential_missing_relationship` (disputed) | `insufficient_undisputed_evidence` | none |
| E conflict + undisputed invocation-102 | `potential_missing_relationship` | `eligible`, supported by invocation-102 only | one, valid |
| E conflict + incomplete invocation-103 | `potential_missing_relationship` | `insufficient_undisputed_evidence` | none |
| F1 / F2 alternative patterns | `potential_missing_relationship` | `semantic_investigation_required` | none |
| G negative controls | as exp-02 | `not_applicable` / `unresolved_identity` / `insufficient_undisputed_evidence` / `unsupported_relationship_pattern` | none |
| H duplicates | `potential_missing_relationship` | `eligible` | one; the same `proposal_id` as B when the same two executions are observed |

| Revalidation of B's proposal | Status |
|---|---|
| I0 unchanged | `valid_within_supported_constraints` |
| I1 the reference model and DTO (the relationship exists there) | `stale` |
| I2 rule with the same id and version but different content | `stale` |
| I3 binding with the same id but different content | `stale` |
| I4 interpretation altered after generation | `invalid` |
| I5 supporting evidence missing | `stale` |
| I6 conflict on invocation-001 known at 11:30, validated at 11:31 | `stale` (validated at 11:01: `valid_within_supported_constraints`) |
| I7 the same conflict on H's only evidence | `stale`; reassessment gives `insufficient_undisputed_evidence` |
| I8 proposal retargeted to Validate (id recomputed) | `invalid` |

Outputs in `output/experiments/exp-03-corrective-proposals/`:

| File | Content |
|---|---|
| `experiment-manifest.json` | conditions, scenarios, revalidations, every input with sha256, configuration fingerprints, ground truth, expected outcomes |
| `conditions/` | the Checkpoint 1 and 2 outputs of every architectural condition |
| `evidence-assessments.json` | per scenario: registration, rejected observations, conflicts, conflict-aware assessment |
| `dependency-interpretations.json` | per scenario: interpretations |
| `interpretation-provenance.json` | `subject_id` → every exact `interpretation_id`, with their analytical contexts |
| `alternative-pattern-assessments.json` | per scenario and subject: patterns, paths, relationships, elements |
| `proposal-eligibility.json` | per scenario: eligibility assessments with every criterion |
| `architectural-change-proposals.json` | proposals with validation summary, generation and repeated-generation outcomes, `candidate_keys` |
| `proposal-validation-results.json` | validation at generation, and every revalidation with its changes |
| `negative-control-results.json` | scenario G |
| `proposal-evaluation.json` | summary and each expected outcome checked |

The mechanism runs from a specification without `ground_truth` and
`expected_outcomes`. Only `evaluate_proposals` reads them. It also compares
B's proposal with the relationship removed in exp-01.

To inspect a proposal and its chain of support: in
`architectural-change-proposals.json`, take `support.interpretation_id`
and `support.eligibility_assessment_id`. Look them up in
`dependency-interpretations.json` and `proposal-eligibility.json`. The
evidence IDs and payload fingerprints lead to `evidence-assessments.json`.

### Effect on Checkpoints 1 and 2

- Checkpoint 1 outputs are byte-identical.
- exp-02 still meets its 23 expected outcomes. Its dependency
  interpretations gain `subject_id`, `interpretation_id`,
  `analytical_context` and `evidence_assessment`, and record interpreter
  v1.1 and feedback configuration v1.1.
- The only other difference in exp-02 is the negative control
  `nc-validate`, which now also lists its disputed second payload
  (`validate-execution-999`). Its classification is unchanged.
- Service health is unchanged.

### Assumptions and limitations

- All evidence is synthetic, and the fixtures are controlled. The results
  show that the mechanism withholds and generates proposals as designed.
  They do not show real-world effectiveness or practitioner acceptance.
- Only one operation is supported (adding an ApplicationService →
  BusinessProcess Serving relationship). Only two alternative patterns are
  searched. There is no ArchiMate derivation and no semantic equivalence
  reasoning.
- Conflicts are detected but never resolved. "Known at" relies on the
  ingestion times the payloads report.
- Proposal history is limited to one active proposal per candidate key in
  memory. Review, application and DTO reconstruction are added in
  Checkpoint 4 (section 9).

## 9. Corrective architectural feedback loop (Checkpoint 4)

Checkpoint 4 closes the loop for one supported modification, adding a
ServingRelationship from an ApplicationService to a BusinessProcess:

```
operational evidence → discrepancy interpretation → eligibility → proposal → initial validation
  → explicit (simulated) review decision            feedback/review.py
  → application-time revalidation                   feedback/application.py (reuses validate_proposal)
  → applied change record + new EA model version    archimate/model_update.py
  → DTO reconstruction with the unchanged method    experiments/feedback_conditions.py
  → binding revalidation, evidence replay, interpretation, eligibility
```

What it demonstrates: operational knowledge can inform a controlled change to
the architectural model, and the existing method then derives a DTO from the
changed model whose analytical coverage for the service exposure purpose is
restored. It does not show that the organisation changed, that a
practitioner accepted anything, or that real performance improved.

### Validation is not semantic review

`validate_proposal` checks structural, evidential and provenance conditions.
Checkpoint 4 adds checks for the supported proposal schema version, feedback
type (`corrective`), operation (`add_relationship`), a complete relationship
record and a `candidate_key` derived from the proposed content. A
`proposal_id` establishes content identity, not permissibility. A proposal
altered to request deletion, element creation, prescriptive feedback or a
FlowRelationship is refused even when its `proposal_id` has been recomputed.
Semantic appropriateness is never assessed by the validator. It rests on the
review decision.

### Review decisions

A review decision is a separate artefact (`review:<fingerprint>`). It records
the exact `proposal_id` and content fingerprint, the `candidate_key`, the
supporting `validation_id`, reviewer, review type, decision
(`accepted`/`rejected`), time, semantic assessment and rationale. A proposal
without a decision is pending. Setting the proposal's embedded
`review.status` to `accepted` authorises nothing: it is mutable status and
not even part of the `proposal_id`.

`assess_review` accepts a decision only if it is intact, about this exact
proposal content, relies on a retained, valid validation of that proposal,
and satisfies proposal `as_of` ≤ validation ≤ review ≤ application. A revised
proposal has a different `proposal_id`, for example the same relationship
supported by different evidence. It needs its own review, even when the
modification (`candidate_key`) is identical.

**The review in exp-04 is simulated.** The experiment declares it
(`reviewer_id: simulated-architecture-reviewer`, `review_type: simulated`,
`semantic_assessment: accepted_for_controlled_experiment`). The application
mechanism never accepts anything itself. Content identity does not establish
reviewer authenticity: there is no authentication, signature or access
control.

### Application-time revalidation

`apply_proposal(proposal, review, context, applied_at, output_path)` takes
the model to modify, plus the scope and skeleton constructed from exactly
that model. It also takes the configuration, the evidence known at
application time, and the retained interpretation, eligibility, validation
and change records. Immediately before modifying anything it re-runs
`validate_proposal` at `applied_at`, not at the proposal's historical
`as_of`. It also assesses the review and checks whether the change has
already been applied. Outcomes, first applicable:

| Outcome | When |
|---|---|
| `unsupported_operation` | feedback type, operation or relationship type not supported |
| `invalid_proposal` | application-time validation: invalid (altered, wrong endpoints/direction, schema, candidate key) |
| `review_required` / `review_invalid` / `review_mismatch` / `review_rejected` | no decision / unusable decision / decision about other content / explicit rejection |
| `already_applied` | a change record, or the relationship's `dto-feedback:proposal_id` property, shows the change is in this model |
| `stale_proposal` | application-time validation: stale (other model version, relationship documented, alternative pattern, changed rule/binding/policy, missing or newly disputed evidence) |
| `model_integrity_failure` | the context does not describe the model, or the written model fails verification |
| `application_failed` | anything else (including an attempt to overwrite the originating model) |
| `applied` | |

Every attempt yields an application result. Nothing is published unless
`applied`.

**Late conflict.** A second payload for `invocation-001` becomes known at
12:02, after the 12:00 review and before the 12:05 application. Validation
as of 12:00 is still valid, but application-time validation is `stale`
(`evidence_undisputed`), so the model is not modified. The remaining
evidence would justify the same relationship. The existing mechanism
generates that revised proposal at 12:05, supported by `invocation-002`
only, with the same `candidate_key` and a different `proposal_id`. The
original acceptance does not authorise it (`review_mismatch`), and it is
left pending (`review_required`). Temporal availability still rests on the
ingestion times the source reports, not on independently recorded
reception times.

### Non-destructive modification of the native model

The relationship is inserted as new lines at the end of the top-level
Relations folder of a copy. The result is checked against the same
insertion applied to the parsed XML tree, which ensures nothing else
changed. It is also checked for unique ids and no new unresolved
references. The existing loader then has to confirm the same model id,
unchanged existing concepts and exactly one equivalent relationship. The
file is written to a temporary file, verified, and only then moved to
`corrected-ea-model.archimate`. Neither originating model is written. The
application code never reads the reference model, the removed relationship
id or any experiment metadata (see `tests/test_feedback_application.py`).

- Relationship id: `id-` + the first 32 hex digits of
  sha256(`architecture-change-relationship:` + proposal_id). It is
  deterministic, in Archi's id style, and checked against every id in the
  model. In exp-04 it is `id-910d45a6d2c54333311ee0af24798742`; `id-46934`
  is not reused.
- The relationship carries documentation and `dto-feedback:proposal_id`,
  `dto-feedback:review_decision_id`, `dto-feedback:review_type` and
  `dto-feedback:applied_at` properties.
- Model identity: the corrected model keeps the model id, name and version
  attribute. It is distinguished by its sha256, and the change record links
  predecessor and successor sha256.
- Views: no view is changed. The relationship is in the model, not in the
  Application Usage Diagram. The diagram connection removed in exp-01 is not
  restored. The restoration is semantic, not byte-level.

The architectural change record (`architecture-change:<fingerprint>`) holds
the exact proposal, review and application-validation references, both
model versions, the relationship and its endpoints, the time, and the
integrity verification results.

### Opening the corrected model in Archi

1. In Archi, **File → Open…** and choose
   `output/experiments/exp-04-architectural-feedback-loop/corrected/corrected-ea-model.archimate`.
2. In the Models tree, open **Relations**. The relationship is the last
   direct child of the folder: *Claims Administration – Investigate*
   (Serving). Its Properties tab shows the `dto-feedback:*` properties and
   its documentation. The model tree's search filter can also filter on
   property keys such as `dto-feedback:proposal_id`.
3. To show it in a view, open the *Application Usage Diagram* (id-37780),
   which already contains both elements, and drag the relationship from the
   model tree onto the diagram. Archi then draws the connection between the
   two existing diagram objects. This changes the view, so save the result
   as a new file if the generated model is to stay as produced.

Archi verification performed: Archi 5.9.0's command line
(`com.archimatetool.commandline.app --loadModel … --csv.export …`) loaded
the corrected model and exported 610 relationships. The export includes
`id-910d45a6d2c54333311ee0af24798742`, a ServingRelationship from id-46909
to id-46627. The result is in `corrected/corrected-archi-verification.json`.
The model has not been checked interactively in the Archi user interface.

### Reconstruction, bindings and replay

The corrected model goes through the unchanged Checkpoint 1 pipeline
(`run_feedback_condition`): same purpose profile, anchor, traversal rules
and bindings, same health and invocation logs, and the same analytical time
(`2026-10-30T11:01:00Z`). Nothing is patched into the previous skeleton.
Investigate re-enters the scope through TR2 and the new relationship, and
TR3 then selects Handle Claim → Investigate. The bindings name operational
identities and EA element ids only, not model versions. They are reused
unchanged and revalidated against the new scope and skeleton by
`BindingValidator` and `InvocationValidator` (`corrected-binding-validation.json`).

This is controlled counterfactual replay: the same historical evidence is
interpreted against different architectural representations. It isolates
the consequence of changed architectural knowledge. It does not claim the
corrected model represented the organisation at the observation time.
Review (12:00) and application (12:05) times are separate from the
analytical time.

### Run the experiment

```sh
uv run python run_experiment.py                 # Checkpoint 1 (creates the experimental model)
uv run python run_feedback_loop_experiment.py   # Checkpoint 4
# optionally also load the corrected model with Archi's command line:
uv run python run_feedback_loop_experiment.py --archi /Applications/Archi.app/Contents/MacOS/Archi
```

The specification is
[experiments/exp-04-architectural-feedback-loop.yml](../experiments/exp-04-architectural-feedback-loop.yml).
It meets all 46 expected outcomes, and the outputs are deterministic.

| Property | Reference | Experimental (incomplete) | Corrected |
|---|---|---|---|
| Direct Serving Claims Administration → Investigate | id-46934 | absent | id-910d45a6… |
| Investigate in scope | yes | no | yes |
| Selected elements / relationships | 8 / 9 | 7 / 7 | 8 / 9 |
| Potential exposure findings | 3 | 2 | 3 |
| Health state at as_of | degraded | degraded | degraded |
| Investigate dependency | `documented_dependency` | `potential_missing_relationship` | `documented_dependency` |
| New corrective proposals | 0 | 1 | 0 |

Model versions:

| Model | sha256 |
|---|---|
| `ArchiSurance.archimate` (reference, unchanged) | `91b8ee8191805c986cd469fa719cfd1e16a940aff4ebab4b51f9213cc103fa5c` |
| `experimental-ea-model.archimate` (exp-01, unchanged) | `85d6d8e8e72fe47c35852b9ae0fe6022b0887aa798e155145ab726bb8d95fbf1` |
| `corrected-ea-model.archimate` (exp-04) | `6f62f84d3519d3fe4571fca9d0be00496585882a3711bb6fbeb56cc8f8de9efd` |

29 negative controls (pending, embedded status only, rejection, review of
another proposal, altered proposal with and without recomputed id, altered
or misdated review, unsupported operation/feedback type/relationship
type/schema, inconsistent candidate key, missing endpoint, reversed
direction, stale model version, inconsistent context, documented
relationship, new alternative representation, repeated application with
and without change record, changed rule/binding/policy, missing evidence,
late conflict, serialisation fault) are all refused. In every one the
originating model is unchanged and no model is published. Models derived
for controls are built in a temporary directory, and their fingerprints are
recorded.

Outputs in `output/experiments/exp-04-architectural-feedback-loop/`:

| Path | Content |
|---|---|
| `reference/`, `experimental/` | each condition's scope, skeleton, evidence, interpretations, eligibility and proposals (scope, skeleton, evidence and health interpretations are byte-identical to exp-01) |
| `feedback/` | accepted proposal, initial validation, review decision, application-time evidence assessment and validation, application result, architectural change record |
| `corrected/` | corrected model, reconstructed scope and skeleton, binding validation, replayed evidence, interpretations, eligibility, proposals (none), Archi verification |
| `feedback-loop-trace.json` | the trace backwards from the new relationship to the invocation observations, and forwards to the restored finding; every reference is resolved |
| `model-comparison.json` | formatting vs semantic differences between the three model versions; the evaluation-only comparison with the removed relationship |
| `condition-comparison.json` | the table above, computed from outputs only |
| `negative-control-results.json`, `feedback-loop-evaluation.json` | control results; checks against expected outcomes |

The accepted proposal is the Checkpoint 3 scenario B proposal
(`proposal:fd3f7288…`). Its historical interpretation
(`potential_missing_relationship`), eligibility, validation and review stay
inspectable in `experimental/` and `feedback/`. The corrected condition's
interpretation of the same subject has the same `subject_id` and a
different `interpretation_id`.

### Effect on Checkpoints 1–3

- exp-01 and exp-02 outputs are byte-identical, at 17/17 and 23/23.
- exp-03 still meets 121/121. Its validation results gain the new schema
  checks, so the `validation_id` values change. Proposal ids, eligibility
  and every status are unchanged.

### Assumptions and limitations

- The review is simulated, and all evidence is synthetic. The results show
  technical feasibility under controlled conditions, not empirical
  effectiveness or practitioner acceptance.
- Only one operation is supported. There is no relationship deletion or
  modification, no element creation, no view editing and no general change
  management or version control.
- Archi compatibility was checked by loading the model with Archi's command
  line, not interactively. Prototype loading alone would not establish it.
- No concurrency control or distributed transactions. Repeated application
  is detected from change records or the relationship's properties.
- Bindings were valid unchanged. Binding migration is not implemented.

## 10. Research evaluation (Checkpoint 5)

Checkpoint 5 evaluates the artefact against five research requirements
(REQ1–REQ5). It does not add capabilities.

```sh
uv run python run_research_evaluation.py     # writes output/evaluation/
```

The runner records the environment, reruns all four experiments twice and
compares them with each other and with the committed outputs, and runs the
test suite. It then runs supplementary checks:

- semantic traceability with forged negative controls;
- an additional-anchor reuse demonstration;
- if Archi is installed, Archi command-line verification of the corrected
  model.

Finally it evaluates the scenario catalogue and requirement criteria in
[evaluation/research-evaluation.yml](../evaluation/research-evaluation.yml)
against those actual results. Declared assessments are never upgraded, and a
criterion whose evidence fails or cannot be found becomes `failed`. There is
no score.

| Output | Content |
|---|---|
| `research-evaluation-summary.md` | paper-oriented summary: prototype, methodology, results, discussion |
| `requirements-assessment.{json,md}` | REQ1–REQ5 criteria, evidence, assessment, limitations |
| `scenario-catalogue.json`, `scenario-results.json` | 59 consolidated scenarios (groups A–F) and their executed evidence |
| `controlled-comparison.{json,md}` | reference / incomplete / corrected, preserved/lost/restored findings, ablation, isolation |
| `traceability-evaluation.json` | presence, resolution, consistency and reconstructability checks; negative controls |
| `reproducibility-evaluation.json` | two runs per experiment, per-test results, Archi verification |
| `claims-evidence-matrix.{json,md}` | claims linked to criteria; unsupported claims marked |
| `additional-anchor/` | Customer Administration with the unchanged service exposure purpose |
| `configurability-and-reuse.md`, `threats-to-validity.md` | hand-written assessments |

Assessment: REQ1–REQ4 are *demonstrated within the evaluated scope*. REQ5 is
*partially demonstrated*: same-purpose reuse is shown; other organisations and
purposes are not. Practitioner acceptance, live operation and organisational
effect are not evaluated.

Two small safeguards were added during this checkpoint:

- `apply_proposal` writes to a unique temporary file and does not overwrite
  an existing output with different content unless `replace_existing=True`.
  An identical existing output is kept.
- `known_since` and `disputed_since` (and an interpretation's `known_since`)
  now follow the counting rule: the later of ingestion and event time.

No committed experiment output changed.

## 11. Second purpose: process performance construction (WP2, Checkpoint 6A)

A second, substantially different purpose is constructed from the same
ArchiSurance model with the same construction step. This section describes
construction (6A); operationalisation and interpretation are in
[section 12](#12-process-performance-operationalisation-wp2-checkpoint-6b).

Practitioner question: *Which constituent processes within claims handling
exhibit prolonged execution durations?* The purpose supports retrospective or
current-window monitoring of execution durations against explicitly
configured thresholds. It does not support forecasting, simulation, process
discovery or causal analysis.

```sh
uv run python run_process_construction_experiment.py   # writes output/experiments/exp-05-process-performance-construction/
```

### Anchor and scope

- **Anchor:** Handle Claim (`id-46608`, BusinessProcess). It is composed of
  five BusinessProcesses: Capture Information, Notify Additional
  Stakeholders, Validate, Investigate and Pay. None of them is composite, and
  nothing composes Handle Claim. The only other composite process is Issue
  New Policy. No element or relationship was added.
- **Traversal** ([traversal-rules-process-performance.yml](../traversal-rules-process-performance.yml)):
  one rule, BusinessProcess → outgoing Composition → BusinessProcess,
  `expand: false`, so only direct constituents are selected. Recursion would
  select nothing more in ArchiSurance; a deeper model would need
  `expand: true`, and the engine visits each element once.
- **Excluded:** triggering relationships, serving application services and
  realized business services. The declared capability neither assesses
  sequence nor explains durations.
- **Result:** 6 elements and 5 composition relationships.

### Digital model

- **[purpose_profiles/process_performance.yml](../purpose_profiles/process_performance.yml)**
  declares `ProcessExecution` for each constituent process, not for the
  composite anchor. An execution of the composite would require correlating
  its constituents' executions into a case, which is not yet specified.
- **Attributes:**

  | Attribute | Kind | Required | Notes |
  |---|---|---|---|
  | `process_execution_id` | identity | yes | |
  | `started_at` | observed | yes | |
  | `completed_at` | observed | no | absent while the execution is incomplete |
  | `execution_status` | derived | yes | from `started_at`, `completed_at` |
  | `duration_seconds` | derived | no | unit seconds, from `started_at`, `completed_at`; never supplied by the source |

- **Information gaps:** a process-definition identity mapping per
  constituent, a lifecycle observation source, started and completed event
  semantics, and execution correlation. That is 9 gaps; no execution is
  created during construction.
- **Interpreter:** `process_performance`, declared (implemented in 6B).

### Minimal construction generalisation

All changes are backward compatible. Existing skeletons and every committed
output of exp-01 to exp-04 are byte-identical.

- **Context applicability:** an operational type's `corresponds_to`, and a
  binding requirement's `target`, may be `context:<name>`. The name must be a
  context declared in `behavior.required_ea_relationships`. The constructor
  emits one requirement or gap per resolved element and records
  `applies_via: {context, relationship_id}`. This is not a query language.
- **Attribute semantics:** attributes may declare `kind`
  (identity/observed/derived), `unit`, `required` and `derived_from`. These
  are validated, and written only when declared.
- **Interpreter registry** ([interpreters/registry.py](../interpreters/registry.py)):
  - an explicit registry resolves the interpreter the skeleton declares;
  - `run_condition` and `interpret.py` now dispatch through it, with
    identical outputs;
  - an unknown interpreter gives `unknown_interpreter`, and a declared but
    unimplemented one (`process_performance`) gives `not_implemented`; a
    feedback interpreter (`dependency_conformance`) is refused by
    operational dispatch;
  - no interpreter is ever substituted.
- **Shared construction step:** `construct_condition` (traversal, scope,
  skeleton) was extracted from `run_condition` and is used by both purposes.

### Comparison

`cross-purpose-construction-comparison.{json,md}` compares the two
skeletons on concern, anchor, scope, relationship semantics, operational
entity, attributes, evidence requirements, capability and the mechanism
used. Purpose and anchor both change, so this is not an isolation of the
purpose's effect.

Investigate, Notify Additional Stakeholders and Validate appear in both
scopes:

- as exposure targets with no operational entity under service exposure;
- as constituents with `ProcessExecution` requirements under process
  performance.

Handle Claim is parent context in one and the anchor in the other.
Mechanisms are classified as unchanged, extended or added relative to the
Checkpoint 5 commit.

### Illustrative lifecycle event contract (for Checkpoint 6B)

```json
{"event_id": "process-event-001", "event_type": "process_started",
 "source_id": "synthetic-process-monitor", "process_definition_key": "investigate",
 "process_execution_id": "investigate-execution-101",
 "event_time": "2026-10-30T10:00:00Z", "ingestion_time": "2026-10-30T10:00:05Z"}
```

A `process_completed` observation carries the same definition key and
execution id.

Open questions for 6B:
- whether execution ids are unique per source or per process definition;
- how a completion without a start, or a second start, is classified;
- whether `event_time` is the lifecycle time or the logging time;
- whether duplicate completions with different times are conflicts, as in
  the existing evidence assessment.

### Operationalisation assessment (implemented in 6B, see section 12)

The skeleton stays a construction-time artefact. A separate assessment
would reference its gap and requirement ids and record, per requirement:
identified, binding configured, binding validated, relevant evidence
observed, or unresolved.

"Relevant" is requirement-specific. A `process_started` observation supports
`started_at`, not `completed_at`, and neither establishes the identity
mapping of another constituent. Receiving some evidence therefore never
marks every requirement satisfied.

## 12. Process performance operationalisation (WP2, Checkpoint 6B)

The process performance DTO from section 11 is operationalised with
synthetic process lifecycle observations and interpreted through its
declared capability. Practitioner question: *which constituent processes
exhibit prolonged execution durations under a configured threshold?*

```sh
uv run python run_process_performance_experiment.py   # writes output/experiments/exp-06-process-performance-operationalisation/
```

### How the parts relate

| Artefact | Says | File |
|---|---|---|
| DTO skeleton | what the DTO must represent: a `ProcessExecution` per constituent, its observed and derived attributes, 9 information gaps | exp-05 `process-performance-dto-skeleton.json` (unchanged) |
| Lifecycle binding | how observations are associated with that representation: source, event types, definition-key mappings, correlation | [bindings/process-lifecycle.yml](../bindings/process-lifecycle.yml) |
| Lifecycle observations | what a source reported | `synthetic-logs/process-lifecycle-*.jsonl` |
| ProcessExecution | one execution at an `as_of`: lifecycle assessment, observed and derived attributes | [runtime/process_execution.py](../runtime/process_execution.py) |
| Performance policy | how established durations are assessed (thresholds) | [performance_policies/process-performance-thresholds.yml](../performance_policies/process-performance-thresholds.yml) |
| Interpretation | per-execution findings and per-process summaries | [interpreters/process_performance.py](../interpreters/process_performance.py) |
| Operationalisation assessment | what supports each construction requirement at an `as_of` | [runtime/operationalisation.py](../runtime/operationalisation.py) |

### Lifecycle observation contract

```json
{"event_id": "pe-005", "event_type": "process_started", "source_id": "synthetic-process-monitor",
 "process_definition_key": "investigate", "process_execution_id": "execution-003",
 "event_time": "2026-10-30T11:00:00Z", "ingestion_time": "2026-10-30T11:00:05Z"}
```

- Event types: `process_started` supplies `started_at`, and `process_completed`
  supplies `completed_at`.
- Every field is required.
- Times are timezone-aware ISO 8601 (`parse_timestamp`).
- `event_time` is the effective time: when the transition happened.
  Durations use only this time.
- `ingestion_time` is the knowledge time: when the observation became known.
  It is source-reported, not recorded by the runtime.
- This is not a general process event language.

### Binding, identity resolution and relevance

- The binding ([runtime/lifecycle.py](../runtime/lifecycle.py)) maps each
  definition key to a stable BusinessProcess id, for all five constituents.
- Validation checks the following against the skeleton:
  - the purpose profile;
  - that the scope and skeleton describe the same model;
  - the `ProcessExecution` requirements;
  - that each event type supplies the skeleton's observed timestamp
    attribute;
  - the identity attribute;
  - the correlation key;
  - reviewed mappings and semantics.
- Rejections fall into three categories:
  - **`invalid`**: the contract, source, event type or time is wrong.
  - **`unresolved_identity`**: the key has no mapping, is mapped outside
    the selected scope, or is ambiguous. This is not called irrelevant.
  - **`not_relevant`**: the key resolves to an element with no
    `ProcessExecution` requirement, such as the composite Handle Claim.
- Reused unchanged: `IdentityMapping` and `resolve_identity`,
  `check_same_model`, `REVIEWED_STATUSES`, and `IrrelevantObservationError`.

### Identities

- Evidence: `source_id:event_id`, as in the existing store.
- Execution: `process-execution/<source>/<definition key>/<execution id>`.
  Each part is percent-encoded, so the id is unambiguous.
  - The same execution id under another definition is a different execution
    (`execution-001` exists for four processes in exp-06).
  - The same id from another source is also a different execution, and the
    binding rejects other sources.
  - Execution ids are assumed local to a source and a definition. No
    cross-source correlation is performed.
- Architectural: the resolved BusinessProcess. It stays a separate entity
  from its many executions.

### Duplicates, conflicts and lifecycle assessment

Observations are stored in the existing `EvidenceStore`, which keeps every
distinct payload. Executions are established at an explicit `as_of` from
`assess_evidence`, reused unchanged: a payload counts once both its times
are not later than `as_of`, and an identity with two distinct payloads is
disputed.

Each transition is assessed separately:
- **established**: undisputed evidence supports it, and every known
  payload agrees on its time. Several agreeing observations corroborate it
  and count once.
- **conflicting**: known payloads give different times.
- **disputed_only**: only disputed identities assert it. A disputed identity
  never supports a transition alone.

| Evidence | Lifecycle assessment | `execution_status` | `duration_seconds` |
|---|---|---|---|
| start only | `incomplete` | `running` (no completion known at `as_of`) | – |
| start and completion | `complete` | `completed` | completion − start (≥ 0) |
| completion only | `unresolved` | – | – |
| completion before start | `inconsistent` | – | – |
| conflicting or disputed-only transition | `disputed` | – | – |

Contradictory evidence does not create an extra execution state. Nothing is
imputed. Evidence-identity conflicts and lifecycle conflicts between
distinct identities are reported separately. Conflicts are not resolved
automatically.

### Performance policy and interpreter

- **Policy:** a default threshold (3600 s) and a process-specific one
  (Validate, 1800 s).
  - A process-specific threshold takes precedence over the default. If
    neither applies, threshold assessment is `unavailable`.
  - Thresholds are non-negative, finite seconds. The comparison is strictly
    greater-than, so a duration equal to the threshold is not an exceedance.
  - The thresholds are **illustrative, not validated SLAs**.
- **Interpreter:** registered in the explicit registry and selected from the
  skeleton's `behavior.interpreter`.
  - Each entry declares its runtime inputs. A call without them gives
    `missing_runtime_input`, never an empty "completed" result.
  - It produces a finding per complete execution and a summary per
    applicable BusinessProcess.
  - Only complete executions enter the mean and the exceedance denominator.
  - With no eligible execution, the result is `insufficient_data`, never
    zero.
  - A process with no observed executions reports `no_observed_executions`:
    an absence of evidence, not evidence of absence.

### Shared orchestration

[runtime/orchestration.py](../runtime/orchestration.py) runs the same steps for
both purposes:
1. load the construction;
2. choose the runtime by operational entity type, which validates the
   binding;
3. register observations;
4. resolve identities;
5. establish the representation at `as_of`;
6. dispatch the declared interpreter.

The two runtimes:
- `ServiceInstanceRuntime` wraps the unchanged Checkpoint 1 path. exp-06
  shows that its interpretations are identical to exp-01's reference
  interpretations.
- `ProcessExecutionRuntime` holds the lifecycle logic.

The corrective feedback pipeline is not routed through it.

### Operationalisation assessment

- A separate record per information gap and per operational requirement.
  The skeleton is never modified: its gaps stay `unresolved`.
- Dimensions are kept apart:
  - binding configured;
  - binding validated;
  - relevant evidence: `observed`, `not_observed`, `conflicting` or
    `insufficient`.
- Rules are requirement-specific:
  - a start observation never supports the completion semantics;
  - a declared correlation policy differs from correlated executions;
  - a mapping can be valid with no observed execution;
  - a derivation rule differs from values actually established.
- Service exposure uses the same representation with its own rules.

### Results (exp-06)

58/58 expected outcomes, written before the first run, are met. The main
scenario at 2026-10-30T18:00Z:

| Process | Complete | Mean (s) | Threshold (s) | Exceeding |
|---|---|---|---|---|
| Investigate | 3 (+1 running) | 3900 | 3600 default | 1/3 (5400 s; 3600 s is at threshold) |
| Validate | 2 | 1800 | 1800 process-specific | 1/2 |
| Capture Information | 1 | 600 | 3600 | 0/1 |
| Pay | 1 (corroborated completion) | 1200 | 3600 | 0/1 |
| Notify Additional Stakeholders | 0 | insufficient data | 3600 | insufficient data; no observed executions |

The controls cover:
- temporal: completion before start, late conflict, replay, effective time
  later than `as_of`, arrival order;
- negative: duplicates, identity and lifecycle conflicts, unresolved,
  ambiguous and not-relevant keys, invalid events, and zero duration;
- policy: none, missing default, and eight invalid policies.

All 103 semantic trace checks pass. Outputs are in
`output/experiments/exp-06-process-performance-operationalisation/`, with a
short summary in `performance-summary.md`.

### Construction safeguards and provenance

- **One requirement per element:** if a context reaches the same element
  through several relationships, the constructor now emits one requirement
  or gap for it.
  - `relationship_id` keeps the first relationship, and `relationship_ids`
    lists all of them, only when there are several.
  - Existing skeletons are unchanged.
- **Implementation provenance:** `constructor_version` stays `1.0`, so that
  historical outputs are unchanged.
  - `construction_implementation()` records the source file hashes, a
    combined fingerprint and the git state in new manifests (exp-06).
- **exp-05:** its outputs stay committed as the 6A record. Rerun now, its
  scopes, skeletons and manifest are byte-identical. Two things
  legitimately differ:
  - its dispatch check: `process_performance` is now implemented, so a
    construction-only call reports `missing_runtime_input`, and 27/28 checks
    pass;
  - the fingerprints of the two extended files.

  `tests/test_process_performance_construction.py` asserts exactly these
  differences.

### Limitations

- The observations and thresholds are synthetic.
- Ingestion time is reported by the source.
- One source per binding. No cross-source or case-level correlation.
- No conflict resolution, no conformance checking against execution order,
  no causal analysis, forecasting or anomaly detection.
- The assessment is replayed at explicit times. This is not stream
  processing.
- REQ5 is not re-assessed here; that belongs to 6C (section 13).

## 13. Cross-purpose research evaluation (WP2, Checkpoint 6C)

Checkpoint 6C evaluates the current artefact across both purposes. It adds no
capability.

```sh
uv run python run_cross_purpose_evaluation.py   # writes output/evaluation-cross-purpose/
```

**Historical records stay unchanged.** `output/evaluation/` (Checkpoint 5) and
every committed experiment output (exp-05 as of 6A, exp-06 as of 6B) are
preserved. The runner reruns all six experiments twice into scratch
directories and compares them with those records.

**Specification.** Expectations are in
[evaluation/cross-purpose-evaluation.yml](../evaluation/cross-purpose-evaluation.yml),
written by hand before the first run.

**Requirements baseline.** REQ1–REQ5 follow the Checkpoint 5 descriptions and
criteria. The manuscript wording is to be reconciled separately.

**Assessment rule.** Each criterion's evidence is classified as fresh,
historical, skipped, or failed or missing.
- Failed or missing evidence fails the criterion.
- Skipped evidence caps it at *partially demonstrated*. This fixes the
  Checkpoint 5 limitation where skipped evidence kept a declared passing
  assessment.
- Historical evidence alone never demonstrates a criterion.

| Output | Content |
|---|---|
| `research-evaluation-summary.md` | paper-oriented summary and tables 1–8 |
| `regression-results.json` | exp-01–06 against their records; version-aware exp-05 and exp-06 checks; the exp-06 count verified from the raw fixture |
| `cross-purpose-comparison.{json,md}` | both constructions, shared elements, operationalisation responsibilities (shared code vs. equivalent purpose-specific code) |
| `process-performance-results.json` | main scenario recomputed from the raw fixture and from the runtime |
| `policy-variation-results.json` | Investigate threshold A/B/C with everything else held constant |
| `operationalisation-assessment-results.json` | nine scenarios, including an explicit invalid binding; precise requirement counts |
| `semantic-traceability-evaluation.json` | feedback chain (Checkpoint 5, unchanged) and process performance chain, each with forged negative controls |
| `safeguard-results.json` | the 6C safeguards against the 6B interpreter; historical replay; the redelivery limitation |
| `reproducibility-evaluation.json` | runs compared by artefact type, test results, Archi command-line verification (environment-dependent) |
| `reuse-assessment.{json,md}` | per component: source vs. Checkpoint 5 and files actually executed per purpose (`evaluation/invocation_probe.py`) |
| `requirements-assessment.{json,md}`, `claims-evidence-matrix.{json,md}` | REQ1–REQ5 against Checkpoint 5; supported and unsupported claims |
| `threats-to-validity.md` | hand-written |

### Safeguards added in 6C

- **Interpretation time:** `interpret_performance` rejects executions
  established at a different `as_of` from the one requested.
  - Before this change, executions established at 18:00 and interpreted as of
    12:00 reported Investigate as 3 complete with a 3900 s mean, using
    completions not yet known at 12:00.
  - The correct result at 12:00 is 2 complete with a 3150 s mean.
- **Duplicate execution records:** identical records supplied to the
  interpreter count once. Different records under one execution identity are
  rejected. Duplicate *observations* were already handled by the evidence
  store.
- **Identity rejections:** `classify_identity_rejection` in
  [runtime/lifecycle.py](../runtime/lifecycle.py) refines the unchanged rejection
  categories into four classes:
  - `unresolved_identity_no_mapping`;
  - `ambiguous_identity`;
  - `mapped_target_outside_selected_scope` (existence in the complete model is
    not asserted);
  - `in_scope_target_without_operational_requirement`.

None of these changes the committed exp-06 outputs. Only the exp-06
manifest's source fingerprints of the two changed files differ, and
`test_exp06_is_reproducible` checks exactly that.

### Documented, not changed

- **Historical replay.** Replaying an earlier `as_of` after later evidence has
  been registered gives the same analytical conclusions. Execution records
  still list `evidence_known_after_as_of`, which changes their fingerprints
  and the identifiers of findings and summaries derived from them.
- **Redelivery.** The evidence identity policy compares complete payloads. A
  redelivery of the same fact with a changed `ingestion_time` is a conflict:
  the execution becomes disputed and loses its duration. Separating
  operational facts from delivery metadata is a possible future improvement.

### Results

- REQ1–REQ4 are *demonstrated within the evaluated scope*.
- REQ1.5 moves from partially demonstrated to demonstrated. The requirement-specific
  operationalisation assessment now records binding and evidence status per
  gap and per operational requirement.
- REQ5 stays *partially demonstrated*, though it is strengthened:
  - Shown: cross-purpose reuse of the construction mechanisms, of evidence
    management, of orchestration and dispatch, and policy separability.
  - Not shown: the new purpose needed purpose-specific implementation, other
    feedback operations are not extensible by configuration, and other
    organisations are not evaluated.
- Corrective feedback is demonstrated for service exposure only.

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

The tests for Checkpoint 3 are in `tests/test_evidence_assessment.py`
(conflict-aware evidence), `tests/test_proposal_eligibility.py` (eligibility,
alternative patterns, interpretation provenance, generation and
deduplication), `tests/test_proposal_validation.py` (validation checks and
status model) and `tests/test_proposal_experiment.py`, which reruns exp-03
into a temporary directory. Shared helpers are in `tests/proposal_support.py`.

The tests for Checkpoint 4 are in `tests/test_review_decisions.py`,
`tests/test_model_update.py`, `tests/test_feedback_application.py`
(application-time revalidation, outcomes, model preservation, repeated
application, integrity failures, independence from ground truth) and
`tests/test_feedback_loop_experiment.py`, which reruns exp-04 into a
temporary directory and compares it with the committed outputs. The new
validator checks are tested in `tests/test_proposal_validation.py`. Shared
helpers are in `tests/application_support.py`.

`tests/test_process_performance_construction.py` covers Checkpoint 6A: profile
validation, context applicability, attribute semantics, traversal depth and
repeated visits, the Handle Claim construction, interpreter dispatch and exp-05
reproducibility.

`tests/test_process_performance_operationalisation.py` covers Checkpoint 6B:
the duplicate-applicability safeguard and implementation provenance, the
lifecycle binding and rejection categories, execution identity, correlation
(duplicates, corroboration, identity and lifecycle conflicts, unresolved,
inconsistent and zero durations, out-of-order and late evidence, arrival
order), the interpreter (strict threshold, aggregates, insufficient data,
missing and invalid policies, evidence references), the orchestration, the
operationalisation assessment for both purposes and exp-06 reproducibility.

`tests/test_cross_purpose_safeguards.py` covers the Checkpoint 6C safeguards
(interpretation time, duplicate execution records, historical replay, identity
classification). `tests/test_cross_purpose_evaluation.py` covers the 6C
assessment rule, the independent recomputation from the raw fixture and
agreement between the committed JSON and Markdown outputs.

`tests/test_research_evaluation.py` covers the Checkpoint 5 evaluation:
traceability checks and negative controls, the additional anchor, the
assessment logic, and agreement between the JSON and Markdown outputs.


uv run python ingest_events.py synthetic-logs/test-05-duplicate-event-ids.jsonl --output output/test-05.json
