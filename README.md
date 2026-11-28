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
[proposal_policies/corrective-relationship-addition.yml](proposal_policies/corrective-relationship-addition.yml).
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
[experiments/exp-03-corrective-proposals.yml](experiments/exp-03-corrective-proposals.yml).
Scenarios D–H use new logs in [synthetic-logs/](synthetic-logs/)
(`service-invocation-conflict-*`, `-duplicates-*` and `-late-conflict`).
F uses two hand-written fixture models in
[experiments/fixtures/](experiments/fixtures/). Each fixture reuses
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
  memory. There is no review, no application and no DTO reconstruction
  (Checkpoint 4).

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


uv run python ingest_events.py synthetic-logs/test-05-duplicate-event-ids.jsonl --output output/test-05.json
