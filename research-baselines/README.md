# Historical research baselines

This directory contains **fixed research evidence**, not configuration. Do not
edit it.

The cross-purpose evaluation compares the current implementation with three
historical commits of this repository:
- reuse classification;
- the exp-05 and exp-06 reuse records;
- the extension-effort diff;
- the historical 6B interpreter executed by the 6C safeguard checks.

This directory holds the historical material those comparisons need, so the
evaluation can run without the git history, for example from a source
archive.

| Directory | Commit | Checkpoint | Files | Recorded as absent |
|---|---|---|---|---|
| `checkpoint-5_d191105/` | `d19110538a1da7299b2ae5d58545ba3ec3ce9d0a` | Checkpoint 5 | 29 | 9 |
| `checkpoint-6a_c57f423/` | `c57f4233e130d7fd53a795346df88cc83ffc690f` | Checkpoint 6A | 14 | 6 |
| `checkpoint-6b_d870233/` | `d87023353c919677637986c6d0e3b8c1be4a96f3` | Checkpoint 6B | 33 | 0 |

Each file is a byte-exact copy of the file at its original repository path in
that commit. The copies are the authors' own source code and configuration
only; no third-party model is included.

[`baseline-manifest.json`](baseline-manifest.json) records the following.

**Facts, read directly from git:**
- per baseline: the commit and its subject;
- for every file: its sha256, git blob id and size;
- the paths that did not exist at the commit (`absent_paths`, reported as
  "added");
- the `git diff --name-status` listing between Checkpoint 5 and 6B (56 lines);
- the commits that touched the exp-06 specification, as of `cc740d2`.

**Derived during preparation:**
- labels, directory names and purposes;
- `required_by`: which evaluation operation queries each path, and why.

The path selection is computed by `research_requirements()` in
[`evaluation/baselines.py`](../evaluation/baselines.py). It is based on the
evaluation specification, the exp-05/exp-06 specifications and the runners'
`MECHANISMS`.

## Verification

```sh
uv run --locked python -m evaluation.baselines verify
```

This command checks:
- the manifest's structure;
- that every snapshot file matches its sha256;
- that no absent path has a snapshot.

When the original git history is available, it also checks:
- every file, every absent path, the diff and the history against git;
- that re-extraction from git reproduces this directory byte for byte. This
  README is excluded from that comparison.

The extraction command is recorded in the manifest:

```sh
uv run --locked python -m evaluation.baselines extract --as-of cc740d2… --output <empty-directory>
```

## How the evaluation uses it

Set the baseline source with `DTO_BASELINE_SOURCE`, or with
`run_cross_purpose_evaluation.py --baseline-source`:

| Mode | Behaviour |
|---|---|
| `auto` (default) | git when the commit is in this checkout's history, otherwise this directory |
| `git` | git only; an error if the history is missing |
| `snapshot` | this directory only; git is not consulted for baselines |

Every source is verified against the manifest before use. Any of the
following is an error, not a fallback and not "added":
- an integrity mismatch;
- a missing snapshot;
- an undeclared path;
- a missing diff or history record.

The source actually used is recorded in `evaluation-environment.json` under
`historical_baselines`.
