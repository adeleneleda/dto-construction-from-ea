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


uv run python ingest_events.py synthetic-logs/test-05-duplicate-event-ids.jsonl --output output/test-05.json
