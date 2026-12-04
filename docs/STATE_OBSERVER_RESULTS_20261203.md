# State/input development results — 3 December 2026

The native state/input core is implemented. It has not replaced the evaluated
seven-class reader and is not eligible for the final blind freeze.

## Corrections established by the audit

- The initial 160-coordinate eigenanalysis construction did not describe a
  feasible nonlinear state chart. The complete algebraic consistency tangent
  has 20 constraints, giving 150 free coordinates at the audited operating
  point. A fixed chart retains generator angles/speeds and projects the
  dependent stabilizer coordinates and algebraic variables.
- The shaft-input derivative used an internal equation index. Direct
  differentiation of the global DAE residual identifies `GENROU.tm.a`, rows
  119–128, as the correct input map. The corrected one-report tangent differs
  from native ITM finite differences by 0.36–0.42% in state and 0.12–0.65% in
  PMU response over the three audited perturbation sizes. This is a local
  equilibrium check at one operating point.
- The export samples an electrical switching instant before applying the
  timed action. Using the opposite order created false shaft-input evidence:
  in the paired, supplied-mode diagnostic, the largest log evidence ratio
  fell from about 8.84 million to −2.63 at clearance, and from 1.42 million to
  −5.29 twelve reports later. These are selected conditional checks, not
  false-alarm rates.
- The state posterior can become singular under deterministic dynamics.
  Gaussian filtering and input integration now accept a PSD arrival
  covariance without artificial jitter; observed innovation covariances must
  remain positive definite.
- The input decoder retains every report-aligned onset, including the current
  sample. Decimating candidate times confused onset with source; excluding
  the current sample forced an early bias-onset estimate. Existing TRAIN
  amplitude moments are reused without recalibration on these cases.

## Conditional functional checks

The following are four previously inspected CAL views of **three** physical
parents. Two rows share the same simulated trajectory and noise. The decoder
receives PMU reports; startup load scale is inferred from their first 24
reports. Electrical mode/source/onset information is supplied to isolate the
continuous-state and shaft/instrument inference. Full states are used only by
the diagnostic scorer. The missing-PMU row tests masking and shaft-source
inference; it is not scored as a completed mixed-class diagnosis.

| Check | Input decision | Estimated onset / true onset | Estimated end / true end | Extra input declarations |
|---|---|---|---|---:|
| Shaft pulse | BUS31 | 221 / 221 | 276 / 276 | 1 |
| Same pulse with PMU loss | BUS31 | 221 / 221 | 276 / 276 | 0 |
| Fault, clearance, then shaft pulse | BUS34 | 434 / 434 | 496 / 496 | 0 |
| PMU magnitude corruption | PMU39 | 384 / 384 | 417 / 417 | 0 |

The three shaft declarations were published ten reports after onset; the
bias declaration was published at onset. Those are measurement-report delays,
not elapsed-time or queueing guarantees. The isolated pulse produced an
additional BUS39 declaration at report 243, with an inferred input of about
0.00875 p.u. That failure remains in the sealed ledger. Four correct inputs
and ends on selected profiles do not estimate seven-class macro-F1.

The final package is
[`reproducibility/state_observer_development/manifest.json`](../reproducibility/state_observer_development/manifest.json).
It includes the four functional outputs, fitted noise/operating banks, exact
extraction of the previously fitted amplitude moments, recapture receipts and
eight earlier unsuccessful attempts. Full state arrays can be regenerated
with `scripts/recapture_state_reference.py`; they are not extra independent
observations. `python scripts/verify_native_development.py` verifies the hashes
and recounts four correct inputs, four correct ends and one extra declaration.

## What prevents promotion

The extra BUS39 declaration shows that the continuation model remains too
confident about small physical residuals. Startup operating-point uncertainty
is estimated but not propagated, and physical model/discretization discrepancy
has not been calibrated on TRAIN. The next correction should represent those
uncertainties and test their predictive calibration, rather than increase the
decision cost to suppress this particular declaration.

The non-equilibrium flow tangent omits constraint-curvature terms; its effect
must be checked against the native map during recovery. The
[derivation](native_chart_derivation.md) identifies the omitted terms and a
possible efficient Hessian-vector calculation. No global optimality follows
from the Gaussian amplitude integral or the equilibrium tangent check.

Exact implementation optimizations reduced the quiet state-update median
from roughly 80 to 45–50 ms per report in these development runs. Input-window
comparisons add work. This still exceeds the 33.3-ms report interval, and the
startup replay, concurrency and declaration queue have not passed the
registered 1.5-second contract. A complete autonomous electrical/integrity
reader, full development evaluation, stronger matched controls and frozen
clock/robustness tests are still required.

No new blind seed was drawn. The primary article result remains 413/510 exact
diagnoses, macro-F1 0.794 and 100 extras. These development outputs do not
overwrite it or establish a new 0.96 result.
