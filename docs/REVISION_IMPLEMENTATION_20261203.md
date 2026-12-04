# Revision implementation — 3 December 2026

This revision preserves the seven-class scope. It does not promote development diagnostics to blind results.

## Manuscript corrections completed

- Distinguished native constant-power ANDES loads from the fixed-admittance classical model used for the closed-form identities.
- Defined normalized voltage/current observations. Two current terminals are remote from their voltage channels; fixed polarity and phase offsets cancel in the normalized current angle. These records do not independently verify CT polarity or eight colocated devices.
- Added the executed local profile-loss derivation, variance-normalized torque score, shifted-onset veto, two-coefficient reclosure fit, and the parallel proposal/adjudication path.
- Limited optimality to the stated local objective or conditional reference model. The nonlinear moving-horizon reference is not relabeled as the evaluated seven-class solver.
- Kept the primary comparison, its alarm ledger and its training limitations. No general SOTA-superiority claim was added.
- Organized the README around one primary comparison, development successors, reproducibility commands and a separate evidence history.
- Compiled the 13-page article and inspected the figures/algorithm at final size. The protected event image and IEEE-39 diagram remain included, with all 16 protected hashes verified.

## Development work executed

| Item | Observed evidence | Interpretation |
|---|---|---|
| Expanded TRAIN | 359 views, 259 simulated parents | Integrity overlays are dependent views, not extra independent simulations |
| Corrected CAL | 120 views, 81 parents, 121 events | One mixed/physical duplicate label removed in a successor; input arrays unchanged |
| CNN-F fitting | 248 physical windows | Expanded matched-development control, not a blind SOTA result |
| Known-onset torque source diagnostic | 40/40 views ranked at the correct source with family/onset supplied | Local information is present; does not measure detection, false alarms or elapsed delivery |
| Earlier finite-covariance candidate, corrected CAL labels, C=10000 | 96/121 exact; macro-F1 0.817; 165 extras | Failed development operating point, not promoted |

The complete five-cost frontier is in [audit.json](../reproducibility/review_development/audit.json). Its predictions were sealed before the label correction; the audit verifies byte-identical signals and prediction seals before recounting. It preserves the uncorrected source artifacts. No test seed was drawn for this revision.

## Structural successor

The [shared-window decoder](shared_window_estimator.md) compares onset/source/PMU hypotheses on the same available data, integrates timing and positive amplitude priors, and conditions on accepted torque, bias and load history with finite covariance. It uses joint-label posterior odds and an immutable alarm ledger. Engineering checks found and corrected unsynchronized bias state, a finite-bias restoration sign error in the cache, and relative report indices being stored as absolute event times. A second attempt was rejected by its source-drift guard and remains preserved.

The first source-locked preflight completed four prespecified functional CAL profiles (five events). It delivered five detections, four correct families and three exact diagnoses, with 20 unmatched declarations. In the fault–torque record alone it produced 18 announcements for two events. These are selected engineering profiles, not a representative seven-class test; several classes are absent, so their all-class macro-F1 is not a population performance estimate. [First complete preflight record](../reproducibility/review_development/shared_window_preflight.json)

Enforcing the existing event contract improved the same four profiles: the pure and mixed torque cases each produce one correct declaration after their association aperture closes. The whole preflight has five detections, five correct families, four exact diagnoses and 17 extras. Bias endpoints now respect the declared 20–60-report duration support, but two bias duplicates and 15 post-fault unmatched calls remain. No operating threshold was changed (C=1000 in both checks). [Support-consistent preflight](../reproducibility/review_development/shared_window_support_preflight.json)

The successor was **not promoted** and no new blind seed was issued. The failure persists despite correcting the local likelihood and timing bookkeeping. Its history has finite torque/bias/load responses but no observation-conditioned posterior for the actual post-fault machine state; a generic free-motion covariance cannot replace that trajectory-specific state mean. Estimating that state through the accepted electrical switch and clearance is the next structural requirement. An association window must also close before a pure torque declaration can rule out a shortly following PMU loss. This causal limitation must be derived from the mixed-event definition, rather than hidden by rewriting an already published alarm.

The [positive-amplitude derivation](positive_gaussian_derivation.md), independent quadrature checks, availability projections and shared-window contract tests support the implementation. Unit tests do not establish diagnosis accuracy.

## Requirements still open

The next [native state/input development](STATE_OBSERVER_RESULTS_20261203.md)
corrected the DAE state chart, global torque-input addresses, switching-sample
phase and singular arrival covariance. Four selected conditional input checks
now identify their input/source and end, with one extra declaration. Electrical
modes are supplied, elapsed delivery is unqualified, and the complete seven-
class successor has not been promoted. The new receipts preserve unsuccessful
attempts and do not supersede the primary results.

The submission gate remains negative: eight requirements are partial, three are open and three are closed. Remaining scientific evidence includes frozen elapsed-time seven-class performance of the successor and stronger controls, controlled plant/measurement mismatch, prior sensitivity, longer normal/recovery exposure, and a clearer generation-event scope beyond finite shaft-input pulses. The measurement operator must also be independently calibrated before deployment on producer data.

The released primary result remains 413/510 exact, macro-F1 0.794 and 100 unmatched declarations. Its scores were not overwritten by the new fit, diagnostics, or manuscript edits.
