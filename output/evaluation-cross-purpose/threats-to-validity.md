# Threats to validity and limitations (Checkpoint 6C)

Hand-written. Updates `output/evaluation/threats-to-validity.md` (Checkpoint 5)
for the cross-purpose evaluation. Each threat is labelled as a limitation of
the **method**, the **prototype** or the **evaluation design**. None is
presented as a general limitation of DTOs.

## Construct validity

- **Distinctness of the two purposes (evaluation design).** The purposes differ
  in organisational concern, anchor type, relationship semantics, operational
  entity, attribute kinds, observation contract and analytical capability.
  They share one EA model, and three of their elements. The comparison is
  meaningful for showing systematic construction under two configurations.
  It does not show that the purposes span the space of DTO purposes.
- **Reuse criteria (evaluation design).** Reuse is classified from byte
  comparison with the Checkpoint 5 commit and from the files actually executed
  on each purpose's path. Unchanged bytes do not establish that a component is
  reusable for every purpose. Executed files do not establish that every
  function in them is shared. A component may be "used" by both purposes
  through different functions; the responsibility table records this
  distinction.
- **Operationalisation assessment (method, prototype).** Configuration
  (configured, validated) is reported separately from evidence and from
  analytical coverage. The relevance rules are design decisions written per gap
  kind and per entity type. They have not been validated against how
  practitioners judge readiness.
- **Semantic traceability (evaluation design).** The checks recompute
  identifiers, durations, thresholds and aggregates, and compare referenced
  observations with the execution, process and time they are claimed to
  support. The negative controls are designed, not adversarially generated.
  Detection of thirteen forged inconsistencies does not establish detection of
  all inconsistencies.
- **Threshold-based performance (method).** Comparing completed durations with
  configured thresholds is one narrow operationalisation of "prolonged
  execution". It ignores waiting times, sequences, case context and causes.
  The thresholds are illustrative, not organisational standards.

## Internal validity

- **Controlled architectural omission (evaluation design).** The incomplete
  model is created by removing one known relationship. Real omissions may be
  less clean (see Checkpoint 5).
- **Synthetic observations (evaluation design).** Lifecycle, health and
  invocation observations were written for the experiments. Durations were
  chosen to be checked by hand, which makes the results easy to verify but not
  representative of real distributions.
- **Independently specified expectations (evaluation design).** Expectations
  were written before execution by the same researcher who implemented the
  artefact. Three expectations were corrected after their first execution and
  are disclosed:
  - the exp-06 execution count (9 → 8; an arithmetic slip, corrected during
    6B before the commit, so the original value survives only as a note in the
    specification);
  - the 6C replay metadata expectation. Retrospective metadata is attached
    only to executions that exist at the assessment time;
  - the 6C additional-anchor comparison. The Checkpoint 5 record embeds the
    fingerprints of mechanisms that were extended in WP2, so byte identity was
    the wrong expectation. Identity is now required except for those
    fingerprints, which must match the sources.
  Both 6C corrections keep the original expectation next to the corrected one
  in the specification. One further first-run failure was in the evaluation
  code, not an expectation: execution lists were compared in a fixed order.
- **Additional-anchor qualifications (evaluation design).** Inherited from
  Checkpoint 5: the anchor's scope was computed during selection, and one
  selection criterion was relaxed.
- **Purpose and anchor change together (evaluation design).** The
  cross-purpose comparison does not isolate the effect of purpose. Its result
  is systematic construction under two distinct purpose configurations.
- **Policy variation (evaluation design).** Only Investigate's threshold
  varies, through a process-specific override. The representation, evidence,
  binding and time are held constant and checked to be identical. The
  separation of policy from facts is shown for thresholds only.
- **Scenario-specific assumptions (prototype).** Source-local execution
  identity, one source per binding, event time as effective time, and
  source-reported ingestion time as knowledge time.
- **Historical interpreter comparison (evaluation design).** The 6B
  interpreter's behaviour for the safeguards is shown by loading its committed
  source next to the current runtime. Its imports resolve to the current
  versions of the unchanged modules.

## External validity

- One fictional organisational model (ArchiSurance). No other organisation was
  evaluated **(evaluation design)**.
- Two DTO purposes. The second required new purpose-specific implementation,
  so arbitrary-purpose construction is not supported **(method, prototype)**.
- Limited architectural semantics: four loadable element types, declared
  relationship types, direct relationships only **(prototype)**.
- Synthetic observations replayed at fixed times. No live deployment,
  streaming or synchronisation **(evaluation design, prototype)**.
- Simulated review. No practitioner evaluated the interpretations, the
  assessment or the feedback **(evaluation design)**.
- One corrective feedback operation, implemented for service exposure only.
  Corrective feedback reuse across purposes is not demonstrated
  **(prototype)**.

## Reliability and reproducibility

- **Determinism (evaluation design).** Experiments and evaluation sections
  were each run twice in one environment with byte-identical results. Other
  machines, operating systems and Python versions were not evaluated.
- **Versioned artefacts (evaluation design).** Configurations, fixtures, models
  and sources are fingerprinted in `evaluation-environment.json`. Historical
  records (Checkpoint 5, exp-05 as of 6A, exp-06 as of 6B) are preserved and
  compared, not overwritten.
- **Native model format (prototype).** Loading depends on the Archi
  `.archimate` format. Archi command-line verification depends on the local
  installation and is reported separately. Interactive GUI verification was
  not performed.
- **Source-reported ingestion time (prototype).** Knowledge time is the time
  reported by the source, not recorded by the runtime. A source that misreports
  it can move availability or conflicts in time.
- **Redelivery as conflict (prototype).** The evidence identity policy compares
  complete payloads. A redelivery of the same operational fact with changed
  delivery metadata becomes a conflict, which disputes the execution and
  removes its duration. This was demonstrated and documented, not redesigned.
- **Historical versus current expectations (evaluation design).** exp-05's
  dispatch expectation changed intentionally between 6A and 6B. It is evaluated
  by version-aware checks rather than reported as passing unchanged.
- **Retrospective metadata (prototype).** Replaying an earlier assessment
  after later evidence has been registered gives the same analytical
  conclusions. Record fingerprints and identifiers can still differ, because
  execution records list later-known evidence.
