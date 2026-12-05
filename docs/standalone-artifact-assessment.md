# Standalone Research Artefact: Feasibility Assessment

**Status:**
- **Option C has been implemented and verified (Phase B2).** See
  [§9](#9-verification-results-phase-b2) for the results and
  [§10](#10-implementation-as-built) for the implementation.
- Sections 1–8 are the original feasibility assessment, kept as written.
  Where the implementation differs, §10 says so.
- The research implementation at `cc740d2` is unchanged.

**Question:** could the distributable artefact reproduce the complete
evaluation without the git repository and its development history, for
example from a source-only ZIP?

**Short answer:** yes. Only two historical files are executed or read as
content. Every other historical dependency needs file *identity* (hashes),
one recorded diff listing and one recorded commit list. A **hybrid approach
(Option C)** keeps the current git-based path, adds verified immutable
baseline snapshots as a fallback, and replaces today's silent degradation
with explicit failure. It is feasible at moderate cost without changing
research functionality. It does, however, require changes to evaluation
code and to the provenance code in two experiment runners, so it needs
separate approval.

All findings below come from source inspection. None of this has been
executed.

---

## 1. Inventory of git dependencies

Categories:
1. specific historical source files;
2. historical experiment outputs;
3. commit identifiers;
4. git diffs;
5. git history or ancestry;
6. current checkout metadata;
7. optional provenance with no effect on conclusions.

| # | Location | Git operation | Category | Used for | Behaviour without git history (from code) |
|---|---|---|---|---|---|
| G1 | [evaluation/cross_purpose.py:109–111](../evaluation/cross_purpose.py) `_git_show` | `git show <commit>:<path>` | 1 | helper for G2–G4 | returns `None` |
| G2 | [evaluation/cross_purpose.py:1089–1095](../evaluation/cross_purpose.py) `_load_historical_interpreter` | `git show d870233:interpreters/process_performance.py`, then **executes** it | 1, 3 | `safeguards.*` (9 checks): compares the 6B interpreter with the current one | **crash**: `compile(None, …)` raises `TypeError`, aborting the whole evaluation |
| G3 | [evaluation/cross_purpose.py:1281–1285](../evaluation/cross_purpose.py) `_file_status` | `git show` vs current bytes | 1, 3 | `reuse.component.*` (22 checks), `status_since_6b` | **silent misclassification**: every file becomes `added`, so `reused_unchanged` checks fail without saying why |
| G4 | [evaluation/cross_purpose.py:1341](../evaluation/cross_purpose.py) | `git show d191105:runtime/evidence.py` (content read) | 1, 3 | `reuse.extension.lifecycle_contract_added_in_code` | `None` → `""`, so the check still passes, but on no evidence |
| G5 | [evaluation/cross_purpose.py:1318](../evaluation/cross_purpose.py) | `git diff --name-status d191105 d870233` | 4 | extension-effort listing; `reuse.extension.no_new_feedback_operation_or_semantic_rule` | **silent vacuous pass**: an empty diff satisfies "no new feedback operation" |
| G6 | [evaluation/cross_purpose.py:309](../evaluation/cross_purpose.py) | `git log --format=%H -- <exp-06 spec>` | 5 | `regression-results.json → exp06_count_correction.spec_commits` (recorded, not a check) | empty list recorded |
| G7 | [run_process_construction_experiment.py:69–74](../run_process_construction_experiment.py) `_baseline_status` | `git show d191105:<path>` (cwd = caller's directory) | 1, 3 | exp-05 `reuse` record in `cross-purpose-construction-comparison.{json,md}` | every file `added`. Breaks `test_exp05_is_reproducible` and the `regression.exp-05.*` checks that compare the reuse record. |
| G8 | [run_process_performance_experiment.py:86–91](../run_process_performance_experiment.py) `_baseline_status` | `git show c57f423:<path>` | 1, 3 | exp-06 manifest `reuse.groups` | every file `added`. Breaks `test_exp06_is_reproducible` and `regression.exp-06.manifest_differences_are_legitimate`. |
| G9 | [evaluation/reproducibility.py:54–85](../evaluation/reproducibility.py) `record_environment` | `rev-parse HEAD`, `log -1`, `status --porcelain` | 6 | `evaluated_implementation` in `evaluation-environment.json` / manifest | `base_commit: null` and **`working_tree_changes: []`**, which looks like a clean checkout; the provenance is falsely complete |
| G10 | [construction/constructor.py:85–114](../construction/constructor.py) `construction_implementation` | `rev-parse HEAD`, `status --porcelain` | 6, 7 | `git_commit` and dirty flag in new manifests (exp-06) | `null` / `null`. Handled honestly, and tests already ignore these fields. |
| S1 | [experiments/exp-05-process-performance-construction.yml:25](../experiments/exp-05-process-performance-construction.yml) | `baseline_commit: d191105…` | 3 | input to G7 | — |
| S2 | [experiments/exp-06-process-performance-operationalisation.yml:23](../experiments/exp-06-process-performance-operationalisation.yml) | `baseline_commit: c57f423…` | 3 | input to G8 | — |
| S3 | [evaluation/cross-purpose-evaluation.yml:44–47](../evaluation/cross-purpose-evaluation.yml) | `baselines: checkpoint_5 / 6a / 6b` | 3 | inputs to G2–G5 | — |
| S4 | [evaluation/cross-purpose-evaluation.yml:97](../evaluation/cross-purpose-evaluation.yml) | `committed_manifest_git_commit: c57f423…` | 3, 7 | compared with the *committed* exp-06 manifest; no git call | unaffected |

**Not git-dependent:**
- Comparisons with historical **experiment outputs** (category 2). These
  read committed files under `output/`.
- `run_research_evaluation.py`, other than G9.
- `evaluation/anchor_reuse.py` and `evaluation/traceability.py`.
- All research computations: construction, operationalisation,
  interpretation and feedback.

**Tests affected:**
- `tests/test_process_performance_construction.py::test_exp05_is_reproducible`
  (via G7).
- `tests/test_process_performance_operationalisation.py::test_exp06_is_reproducible`
  (via G8).
- `run_cross_purpose_evaluation.py` runs the test suite itself, so these two
  failures also propagate into its records.

**Further risks found:**
- **Wrong repository.** If a ZIP is extracted inside *another* git working
  tree, G9/G10 would record that repository's HEAD. Nothing checks that
  `git rev-parse --show-toplevel` is this artefact.
- **Working-directory dependence.** G7/G8 run `git` in the caller's working
  directory rather than the repository root.

---

## 2. Historical material actually required

| Baseline | Commit | Checkpoint | Paths queried | Present | Absent (meaning "added since") | Content executed or read |
|---|---|---|---|---|---|---|
| Checkpoint 5 | `d19110538a1da7299b2ae5d58545ba3ec3ce9d0a` | 5 | 38 (G3: 33 reuse-component files; G7: 11 mechanisms + 4 configurations, overlapping) | 29 | 9: `interpreters/{performance_policy,process_performance,registry}.py`, `runtime/{lifecycle,operationalisation,orchestration,process_execution}.py`, `purpose_profiles/process_performance.yml`, `traversal-rules-process-performance.yml` | `runtime/evidence.py` (G4; substring test) |
| Checkpoint 6A | `c57f4233e130d7fd53a795346df88cc83ffc690f` | 6A | 20 (G8 mechanisms) | 14 | 6: `interpreters/{performance_policy,process_performance}.py`, `runtime/{lifecycle,operationalisation,orchestration,process_execution}.py` | none |
| Checkpoint 6B | `d87023353c919677637986c6d0e3b8c1be4a96f3` | 6B | 33 (G3 `status_since_6b`) + G2 | 33 | 0 | `interpreters/process_performance.py` (**executed**, G2) |

**Totals:**
- 76 file entries, 42 distinct blobs, about 380 KB deduplicated.
- All of them are original source code and configuration files. **No
  ArchiSurance model content is required.**
- Two pieces of metadata are needed beyond file content:
  - the 56-line `git diff --name-status d191105 d870233` listing (48 added,
    8 modified; paths only);
  - the commit list for the exp-06 specification (one commit, `d870233`).

For all other files, byte identity is the only question asked ("unchanged",
"modified" or "added"), so a recorded sha256 together with an explicit
absence list is sufficient.

---

## 3. Proposed baseline structure

```text
research-baselines/
    README.md                          purpose, provenance, verification procedure
    baseline-manifest.json             see below
    checkpoint-5_d191105/<original repository paths>     29 files
    checkpoint-6a_c57f423/<original repository paths>    14 files
    checkpoint-6b_d870233/<original repository paths>    33 files
```

Why the names differ from the illustrative `pre-checkpoint-6c`:
- The third baseline *is* the committed Checkpoint 6B (`d870233`), which the
  6C manifest calls the base commit.
- Naming each directory by checkpoint and commit keeps the link to the
  identifiers already recorded in the specifications and outputs.
- Hyphenated directory names cannot be imported as Python packages, so the
  snapshots cannot shadow live modules. pytest only collects from `tests/`.

`baseline-manifest.json` would record, per baseline:
- the full commit id, checkpoint label, commit subject and research purpose;
- the consumers (G2–G8);
- for each queried path: `sha256`, git blob id, size and `present: true`;
- an explicit `absent_paths` list;
- `diffs["d191105..d870233"]` (the name-status lines);
- `history["experiments/exp-06-process-performance-operationalisation.yml"]`;
- the extraction command, the tool versions and the commit the manifest was
  generated from.

Snapshotting all 76 queried files, not just the two that are needed as
content, lets a reviewer inspect what "unchanged" or "modified" refers to
without git. The cost is roughly 380 KB of the authors' own code.

---

## 4. Distribution options compared

| Criterion | **A. Full git repository** (status quo; optionally a `git bundle` attached to the archive) | **B. Baseline snapshots only** (git paths replaced) | **C. Hybrid** (git when available, verified snapshots otherwise) |
|---|---|---|---|
| Scientific integrity | Highest provenance: the original objects. | Equivalent only if the snapshots are verified. The automatic cross-check against git is lost. | Equivalent. Snapshots are verified against git whenever git is present, and a mismatch fails explicitly. |
| Reproducibility from source-only ZIP | **No.** The evaluation crashes (G2) and two tests fail (G7, G8). | Yes | Yes |
| Reproducibility from shallow clone | No | Yes | Yes |
| Implementation complexity | None (bundle: packaging only) | Moderate | Moderate (+ a little more than B) |
| Evaluation changes | None | G1–G6 and G9 replaced | G1–G6 and G9 routed through one resolver; G9 records the absence of git explicitly |
| Experiment-runner changes | None | `_baseline_status` in two runners | same as B |
| Test changes | None | new integrity and equivalence tests | the same, plus a no-git execution test |
| Maintenance burden | None | Low (the baselines are immutable) | Low |
| Reviewer usability | Requires `git clone` (bundle: `git clone <bundle>`); fails confusingly from a ZIP | Download, then run | Download, then run; git optional |
| Long-term archival (e.g. Zenodo) | Needs the bundle, or a repository snapshot that includes `.git` | A plain ZIP suffices | A plain ZIP suffices |
| Anonymous distribution | Poor: git metadata contains author names and e-mail addresses | Good: no `.git` | Good |
| Risk to historical evidence | None | Low if outputs are never regenerated in place | Low (same) |
| Additional third-party material | None | None (code and configuration only) | None |

**Anonymity caveats that apply to every option:**
- Commit identifiers appear in specifications, committed outputs and the
  proposed manifest. If the repository is publicly hosted, these
  identifiers can be searched and linked back to it.
- Rewriting them would alter historical records, so anonymity depends on
  where the repository is hosted during review, not on the artefact.
- Tracked file content contains no author names or institutional
  identifiers.
- The current README needs a repository URL placeholder.

---

## 5. Would the reported results remain unaffected?

**Committed records:**
- Untouched. No committed output is regenerated.
- The 6C record's identifiers ("status relative to `d191105`") keep their
  meaning: the status is computed from bytes verified to be those of that
  commit.

**Fresh runs, scientific content:**
- Under Option C with git present, nothing changes.
- With snapshots, statuses and classifications are identical if the
  snapshots are byte-identical. Byte equality and sha256 equality are
  equivalent for this purpose.
- The historical 6B interpreter executes from identical source bytes, so
  `safeguards.*` results are identical.

**Fresh runs, provenance:**
- **Expected to differ** when git is absent: base commit and working-tree
  state.
- This must be recorded as *unavailable*, with the source of the baseline
  material named. It must never be shown as an empty change list.
- A packaging-time stamp could supply the commit id: a tracked file
  expanded by `git archive` through `export-subst`. This is used by ZIP
  archives that GitHub generates. It identifies the packaged commit, but
  not local modifications made afterwards.

**Cannot be reproduced equivalently without git:**
- Live verification that the snapshots match the original commits. A
  reviewer must trust the recorded hashes, or verify them against the
  repository when it becomes available.
- Detection of uncommitted local modifications.
- The `spec_commits` history, which would be replayed from the manifest
  rather than recomputed.

---

## 6. Acceptance criteria for an implementation

1. **Extraction is reproducible and identical.** Running the extraction
   script on `cc740d2` reproduces `research-baselines/` byte for byte. Each
   snapshot file's git blob id and sha256 match `git rev-parse
   <commit>:<path>` and the manifest.
2. **Provenance is preserved.**
   - The manifest records full commit ids, subjects and the extraction
     commit.
   - Absent paths are listed explicitly.
   - A path missing from both the snapshot and the absence list raises an
     error; it is never treated as "added".
3. **Historical evidence is unchanged.**
   `git diff --stat cc740d2 -- output/ experiments/ synthetic-logs/ bindings/ purpose_profiles/`
   is empty after implementation.
4. **Research functionality is unchanged.**
   - No diff in `selection/`, `construction/`, `runtime/`, `interpreters/`,
     `feedback/` or `archimate/`.
   - Runner changes are confined to `_baseline_status`.
5. **Comparison semantics are unchanged.** For every G3/G7/G8 query, git
   resolution and snapshot resolution return the same status. A test
   asserts this whenever git is available.
6. **Conclusions are unchanged.** A fresh evaluation with git and one
   without git produce identical JSON for every generated file. The only
   exceptions are the explicitly listed provenance fields in
   `evaluation-environment.json` and `evaluation-manifest.json`.
7. **Existing tests remain valid.** All 591 existing tests pass unmodified
   with git. The same tests pass without `.git`; for example, run from
   `git archive cc740d2 | tar -x` into a temporary directory with
   `GIT_CEILING_DIRECTORIES` set.
8. **The evaluation runs without `.git`.**
   `uv run --locked python run_cross_purpose_evaluation.py --output-dir <scratch>`
   completes from an extracted archive and records its provenance as
   unavailable, not as clean.
9. **Equivalence is demonstrated.** The two runs are compared with a
   documented, scripted diff, and the diff is archived with the release.

---

## 7. Scope of changes (if approved)

**Reproducibility infrastructure (requires approval):**
- A new resolver module, e.g. `evaluation/baselines.py`, serving
  `file_status`, `historical_source`, `recorded_diff` and
  `recorded_history`. It tries git first, falls back to verified snapshots,
  and errors explicitly otherwise.
- Route G1–G6 through the resolver: four call sites in
  `evaluation/cross_purpose.py`.
- Replace `_baseline_status` in `run_process_construction_experiment.py`
  and `run_process_performance_experiment.py` with the resolver. These are
  provenance-only functions inside experiment runners and do not affect any
  research computation.
- Make `record_environment` record `git_available`, the repository root
  check, and `working_tree_changes: null` (not `[]`) when git is
  unavailable.
- Add a one-off extraction script, `research-baselines/`, and new tests for
  integrity, equivalence and no-git execution.

**Research functionality:** no changes.

**Estimated effort:**
- About 150–250 lines of infrastructure and 100–150 lines of tests.
- One day of implementation, plus clean-environment verification of both
  modes in Phase C.
- Main risk: drift between the resolver's two paths. It is mitigated by
  criterion 5.

---

## 8. Recommendation

- **Adopt Option C** as a separate, narrowly scoped phase before Phase C.
  It makes a source-only ZIP or archival deposit reproducible and removes
  the dependency on author-identifying git metadata for anonymous
  distribution. It also fixes three existing failure modes found during
  this investigation:
  - the G2 crash;
  - the G3/G5 silent misclassification and vacuous pass;
  - the G9 false-clean provenance.

  Option C does not weaken historical provenance.
- **If Option C is not approved,** keep Option A. In that case:
  - document the full-history requirement (done in the README);
  - attach a `git bundle` to any archival release;
  - treat the false-clean provenance and the silent passes as documented
    limitations of runs from incomplete checkouts.

Option B alone is not recommended. It gives up the automatic cross-check
against the original repository and offers nothing over C.

---

## 9. Verification results (Phase B2)

**Environment.** All three modes ran on one machine: macOS 26.5.2 arm64,
CPython 3.14.6, uv 0.11.27, Archi 5.9.0 available. Archi was therefore
available in every mode, so no difference below comes from Archi.

**Locations.** Each mode ran in an isolated scratch location, never in the
development repository.
- **Mode A (git) and Mode B (snapshot):** a full `git clone` checked out at
  `cc740d2` (not shallow). The Phase B/B2 files were copied over as
  uncommitted changes.
- **Mode C (standalone):** `git archive cc740d2` extracted to a directory
  with no `.git`, plus the same files. `GIT_CEILING_DIRECTORIES` was set to
  its parent, and `git rev-parse` confirmed that no repository was visible.

The A/B and C trees were confirmed identical apart from `.git`.

**Commands.** Each location ran `uv sync --locked`, then `pytest`, then
`run_cross_purpose_evaluation.py --output-dir <scratch>`:
- Mode A: `--baseline-source git`;
- Mode B: `--baseline-source snapshot`;
- Mode C: default `auto`.

**Results.**

| | Historical 6C record | Mode A (git) | Mode B (snapshot) | Mode C (no `.git`, auto) |
|---|---|---|---|---|
| Baseline sources | git (implicit) | git ×3, diff and history from git | snapshot ×3, diff and history from manifest | snapshot ×3 (selected automatically) |
| Experiments (expected outcomes) | 17, 23, 121, 46, 27/28, 58 | same | same | same |
| Runs identical (each experiment ×2) | yes | yes | yes | yes |
| Cross-purpose checks | 255/255 | 255/255 | 255/255 | 255/255 |
| Checkpoint 5 scenarios | 59/59 | 59/59 | 59/59 | 59/59 |
| Traceability (feedback / process performance), controls | 68/68, 104/104, 13/13 | same | same | same |
| REQ1–REQ5 | D, D, D, D, partially | same | same | same |
| Test suite | 591 passed | 637 passed | 637 passed | 632 passed, 2 skipped |
| Archi verification | performed | performed | performed | performed |

**Byte-identical outputs.** These 17 files are byte-identical in all three
modes and identical to the committed `output/evaluation-cross-purpose/`
record: claims-evidence matrix (JSON and Markdown), controlled comparison,
cross-purpose comparison (JSON and Markdown), operationalisation assessment
results, policy variation, process performance results, regression results,
requirements assessment (JSON and Markdown), reuse assessment (JSON and
Markdown), safeguard results, scenario catalogue, scenario results, and
semantic traceability.

Together they cover:
- scopes, skeletons, operational attributes and interpretations (exp-01 to
  exp-06 regression against the committed records);
- corrective feedback and reconstruction;
- the historical scenarios;
- reuse;
- traceability and negative controls;
- the historical 6B interpreter comparison;
- requirements and claims.

**Every remaining difference, classified.** No comparison exclusions were
used. Each differing JSON path was listed and classified.

| File | Differing paths | Cause |
|---|---|---|
| `evaluation-environment.json` | `historical_baselines.*` (A↔B: 6 paths; A↔C: 9) | which source answered; requested mode; git availability (provenance) |
| | `evaluated_implementation.*`, `current_sources` | commit, working tree (A/B: `cc740d2` + 92 uncommitted files; C: unavailable, `working_tree_changes: null`). `current_sources` is new in B2. Its fingerprint is identical in A, B and C (125 files): the same implementation ran in every mode. |
| `evaluation-manifest.json` | `evaluated_implementation.*` | as above |
| | vs the committed record: `generated` lists itself; `hand_written` is null | pre-existing behaviour. The 6C record was generated into a non-empty `output/` directory, and scratch directories do not contain the hand-written threats document. |
| `reproducibility-evaluation.json` | `test_suite.*`, `test_results.<46 new test ids>` | new baseline tests. In C, 2 history-dependent tests are skipped and 3 `[git]` parametrisations are not generated. |
| `research-evaluation-summary.md` | line 3 (provenance sentence and baseline sources), line 40 (test count) | as above |

**Committed evidence.**
- `git diff cc740d2` shows no change under `output/`, `experiments/`,
  `synthetic-logs/`, `bindings/`, `purpose_profiles/`,
  `performance_policies/`, `proposal_policies/`, `semantic_rules/`,
  `selection/`, `construction/`, `runtime/`, `interpreters/`, `feedback/` or
  `archimate/`.
- There is also no change to any test that existed at `cc740d2`, to the
  specifications, to `pyproject.toml`/`uv.lock`, or to
  `docs/development-history.md`.
- All verification output was written to scratch directories.

**Checkpoint 5 runner.** `run_research_evaluation.py` was also run once
without git, into scratch. It completes and records its provenance as
unavailable.

**Not verified:**
- another OS, machine or Python version;
- a run without Archi;
- a real `git clone --depth 1` of a commit that contains B2. The shallow case
  is covered by an automated test that uses a shallow clone of a synthetic
  repository.

## 10. Implementation as built

**Infrastructure (new):**
- [evaluation/baselines.py](../evaluation/baselines.py): manifest
  validation, `BaselineStore` (source selection and verification for `read`,
  `status`, `diff`, `history`; provenance), extraction, and the
  `verify`/`extract` command line.
- [research-baselines/](../research-baselines/README.md): 76 snapshot files
  (29 + 14 + 33), the manifest and a README.
- [tests/test_research_baselines.py](../tests/test_research_baselines.py):
  46 tests.

**Modified:**
- `evaluation/cross_purpose.py`: G1–G6 go through the store.
- `run_process_construction_experiment.py` and
  `run_process_performance_experiment.py`: `_baseline_status` only. The
  now-unused `hashlib` and `subprocess` imports were deliberately left in
  place to confine the diff.
- `evaluation/reproducibility.py`: `evaluated_implementation` and
  `current_sources`; the root check (G9). Untracked files are now listed
  individually.
- `run_cross_purpose_evaluation.py`: `--baseline-source`; baselines are
  selected and verified before execution and recorded.
- `evaluation/cross_purpose_report.py`, `evaluation/report.py`,
  `run_research_evaluation.py`: text for unavailable provenance.

**Differences from §3–§7:**
- The snapshot directories are named `checkpoint-5_d191105`,
  `checkpoint-6a_c57f423` and `checkpoint-6b_d870233`.
- A missing or tampered snapshot fails only when that baseline is used. In
  the evaluation all three are used, and they are verified before any
  experiment runs.
- With git, `history()` returns the live history and checks that the
  recorded commits (as of `cc740d2`) are reproduced. Without git it returns
  the recorded list.

**G10 is not changed** (`construction_implementation` in
`construction/constructor.py`):
- It is part of the construction sources whose sha256 values are recorded
  in the committed exp-06 manifest and checked by tests, so changing it would
  alter historical comparisons.
- Without git it records `null`, which is honest.
- Inside an *enclosing* repository it would record that repository's
  commit. The evaluation-level provenance (G9) detects this case; G10 does
  not. This is a documented limitation.

**Behaviour that is not equivalent without git:**
- An explicit `snapshot` run trusts the manifest. A manifest and snapshot
  that were consistently forged would only be detected by
  `python -m evaluation.baselines verify` with the original history (tested).
  The manifest's sha256 is recorded in every evaluation environment, for
  comparison with the published value.
- Uncommitted local modifications cannot be detected without git. Mode C
  reports them as unknown, never as clean.

## 11. Final verification (Phase C)

**Candidate.**
- Commit `f179e8db25bf2142a2a2c74a3a77e309f5876db8` on `feedback-3`, local
  only. It follows `91cf7f6`, which added the reproducibility infrastructure.
- Before committing, `verify --source git` confirmed the manifest and all 76
  snapshots against the original git objects, including the diff, the
  history and byte-identical re-extraction.
- Environment for every run: macOS arm64, CPython 3.14.6, uv 0.11.27,
  Archi 5.9.0. Every run used scratch locations.

| Location | Baselines | `uv sync --locked` | `verify` | pytest | Evaluation (time) | Provenance recorded |
|---|---|---|---|---|---|---|
| Fresh full clone (run 1) | git ×3 | ok | ok (re-extraction identical) | 637 passed (37 s) | 255/255, 59/59 (50 s) | `f179e8d`, 0 working-tree changes, not shallow |
| Fresh full clone (run 2) | git ×3 | | | | 255/255, 59/59 (49 s) | same |
| ZIP (`git archive`), no repository visible | snapshot ×3 (auto) | ok | ok | 632 passed, 2 skipped (25 s) | 255/255, 59/59 (39 s) | unavailable: "not a git work tree"; working tree `null` |
| Shallow clone `--depth 1`, auto | snapshot ×3 | ok | ok | 632 passed, 2 skipped (28 s) | 255/255, 59/59 (39 s) | `f179e8d`, shallow `true` |
| Shallow clone, `--baseline-source snapshot` | snapshot ×3 | | ok | | 255/255, 59/59 (38 s) | same |
| Shallow clone, `--baseline-source git` | — | | fails: "commit not present in this git history (shallow: True)" | | fails before any execution | — |
| Full clone, Archi absent (path redirected in a scratch wrapper) | git ×3 | | | | 255/255, **58/59** (46 s) | same as run 1 |

**Scientific equivalence.**
- These 17 files are byte-identical in every location above (except the
  no-Archi run), in Phase B2 Mode A, and in the committed 6C record:
  - claims-evidence matrix (JSON and Markdown);
  - controlled comparison;
  - cross-purpose comparison (JSON and Markdown);
  - operationalisation assessment;
  - policy variation;
  - process performance results;
  - regression results;
  - requirements assessment (JSON and Markdown);
  - reuse assessment (JSON and Markdown);
  - safeguard results;
  - scenario catalogue;
  - scenario results;
  - semantic traceability.
- Every other difference was classified path by path:
  - `evaluated_implementation`, `historical_baselines` and
    `current_sources` (provenance);
  - test ids and test counts;
  - the self-listing and the hand-written entry in the manifest
    (pre-existing; see §9).

**Repeatability.** The two fresh-clone runs are byte-identical in all 21
files.

**Without Archi.** Exactly these results differ from run 1:
- `environment.archi_cli_verification`: `passed: false`, observed
  "skipped: Archi not found …" (the environment-dependent check, not one of
  the 255);
- the Checkpoint 5 supplementary check `archi_cli` becomes `skipped`;
- scenario F1 ("New native architectural model produced") becomes
  `passed_with_skipped_evidence`, so 58/59 scenarios pass;
- criterion REQ3.6 ("Does the feedback close the loop?") becomes
  `partially_demonstrated`, because skipped evidence caps it. REQ3 overall
  is unchanged;
- the claim "Human-mediated architectural evolution informs DTO
  reconstruction" keeps its overall assessment (*partially demonstrated*),
  but its linked REQ3.6 assessment changes;
- `archi_verification` in `reproducibility-evaluation.json` records
  `performed: false`.

Everything else is byte-identical to run 1.

**Not verified:** Linux. Docker is installed but its daemon was not running,
and it was not started.

**Known usability issue (not a defect in results).** With an explicit
`--baseline-source git` in a shallow clone, the evaluation stops correctly,
but it prints a Python traceback ending in `BaselineUnavailableError`
instead of a one-line error. A proposed correction, not applied: catch
`BaselineError` in `run_cross_purpose_evaluation.py` and exit with
`error: …`.

**Trust model of the snapshots.**
- `verify` establishes that snapshots match the manifest's sha256 values
  and git blob ids.
- With the original history, it also establishes that the manifest matches
  the original commits.
- It does not establish who produced the manifest: the manifest is not
  signed.
- For a frozen release, publish the manifest's sha256, which is recorded in
  every evaluation's `historical_baselines.manifest.sha256`, together with
  the release.
