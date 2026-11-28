# Requirements assessment

Generated from `requirements-assessment.json`. Assessments are declared per criterion with a rationale and are downgraded to FAILED if executed evidence fails. There is no score.

| Requirement | Assessment | Criteria by assessment |
|---|---|---|
| REQ1 Systematic and repeatable construction | demonstrated within evaluated scope | not evaluated: REQ1.6; partially demonstrated: REQ1.5; demonstrated within evaluated scope: REQ1.1, REQ1.2, REQ1.3, REQ1.4 |
| REQ2 Operational integration and interpretation | demonstrated within evaluated scope | not evaluated: REQ2.6, REQ2.7; demonstrated within evaluated scope: REQ2.1, REQ2.2, REQ2.3, REQ2.4, REQ2.5 |
| REQ3 Architectural feedback | demonstrated within evaluated scope | not evaluated: REQ3.7; partially demonstrated: REQ3.4; demonstrated within evaluated scope: REQ3.1, REQ3.2, REQ3.3, REQ3.5, REQ3.6 |
| REQ4 Traceability | demonstrated within evaluated scope | partially demonstrated: REQ4.5; demonstrated within evaluated scope: REQ4.1, REQ4.2, REQ4.3, REQ4.4 |
| REQ5 Configurability, reuse and extensibility | partially demonstrated | not demonstrated: REQ5.5, REQ5.6; not evaluated: REQ5.4; partially demonstrated: REQ5.1; demonstrated within evaluated scope: REQ5.2, REQ5.3 |

## REQ1 — Systematic and repeatable construction: demonstrated within evaluated scope

Construction from explicit specifications, sensitivity to architectural knowledge and scope configuration, reconstruction and determinism are shown by executed evidence for the service exposure purpose on ArchiSurance. Gap reporting is partial and scope adequacy is not evaluated.

| Criterion | Question | Assessment | Evidence | Scenarios | Limitations |
|---|---|---|---|---|---|
| REQ1.1 | Are scope and digital model derived from explicit specifications rather than manual selection? | demonstrated within evaluated scope | all linked scenarios passed | A1, A8 | One purpose profile and one rule set; only four element types can be loaded into a scope. |
| REQ1.2 | Does the derived representation follow changes in architectural knowledge and scoping configuration? | demonstrated within evaluated scope | all linked scenarios passed | A2, A3 | Two controlled variations of one model. |
| REQ1.3 | Can the representation be reconstructed from an updated EA model without manual patching? | demonstrated within evaluated scope | all linked scenarios passed | A4, F3 | One update of one relationship. |
| REQ1.4 | Is construction deterministic under equivalent inputs? | demonstrated within evaluated scope | all linked scenarios passed | A5 | One environment; no cross-platform reproduction. |
| REQ1.5 | Are unsatisfied construction requirements identified? | partially demonstrated | all linked scenarios passed | A6 | Binding requirements are always reported as unresolved gaps in the skeleton, even after bindings have been validated; there is no step that marks a gap as resolved, so gaps describe the skeleton at construction time only. |
| REQ1.6 | Is the selected scope adequate or optimal for the purpose? | not evaluated | no executed evidence (inspection or not observable) | – | Correct execution of traversal rules is not evidence of adequate or optimal scoping. |

## REQ2 — Operational integration and interpretation: demonstrated within evaluated scope

Bindings, observation validation, state assertions, temporal handling, duplicates, conflicts, identity resolution and two interpreters are shown by executed evidence for two synthetic observation types. Real operational data, continuous operation and practitioner usefulness are not evaluated.

| Criterion | Question | Assessment | Evidence | Scenarios | Limitations |
|---|---|---|---|---|---|
| REQ2.1 | Are operational observations integrated only through validated bindings? | demonstrated within evaluated scope | all linked scenarios passed | B1, B8, B9 | Two event contracts (status transition, interaction observation). |
| REQ2.2 | Are observations, state assertions and interpretations kept distinct and temporally consistent? | demonstrated within evaluated scope | all linked scenarios passed | B1, B3, B4, B7 | Times are source-reported; there is no independently recorded reception time. |
| REQ2.3 | Are duplicate, conflicting and insufficient evidence handled explicitly? | demonstrated within evaluated scope | all linked scenarios passed | B5, B6, C5 | Conflicts are detected, never resolved. |
| REQ2.4 | Are operational identities resolved explicitly, including failures? | demonstrated within evaluated scope | all linked scenarios passed | B10, C6 | Mappings are configured by hand and reviewed only for synthetic tests. |
| REQ2.5 | Do interpretations place observations in architectural context without overclaiming? | demonstrated within evaluated scope | all linked scenarios passed | B2, B12, C1, C2, C3, B11 | Two interpreters with fixed semantics; only direct relationships. |
| REQ2.6 | Does the DTO operate continuously on real operational data? | not evaluated | no executed evidence (inspection or not observable) | – | Synthetic logs replayed at fixed analytical times; no streaming, synchronisation or state migration. |
| REQ2.7 | Are the interpretations meaningful to practitioners? | not evaluated | no executed evidence (inspection or not observable) | – | No practitioner involvement. |

## REQ3 — Architectural feedback: demonstrated within evaluated scope

The connected exp-01 to exp-04 narrative shows detection, evidence-aware eligibility, validation, explicit (simulated) review, revalidated application, reconstruction and restored coverage for one supported corrective operation. Human mediation is demonstrated as a mechanism only; practitioner acceptance and organisational effect are not evaluated.

| Criterion | Question | Assessment | Evidence | Scenarios | Limitations |
|---|---|---|---|---|---|
| REQ3.1 | Can operational evidence reveal potential architectural omissions and distinguish them from scoping omissions? | demonstrated within evaluated scope | all linked scenarios passed | C1, C2, C3, C4, C7 | One semantic rule (invocation -> direct Serving) and two alternative patterns; requires access to the complete originating model. |
| REQ3.2 | Are proposals generated only when the evidence and architecture justify one? | demonstrated within evaluated scope | all linked scenarios passed | D1, D2, D3, D4, D5, D6, D7, D10 | The evidence threshold is a design choice, not empirically validated. |
| REQ3.3 | Is a proposal revalidated when its context changes? | demonstrated within evaluated scope | all linked scenarios passed | D8, D9 | Structural, evidential and provenance checks only; no semantic appropriateness. |
| REQ3.4 | Is architectural modification human-mediated? | partially demonstrated | all linked scenarios passed | E1, E2, E3, E4, E5 | The authorisation mechanism is demonstrated, but the review is simulated by the experiment; no practitioner made or assessed a decision, and reviewer authenticity is not established. |
| REQ3.5 | Is an accepted change applied safely? | demonstrated within evaluated scope | all linked scenarios passed | E6, E7, E8, E9, E10, E11, E12 | One supported operation; no concurrency control. |
| REQ3.6 | Does the feedback close the loop? | demonstrated within evaluated scope | all linked scenarios passed | F1, F2, F4, F5, F6, F7, F8, F9 | Controlled counterfactual replay; the corrected model is not claimed to represent the organisation at the observation time. |
| REQ3.7 | Do practitioners accept the feedback, and does it improve the organisation? | not evaluated | no executed evidence (inspection or not observable) | – | Simulated review; fictional organisation; no deployment. |

## REQ4 — Traceability: demonstrated within evaluated scope

For the main feedback scenario, every backward and forward reference is present, resolves, is semantically consistent and its decisions are reproduced from their inputs; forged inconsistencies are detected. Traceability of other operations is not evaluated end to end.

| Criterion | Question | Assessment | Evidence | Scenarios | Limitations |
|---|---|---|---|---|---|
| REQ4.1 | Can the applied relationship be traced back to the evidence that motivated it? | demonstrated within evaluated scope | all linked scenarios passed | F10 | The main scenario only. |
| REQ4.2 | Can the applied change be traced forward to the restored interpretations? | demonstrated within evaluated scope | all linked scenarios passed | F10 | The main scenario only. |
| REQ4.3 | Are inconsistent references detected, not merely accepted because an identifier exists? | demonstrated within evaluated scope | all linked scenarios passed | F10 | Six designed controls; not an exhaustive adversarial evaluation. |
| REQ4.4 | Can the referenced decisions be reproduced from their inputs? | demonstrated within evaluated scope | all linked scenarios passed | A4, F10 | Reproduced in the same environment. |
| REQ4.5 | Is traceability ensured across every prototype operation? | partially demonstrated | all linked scenarios passed | D10, E12 | Withheld and refused cases are retained with reasons and references but are not traced end to end; other purposes are not evaluated. |

## REQ5 — Configurability, reuse and extensibility: partially demonstrated

Configuration variation is effective and the construction and health mechanisms are reused unchanged for a second anchor. Reuse across organisations and purposes, and extension to other observation types or feedback operations, are assessed by inspection only, and several hardcoded assumptions limit them.

| Criterion | Question | Assessment | Evidence | Scenarios | Limitations |
|---|---|---|---|---|---|
| REQ5.1 | Are reusable mechanisms separated from purpose- and organisation-specific specifications? | partially demonstrated | no executed evidence (inspection or not observable) | – | Construction and evidence management are generic within their semantics; interpreters fix their element and relationship types and attribute, and several contracts and supported types are code constants. |
| REQ5.2 | Do configuration changes take effect, and are they detected? | demonstrated within evaluated scope | all linked scenarios passed | A3, A2, D8, E7, B10 | Model variation alone is not evidence of cross-purpose reuse. |
| REQ5.3 | Can the same purpose be reused for another anchor without changing mechanisms? | demonstrated within evaluated scope | all linked scenarios passed | A7 | One additional anchor in the same model; same observation type. |
| REQ5.4 | Can the same purpose be applied to another organisation's EA model? | not evaluated | no executed evidence (inspection or not observable) | – | Only ArchiSurance (and two hand-written fixtures reusing its ids) were used. |
| REQ5.5 | Can another DTO purpose be supported? | not demonstrated | no executed evidence (inspection or not observable) | – | Architectural assessment only (configurability-and-reuse.md); requires a new interpreter and likely new observation types. |
| REQ5.6 | Can other observation types, semantic rules or feedback operations be added? | not demonstrated | no executed evidence (inspection or not observable) | – | Contracts, evidence kinds, feedback types and operations are code constants; extension requires implementation. |
