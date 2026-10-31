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
