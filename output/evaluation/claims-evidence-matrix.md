# Claims and evidence matrix

Generated from `claims-evidence-matrix.json`. A claim's status is the weakest assessment among its criteria. Claims with status *not evaluated* or *not demonstrated* are unsupported by this evaluation.

| Claim | Supporting evaluation | Status | Qualification |
|---|---|---|---|
| Purpose-specific representations are derived systematically from EA models through explicit construction specifications. | criteria REQ1.1, REQ1.2; scenarios A1, A2, A3, A8 | demonstrated within evaluated scope | One purpose profile and one traversal rule set on ArchiSurance. |
| Construction is repeatable and can be re-executed on an updated EA model. | criteria REQ1.3, REQ1.4; scenarios A4, A5, F3 | demonstrated within evaluated scope | One environment; one model update. |
| Unsatisfied construction requirements are made explicit. | criteria REQ1.5; scenarios A6 | partially demonstrated | Gaps are not marked resolved after binding. |
| Operational observations are integrated through validated bindings and interpreted in architectural context. | criteria REQ2.1, REQ2.2, REQ2.5; scenarios B1, B11, B12, B2, B3, B4, B7, B8, B9, C1, C2, C3 | demonstrated within evaluated scope | Two synthetic observation types; potential exposure, not disruption. |
| Duplicate, conflicting, insufficient and unresolvable evidence is handled explicitly. | criteria REQ2.3, REQ2.4; scenarios B10, B5, B6, C5, C6 | demonstrated within evaluated scope | Conflicts detected, not resolved. |
| Operational evidence can reveal potential architectural omissions, distinguished from scoping omissions. | criteria REQ3.1; scenarios C1, C2, C3, C4, C7 | demonstrated within evaluated scope | Predefined direct-relationship semantics; complete originating model available. |
| Corrective proposals are evidence-aware and withheld when not justified. | criteria REQ3.2, REQ3.3; scenarios D1, D10, D2, D3, D4, D5, D6, D7, D8, D9 | demonstrated within evaluated scope | Supported policy and evidence threshold, not empirically validated. |
| Architectural modification is human-mediated. | criteria REQ3.4; scenarios E1, E2, E3, E4, E5 | partially demonstrated | Mechanism demonstrated with a simulated review only. |
| Accepted feedback can safely update the EA model. | criteria REQ3.5; scenarios E10, E11, E12, E6, E7, E8, E9 | demonstrated within evaluated scope | One supported operation (add ServingRelationship ApplicationService -> BusinessProcess). |
| An updated EA model informs subsequent DTO reconstruction and restores analytical coverage. | criteria REQ3.6; scenarios F1, F2, F4, F5, F6, F7, F8, F9 | demonstrated within evaluated scope | Controlled counterfactual replay of the same evidence. |
| Feedback and reconstruction are traceable to evidence, specifications and decisions. | criteria REQ4.1, REQ4.2, REQ4.3, REQ4.4; scenarios A4, F10 | demonstrated within evaluated scope | Main feedback scenario. |
| Construction and interpretation mechanisms are reusable through configuration. | criteria REQ5.2, REQ5.3; scenarios A2, A3, A7, B10, D8, E7 | demonstrated within evaluated scope | Same purpose, same organisation, additional anchor. |
| The method generalises to other organisations. | criteria REQ5.4; scenarios – | not evaluated (unsupported) | Unsupported by this evaluation. |
| The method supports other DTO purposes. | criteria REQ5.5; scenarios – | not demonstrated (unsupported) | Architectural assessment only. |
| Practitioners accept the proposed feedback. | criteria REQ3.7; scenarios – | not evaluated (unsupported) | Unsupported; the review is simulated. |
| The DTO improves real organisational performance or operates continuously on live data. | criteria REQ2.6, REQ3.7; scenarios – | not evaluated (unsupported) | Unsupported. |
