# Purpose-Specific Digital Twins of Organisations from Enterprise Architecture

Research artefact accompanying the paper **"Towards Purpose-Specific Digital
Twins of Organisations: A Systematic Construction Method Using Enterprise
Architecture"**.

## 1. Overview

A Digital Twin of an Organisation (DTO) is only useful for a stated purpose.
Enterprise Architecture (EA) models already describe the organisation, but
they do not say which parts a given purpose needs, what operational evidence
is required, or how that evidence should be interpreted. The paper proposes a
**method** for constructing purpose-specific DTOs systematically from an
existing EA model and for feeding operational insight back into it.

**The method is the primary research artefact.** This repository contains a
Python prototype that instantiates the method on the fictional ArchiSurance
ArchiMate model. It is used to demonstrate and evaluate the method in
controlled experiments with synthetic operational observations. It is not a
production DTO platform.

## 2. Research contribution

The method has four activities:

| # | Activity | Produces |
|---|---|---|
| 1 | Purpose-driven architectural scoping | purpose-specific architectural subset |
| 2 | Digital model derivation | DTO skeleton |
| 3 | Operationalisation of the digital model | operationally connected digital representation |
| 4 | Operational interpretation and architectural feedback | interpretations; evidence-supported proposals to change the EA model |

Activity 4 distinguishes *operational interpretation* (what the evidence
means for the purpose) from *architectural feedback* (whether the evidence
challenges the EA model).

The method uses four forms of representation: the **existing EA model**, the
**purpose-specific architectural subset**, the **DTO skeleton** and the
**operationally connected digital representation**. The DTO skeleton
comprises six conceptual components: architectural structure, operational
entity specifications, operational attribute specifications, binding
requirements, analytical and behavioural specifications, and information gaps
and limitations. [ARTIFACT.md §3](ARTIFACT.md#3-dto-skeleton-conceptual-components-and-their-implementation)
maps each component to its implementation, and notes where the
correspondence is partial.

**Implemented and evaluated:** two predefined purposes (service exposure
monitoring and process performance monitoring) on one model, and corrective
architectural feedback for service exposure only. Everything else the paper
describes conceptually is outside the evaluated prototype; see
[§10](#10-scope-and-limitations).

## 3. Artefact structure

| Path | Role |
|---|---|
| `ArchiSurance.archimate` | Existing EA model (third-party; see [§11](#11-citation-and-licensing-status)) |
| `traversal-rules*.yml`, `purpose_profiles/` | Activity 1–2 specifications: scoping rules, purpose profiles |
| `selection/`, `construction/`, `archimate/` | Scoping, skeleton derivation, ArchiMate loading and model update |
| `bindings/`, `runtime/` | Activity 3: binding validation, evidence store, identity resolution, operational entities, orchestration, operationalisation assessment |
| `interpreters/`, `performance_policies/` | Activity 4 (interpretation): service health, process performance, threshold policy |
| `semantic_rules/`, `proposal_policies/`, `feedback/` | Activity 4 (feedback): discrepancy rule, proposal eligibility, validation, simulated review, application |
| `synthetic-logs/`, `experiments/fixtures/` | Synthetic operational observations and controlled fixtures |
| `experiments/*.yml`, `run_*experiment.py` | Six controlled experiments (exp-01 to exp-06) and their runners |
| `evaluation/`, `run_*_evaluation.py` | Checkpoint 5 and consolidated cross-purpose (Checkpoint 6C) evaluations |
| `output/experiments/`, `output/evaluation*/` | **Committed historical research records** (do not overwrite) |
| `tests/` | Automated implementation tests (pytest) |
| `research-baselines/` | Verified byte-exact snapshots of the historical files the evaluation compares against (fixed evidence; see its [README](research-baselines/README.md)) |
| [`ARTIFACT.md`](ARTIFACT.md) | Paper-to-artefact traceability |
| [`docs/`](docs/) | Development history, supervisor demo guide, standalone-artefact assessment |

## 4. Installation and requirements

- **Python 3.14** (`requires-python = ">=3.14"` in `pyproject.toml`). The
  recorded evaluation used CPython 3.14.6.
- **[uv](https://docs.astral.sh/uv/)** (the recorded evaluation used uv
  0.11.27). uv can download Python 3.14 if it is not installed.
- **Git history is optional.** The evaluation compares the current
  implementation with historical commits `d191105` (Checkpoint 5), `c57f423`
  (6A) and `d870233` (6B):
  - With the full history it uses the original commits.
  - Without it (a source archive with no `.git`, or a shallow clone) it uses
    the verified snapshots in [`research-baselines/`](research-baselines/README.md).
  - Either source is checked against the same manifest, and any
    inconsistency stops the evaluation.

  **Extract a source archive outside any other git working tree.** The
  evaluation's own provenance ignores an enclosing repository. However, the
  construction provenance recorded in the exp-06 manifest
  (`construction_implementation.git_commit`) would then name the enclosing
  repository's commit.

  The snapshots are verified against sha256 values and git blob ids in
  `research-baselines/baseline-manifest.json`. This shows they match the
  manifest, not who produced it: the manifest is not signed. Running
  `python -m evaluation.baselines verify` in a full clone of the original
  repository checks the manifest and snapshots against the original git
  objects.

  See [docs/standalone-artifact-assessment.md](docs/standalone-artifact-assessment.md).
- **Optional: Archi** (the evaluation looked for it at the macOS path
  `/Applications/Archi.app`; the recorded run used Archi 5.9.0) for
  command-line verification of the corrected model.

```sh
cd dto-construction-from-ea   # a git clone, or an extracted source archive
uv sync --locked              # installs exactly the versions pinned in uv.lock
uv run --locked python -m evaluation.baselines verify   # checks the historical baselines
```

Runtime dependency: PyYAML. Development dependency: pytest.

## 5. Quick start

**Protect the committed records.** Every runner's default output location is
inside `output/`, which holds the committed research records and some test
fixtures. Always pass a scratch location:

```sh
export SCRATCH="$(mktemp -d)"
uv run --locked python run_feedback_loop_experiment.py --output-dir "$SCRATCH/exp-04"
```

This reruns the complete service-exposure feedback loop: reference,
incomplete and corrected models. It should report `46/46 expected outcome(s)
met`. Compare `"$SCRATCH/exp-04/condition-comparison.json"` with the
committed record in `output/experiments/exp-04-architectural-feedback-loop/`.

## 6. Demonstration 1: Service exposure and architectural feedback

Practitioner question: *which business processes are potentially exposed when
the Claims Administration application service degrades?*

| Step | Command (scratch output) | Inputs | Key outputs |
|---|---|---|---|
| Scoping, derivation, health evidence, exposure findings; controlled omission | `uv run --locked python run_experiment.py --output-dir "$SCRATCH/exp-01"` | `experiments/exp-01-removed-serving-relationship.yml`, `traversal-rules.yml`, `purpose_profiles/service_exposure.yml`, `bindings/service-monitor.yml`, `synthetic-logs/test-01-single-degradation.jsonl` | `{reference,experimental}-{selected-scope,dto-skeleton,evidence,interpretations}.json`, `baseline-comparison.json` |
| Discrepancy detection from invocation evidence, incl. scoping control | `uv run --locked python run_feedback_experiment.py --output-dir "$SCRATCH/exp-02"` | `bindings/process-tracing.yml`, `synthetic-logs/service-invocation*.jsonl`, `semantic_rules/service-invocation-to-serving.yml` | `*-dependency-interpretations.json`, `discrepancy-evaluation.json` |
| Evidence-aware eligibility and proposal validation | `uv run --locked python run_proposal_experiment.py --output-dir "$SCRATCH/exp-03"` | `proposal_policies/`, conflict/duplicate logs, `experiments/fixtures/alt-*.archimate` | `proposal-eligibility.json`, `architectural-change-proposals.json`, `proposal-validation-results.json` |
| Simulated review, revalidation, application, DTO reconstruction | `uv run --locked python run_feedback_loop_experiment.py --output-dir "$SCRATCH/exp-04"` | `experiments/exp-04-architectural-feedback-loop.yml` | `feedback/`, `corrected/corrected-ea-model.archimate`, `condition-comparison.json`, `feedback-loop-trace.json` |

exp-02 to exp-04 read the incomplete model committed in
`output/experiments/exp-01-removed-serving-relationship/`; they only read it.
Committed results: findings for 3 processes in the reference model and 2 in
the incomplete model. The omission is classified as
`potential_missing_relationship`, and one corrective proposal is generated.
After simulated acceptance and application, reconstruction restores the
third finding under unchanged evidence.
A step-by-step walkthrough of the individual pipeline activities is in
[docs/supervisor-demo.md](docs/supervisor-demo.md).

## 7. Demonstration 2: Process performance monitoring

Practitioner question: *which constituent processes of claims handling exhibit
prolonged execution durations under a configured threshold?*

| Step | Command (scratch output) | Key outputs |
|---|---|---|
| Composition-based scoping (Handle Claim) and ProcessExecution specification derivation | `uv run --locked python run_process_construction_experiment.py --output-dir "$SCRATCH/exp-05"` | `process-performance-{selected-scope,dto-skeleton}.json`, `cross-purpose-construction-comparison.md` |
| Lifecycle evidence, execution status and duration, threshold interpretation, operationalisation assessment | `uv run --locked python run_process_performance_experiment.py --output-dir "$SCRATCH/exp-06"` | `process-executions.json`, `performance-interpretations.json`, `operationalisation-assessment.json`, `performance-summary.md` |
| Analytical policy variation (Investigate thresholds A/B/C) | part of the consolidated evaluation (§8) | `policy-variation-results.json` |

Inputs: `traversal-rules-process-performance.yml`,
`purpose_profiles/process_performance.yml`, `bindings/process-lifecycle.yml`,
`synthetic-logs/process-lifecycle-*.jsonl` and
`performance_policies/process-performance-thresholds.yml`.

**Experiment 5 intentionally reports 27/28 and exits with status 1.** Its
historical expectations were written at Checkpoint 6A, when the declared
`process_performance` interpreter was not yet implemented (`not_implemented`).
The interpreter has since been implemented, so a construction-only call now
returns `missing_runtime_input`. The committed 6A record (28/28) is preserved
unchanged. The consolidated evaluation checks this single, intentional
difference with version-aware checks
(see [ARTIFACT.md §5](ARTIFACT.md#5-evaluation-integrity)).

## 8. Reproducing the evaluation

```sh
uv run --locked pytest
uv run --locked python run_cross_purpose_evaluation.py --output-dir "$SCRATCH/evaluation-cross-purpose"
# optional: force the historical baseline source (default: auto)
uv run --locked python run_cross_purpose_evaluation.py --baseline-source snapshot --output-dir "$SCRATCH/eval-snapshot"
```

**Historical baseline source:**
- `auto` (default) uses git when the historical commits are in this
  checkout, otherwise `research-baselines/`.
- `git` and `snapshot` force one source. Either can also be selected with the
  environment variable `DTO_BASELINE_SOURCE`, which the runner passes on to the
  experiment runners and the test suite.
- Every source is verified against `research-baselines/baseline-manifest.json`.
  An integrity mismatch, a missing snapshot or an undeclared path stops the
  evaluation. It is never treated as "file added" or "no difference".
- The source actually used is recorded under `historical_baselines` in
  `evaluation-environment.json`.
- Without git metadata, the base commit and working-tree status are recorded
  as unavailable, not as clean. The implementation is then identified by the
  sha256 of its current sources (`current_sources`).

The consolidated runner records the environment and reruns all six
experiments twice into temporary directories. It compares them with the
committed records, runs the test suite, re-evaluates the 59 Checkpoint 5
scenarios and writes its reports. Writing to `--output-dir` keeps the
committed record in `output/evaluation-cross-purpose/` intact. In a scratch
directory the runner warns that the hand-written `threats-to-validity.md` is
missing; this is expected.
**Do not rerun `run_research_evaluation.py` with its default output**: it
would replace the historical Checkpoint 5 record in `output/evaluation/`.

**Authoritative research records:** `output/evaluation-cross-purpose/`
(Checkpoint 6C, final), `output/evaluation/` (Checkpoint 5, historical) and
`output/experiments/exp-01…exp-06/`. The other files directly under
`output/` are development walkthrough outputs. Three of them
(`selected-scope.json`, `dto-skeleton.json`, `dto-skeleton-v1.1.json`) are
fixtures for the automated tests. The walkthrough commands in the development
history overwrite them unless given explicit output paths.

**Previously reported results** (committed 6C record, Python 3.14.6, macOS
arm64): 591 tests passed. All six experiments met their expected outcomes,
with exp-05's intentional, version-aware exception. 255/255 cross-purpose
checks and 59/59 Checkpoint 5 scenarios passed. Semantic traceability passed
68/68 checks for the feedback chain and 103 + 1 provenance checks for the
process performance chain, and all 13 forged inconsistencies were detected.

**Verified reproduction.** This was executed on the same machine as the 6C
record (macOS arm64, Python 3.14.6, uv 0.11.27, Archi 5.9.0), from a clean
committed candidate, in these isolated locations:
- a fresh full-history clone, evaluated twice;
- a ZIP archive of the commit, extracted with no git repository visible;
- a real `--depth 1` shallow clone, in auto and snapshot modes.

The results:
- **Scientific results:** all gave 255/255 cross-purpose checks, 59/59
  Checkpoint 5 scenarios, the same experiment outcomes (exp-05: 27/28, as
  intended), and the same requirement assessments and claims.
- **Byte-identical outputs:** the 17 scientific output files are identical
  across every location and identical to the committed 6C record. The two
  clean-clone runs are identical in every file.
- **Differences:** only provenance and the test count differ:
  - with git history: 637 tests passed (591 original + 46 baseline tests);
  - without the historical commits (ZIP, shallow clone): 632 passed and 2
    skipped (the two checks that compare snapshots with git), and 3
    git-parametrised variants are not generated.
- **Explicit git mode in a shallow clone** stops before any execution,
  because the history is missing.

**Without Archi** (simulated by pointing the evaluation at a non-existent
Archi path):
- the Archi check is recorded as skipped, not passed;
- scenario F1 becomes `passed_with_skipped_evidence` (58/59 passed);
- criterion REQ3.6 drops to *partially demonstrated*, which changes one
  claim's linked assessment;
- the REQ1–REQ5 overall assessments and all 255 checks are unchanged.

Details: [docs/standalone-artifact-assessment.md](docs/standalone-artifact-assessment.md#11-final-verification-phase-c).
Reproduction on another machine, OS (including Linux) or Python version has
not been evaluated.

**Environment dependence:** without Archi at the expected path, Archi
verification is recorded as *skipped*. Under the evaluation's assessment
rule, skipped evidence caps a linked criterion at *partially demonstrated*.
Results produced without Archi may therefore differ from the committed
record, independently of the baseline source. The evaluated implementation
provenance (commit, working-tree state) always differs from the record.

## 9. Research artefact guide

- [ARTIFACT.md](ARTIFACT.md): RQ1–RQ3 and F1–F5 mapped to activities,
  code, experiments, commands, fixtures, outputs and limitations; how the
  reported counts relate; and how the historical REQ1–REQ5 assessments relate
  to the paper.
- [output/evaluation-cross-purpose/research-evaluation-summary.md](output/evaluation-cross-purpose/research-evaluation-summary.md):
  final evaluation summary (Tables 1–8).
- [claims-evidence-matrix.md](output/evaluation-cross-purpose/claims-evidence-matrix.md),
  [threats-to-validity.md](output/evaluation-cross-purpose/threats-to-validity.md),
  [reuse-assessment.md](output/evaluation-cross-purpose/reuse-assessment.md).
- [docs/development-history.md](docs/development-history.md): the original
  development README (Checkpoints 1–6C), with full implementation detail.
- [docs/supervisor-demo.md](docs/supervisor-demo.md): a 20–25 minute live
  demonstration script.

## 10. Scope and limitations

- The evaluation uses **ArchiSurance, a fictional organisation**, and
  **synthetic operational observations** replayed at fixed times.
- **Two predefined DTO purposes** are evaluated. The second required
  purpose-specific implementation. Cross-purpose reuse does not establish
  unrestricted extensibility, and new operational or analytical semantics may
  require implementation extensions.
- **Architectural feedback** is demonstrated for service exposure monitoring
  only, for one operation (adding an ApplicationService → BusinessProcess
  Serving relationship). **Practitioner approval is simulated.** The
  feedback restores *analytical coverage*. It does not show that actual
  organisational performance improved.
- **Not evaluated:** continuous synchronisation with an operating
  organisation, near-real-time operationalisation (a potential extension),
  cross-organisation generalisability, organisational effectiveness and
  practitioner acceptance.
- **Not implemented:** forecasting, simulation, prescriptive architectural
  feedback, causal analysis and conflict resolution.
- Performance thresholds are illustrative, not validated service-level
  agreements. Reproduction on another OS, machine or Python version has not
  been evaluated. Further limitations are listed in
  [threats-to-validity.md](output/evaluation-cross-purpose/threats-to-validity.md)
  and in [ARTIFACT.md §7](ARTIFACT.md#7-limitations-by-claim).

## 11. Citation and licensing status

- **Citation:** citation metadata (authors, venue, identifiers) has not yet
  been finalised. Until then, please cite the paper by its title.
- **Software licence:** not yet granted. No licence file is included, so no
  reuse rights are granted at present. An open-source licence for the
  original software is under consideration. It would not cover third-party
  materials.
- **ArchiSurance model:** `ArchiSurance.archimate` ("ArchiSurance 3.1 Case
  Study (revised)") states *"Copyright (c) 2020, The Open Group. See document
  Y194 for the copyright notice"* and contains a diagram note attributed to
  Strategyzer.com under CC BY-SA 3.0. Derived models are also committed (see
  [ARTIFACT.md §8](ARTIFACT.md#8-third-party-material)). **Redistribution
  permission has not been confirmed.** No licence is asserted for these files.
