# Native seven-class development results

This is a complete CAL replay of the native state/input successor of MET_BAYES_GRAFO.
It is not a new blind test, and it does not replace the primary article results.

The frozen run requested 120 records with 121 events.
It used FIFO delivery at 30 Hz on four declared physical CPU lanes, a 1.5-s deadline,
the TRAIN-fitted contextual process/observation parameters and decision cost C=1000.
All predictions were sealed before scoring. Failed rows remain in the denominators.

| Metric | Complete CAL result |
|---|---:|
| Detection | 88.43% |
| Family | 86.78% |
| Exact diagnosis | 86.78% |
| Macro-F1 | 76.02% |
| Extra declarations | 102 |
| Failed records | 3 |

| Class | Events | Detected in time | Correct family | Exact diagnosis |
|---|---:|---:|---:|---:|
| Fault | 22 | 22 | 20 | 20 |
| Line opening | 17 | 16 | 16 | 16 |
| Shaft-input pulse | 23 | 15 | 15 | 15 |
| PQ-load change | 16 | 11 | 11 | 11 |
| Missing PMU | 13 | 13 | 13 | 13 |
| Physical event + missing PMU | 17 | 17 | 17 | 17 |
| Magnitude corruption | 13 | 13 | 13 | 13 |

**The requested scientific target is unmet.** An earlier selected eight-case preflight
delivered eight timely exact diagnoses and zero extras; that result did not generalize
to the complete CAL cohort. Both attempts and the unsuccessful earlier preflights remain
in the [audit register](../reproducibility/native_seven_development/preflight_audit.json).

## Diagnosed mechanisms

- Five load cases had correct source, family and onset proposals, all at onset +10 reports,
  but were delivered after 51–61 reports rather than within 45. These are late declarations,
  not absent load proposals.
- Seven of the eight torque misses likewise have correct declarations delivered late.
  The remaining case fails the native state propagation before that torque starts.
- Rejected topology restoration and implausible compensating inputs concentrate many
  extras. A source-only audit also found that the manual native stepping path omits the
  producer’s connectivity check. Its impact on islanded buses and the local chart must
  be checked before those errors are absorbed into model-noise calibration.
- A proposed instantaneous-end helper initially assigned a positive Bayes factor to an
  observationally identical hypothesis because it relinearized only one branch. That
  diagnostic was refuted and never used for a reported reader score. The helper now
  enforces identical likelihoods in that case and remains outside the evaluated reader.

## Reproduction and scope

The [source/parameter manifest](../reproducibility/native_seven_development/calibration_context06/manifest.json),
[prediction ledger](../reproducibility/native_seven_development/calibration_context06/predictions.json),
[scores](../reproducibility/native_seven_development/calibration_context06/scores.json) and
[receipt](../reproducibility/native_seven_development/calibration_context06/receipt.json)
preserve this attempt. The source archive SHA is
`39b8fe0ebcc942799de683dacf08ba4fb5e21b70491ad54616b766d6b27b0ec8`.
The [reproduction guide](NATIVE_SEVEN_REPRODUCTION.md) gives the execution contract.

No new independent test seed was issued. Expanded ExtraTrees and CNN-F controls have
been fitted, but their new matched elapsed comparison is still pending. The article
retains its older 510-event primary comparison; the two cohorts must not be pooled.
