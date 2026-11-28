# Process performance operationalisation (exp-06)

Generated from the experiment outputs. Synthetic observations; illustrative thresholds, not validated service-level agreements.

Main scenario at 2026-10-30T18:00:00Z: 8 executions, lifecycle {'complete': 7, 'incomplete': 1}, registration {'created': 16, 'duplicate': 1, 'conflict': 0}.

| Process | Known | Complete | Running | Unresolved / inconsistent / disputed | Mean (s) | Threshold (s) | Exceeding | Coverage |
|---|---|---|---|---|---|---|---|---|
| Pay (id-46294) | 1 | 1 | 0 | 0 / 0 / 0 | 1200.0 | 3600.0 (default) | 0/1 | observed |
| Investigate (id-46627) | 4 | 3 | 1 | 0 / 0 / 0 | 3900.0 | 3600.0 (default) | 1/3 | observed |
| Capture Information (id-46641) | 1 | 1 | 0 | 0 / 0 / 0 | 600.0 | 3600.0 (default) | 0/1 | observed |
| Notify Additional Stakeholders (id-46643) | 0 | 0 | 0 | 0 / 0 / 0 | insufficient_data | 3600.0 (default) | insufficient_data | no_observed_executions |
| Validate (id-46659) | 2 | 2 | 0 | 0 / 0 / 0 | 1800.0 | 1800.0 (process_specific) | 1/2 | observed |

| Execution | Duration (s) | Threshold (s) | Exceeds |
|---|---|---|---|
| pay/execution-001 | 1200.0 | 3600.0 | False |
| investigate/execution-001 | 2700.0 | 3600.0 | False |
| investigate/execution-002 | 3600.0 | 3600.0 | False |
| investigate/execution-003 | 5400.0 | 3600.0 | True |
| capture-information/execution-001 | 600.0 | 3600.0 | False |
| validate/execution-001 | 1200.0 | 1800.0 | False |
| validate/execution-002 | 2400.0 | 1800.0 | True |

Operationalisation assessment (information gaps and operational requirements):

- process-performance-main: {'configured_validated_no_evidence_observed': 2, 'supported_by_observed_evidence': 12}
- process-performance-start-only: {'configured_validated_no_evidence_observed': 9, 'evidence_insufficient': 1, 'supported_by_observed_evidence': 4}
- process-performance-no-events: {'configured_validated_no_evidence_observed': 14}
- process-performance-no-binding: {'unresolved_not_configured': 14}
- service-exposure: {'supported_by_observed_evidence': 4}

Evaluation: 58/58 expected outcomes met (`performance-evaluation.json`).
