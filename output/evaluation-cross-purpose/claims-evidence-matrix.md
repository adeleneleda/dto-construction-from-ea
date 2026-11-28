# Claims–evidence matrix (Checkpoint 6C)

Generated from `claims-evidence-matrix.json`. A claim's status is the weakest assessment among its criteria. The evaluation establishes technical feasibility and design knowledge under controlled conditions; novelty is to be positioned separately against related research.

## Supported (within the stated scope)

| Claim | Status | Criteria | Qualification |
|---|---|---|---|
| Purpose-specific DTO representations are constructed systematically from EA models through explicit construction specifications. | demonstrated within evaluated scope | REQ1.1, REQ1.4, REQ1.7 | Two purpose configurations on ArchiSurance; one environment. |
| Different operational representations (ServiceInstance, ProcessExecution) are derived from the same EA model. | demonstrated within evaluated scope | REQ1.7, REQ5.5 | Purpose and anchor change together. |
| The same purpose is reused for a different anchor without changing mechanisms. | demonstrated within evaluated scope | REQ5.3 | One additional anchor in the same model. |
| Construction mechanisms are reused across purposes. | demonstrated within evaluated scope | REQ5.7 | Profile schema and constructor were extended compatibly. |
| Operationalisation mechanisms are reused across purposes. | partially demonstrated | REQ2.9, REQ5.8 | Evidence management, orchestration and dispatch are shared; runtime semantics are purpose-specific. |
| Operational and analytical semantics remain purpose-specific under shared methodological responsibilities. | partially demonstrated | REQ2.9, REQ5.1 | Shown for two purposes. |
| Operational attributes are observed or derived, and derived values are established only from sufficient evidence. | demonstrated within evaluated scope | REQ2.8 | Lifecycle durations from event times; source-local identity. |
| Analytical policy is separable from operational facts. | demonstrated within evaluated scope | REQ5.9 | Threshold variation for one process. |
| Operationalisation is assessed per construction requirement, separately from the skeleton. | demonstrated within evaluated scope | REQ1.5, REQ2.10 | Rules per gap kind; synthetic scenarios. |
| Construction, interpretation and feedback are semantically traceable. | demonstrated within evaluated scope | REQ4.1, REQ4.3, REQ4.4, REQ4.6 | Main scenarios; withheld, refused and disputed cases not traced end to end. |
| Corrective architectural feedback is evidence-aware. | demonstrated within evaluated scope | REQ3.1, REQ3.2 | Service exposure, one semantic rule. |
| Accepted changes are revalidated at application time. | demonstrated within evaluated scope | REQ3.3, REQ3.5 | One supported operation. |
| Human-mediated architectural evolution informs DTO reconstruction. | partially demonstrated | REQ3.4, REQ3.6, REQ1.3 | Simulated review; controlled counterfactual replay. |

## Not supported by this evaluation

| Claim | Criteria | Reason |
|---|---|---|
| The method constructs DTOs for arbitrary purposes. | – | Two purposes were demonstrated; the second required new implementation. |
| The method generalises across organisations. | REQ5.4 | One fictional organisational model. |
| The DTO synchronises with live operations. | REQ2.6 | Synthetic observations replayed at fixed times. |
| Practitioners accept the interpretations or the feedback. | REQ2.7, REQ3.7 | No practitioner involvement; simulated review. |
| The performance thresholds are validated organisational standards. | – | Thresholds are illustrative. |
| The DTO explains causes of process delays. | – | Durations are compared with thresholds; no causal analysis. |
| The DTO improves organisational performance. | REQ3.7 | No deployment or organisational outcome measured. |
| The method is superior to other DTO construction methods. | – | No comparative evaluation. |
| The derived architectural scope is complete or optimal. | REQ1.6 | Scope adequacy not evaluated. |
| Corrective architectural feedback is reused across both purposes. | REQ3.8 | Feedback is implemented for service exposure only. |
