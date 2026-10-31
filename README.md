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
