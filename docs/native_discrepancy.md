# Native model discrepancy calibration

This work evaluated whether a learned Gaussian residual model could extend the
existing 19-state PMU noise fit. It produced a tested fitting API and a TRAIN
diagnostic, but no discrepancy model is approved for observer integration yet.

## Initial open-loop diagnostic

Eight unique physical TRAIN parents were selected before replay: one single
event of code 1 and one of code 3 in each of blocks 0, 5, 10, and 15. Integrity
overlays, CAL, and blind data were excluded. Each record was replayed once at
its known TRAIN operating point and once at the causal load-scale estimate from
the first 24 current reports. All 16 solver replays converged; stored records
and seeds were not replaced.

The initial pooled fit used every report and subtracted the known 19-state
noise covariance. It is retained and marked failed at
`output/native_uncertainty_20261203/native_discrepancy_open_loop_failed.npz`.
That first run also had a current-angle conversion bug: PMU field 3 is stored in
degrees, but the conversion divided radians by a degree-based scale. Corrected
diagnostics from the saved open-loop traces are in
`segment_diagnostics_corrected_units.json`. Even after correcting those units,
normalized residual RMS is 46–122 during code 1 faults and 6.9–17.3 after
clearing, versus 0.62–0.64 beforehand. For code 3 torque records it is 1.17–1.72
while active and 0.67–0.76 after clearing. These open-loop figures measure
accumulated trajectory error, not one-step innovation noise for a conditioned
observer.

## State-conditioned one-step pilot

The exact stored TRAIN row 0 was recaptured with the existing state-reference
helper and matched its saved PMU record exactly. No new seed was drawn. A
current-angle raw-unit audit found no initial reference or terminal-polarity
offset: at sampled reports, producer and native complex current phase differed
by at most about 0.02 degrees after accounting for measurement noise. The
initially large pilot residual was caused by the radians/degrees conversion
bug described above.

The 8-parent one-step pilot remains a diagnostic only. It does not justify the
earlier claim that all same-state residuals were consistent with sensor noise.
The final balanced study uses 16 unique physical TRAIN parents (four per code,
codes 1–4; blocks 0, 5, 10, 15), with no overlays. Captured states were reused
for subsequent recalculation; no new seeds or ANDES recaptures were used for
the final lag-pair pass. All 16 parents completed and 3,867 one-step reports
were scored. Each stride-6 anchor contributes the forecasts from its preceding
and anchor report, yielding genuinely adjacent target pairs; event-edge
forecasts are also included. The fitted AR(1) used 1,941 adjacent report pairs,
distributed as 600 pre-event, 139 event-active, and 1,202 post-clear pairs.

The balanced residuals still show unexplained same-state errors: per-parent
normalized same-state RMS ranges are 0.672–4.383 (code 1), 0.712–6.098
(code 2), 0.665–3.858 (code 3), and 0.715–2.308 (code 4). Notably, some
code-1 pre-event and code-2 PMU39 current-angle residuals are much larger than
the calibrated sensor-noise scale. This means the fitted discrepancy model
may absorb operating-point or measurement-map mismatch. The V3 artifact is
therefore marked `diagnostic_review_only` and is not approved for observer
integration or CAL/blind evaluation. V2 is superseded because its AR estimate
had too few adjacent pairs (mostly event edges); V3 retains the frozen inputs
and state captures while recomputing the residual pairs.

The full-state captures for the 16 parents took about 117 seconds total
(about 7.3 seconds per parent, including replay and capture work). The V3
one-step pass reused those captures and completed without solver failures.
See `output/native_uncertainty_20261203/one_step_balanced_v3/one_step_manifest.json`
for source hashes, fit diagnostics, per-parent residuals, and pair coverage.

## API and covariance handling

`models/native_discrepancy.py` provides a utility to fit an equal-parent
Gaussian AR(1) residual process after subtracting calibrated sensor covariance
`H P Hᵀ + R` and lag-one covariance `H F P Hᵀ`. It projects the additional
covariance and innovation covariance to the PSD cone and constrains the
whitened transition singular values below 0.98. Its
`NativeDiscrepancy.augment(F,H,Q,R)` helper appends a 32-dimensional latent
measurement state while leaving the calibrated sensor `R` unchanged. This is
a mathematical interface; no fitted model from the failed pooled run should
be loaded into a detector.

Before considering integration, diagnose the large same-state residuals,
report coverage by physical family and event phase, and evaluate temporal
residual checks on TRAIN only. No CAL or blind scores were computed, no
detection threshold was tuned, and no existing noise fit or reader was changed.

## Baseline and readout alignment follow-up

The high code-2 same-state residual was traced to two different references.
Captured differential states are absolute states from the source operating
point, while an observer initialized at estimated load scale γ̂ starts at its
own operating point. For a diagnostic at one TRAIN profile, mapping each
captured free-state increment onto the inferred-γ initial state,
`ẑ(0) + z_source(k) − z_source(0)`, reduced same-state RMS from 6.098 to
0.622 and one-step RMS from 5.945 to 0.635. A control using the known TRAIN γ
gave 0.618 and 0.630. This is an approximate aligned-tangent comparison, not
an exact absolute hidden-state likelihood.

There is also a measurement-only line-current convention at switching edges.
The physical DAE line status is active for onset < k ≤ end, while the producer
reports zero current and zero relative current angle for onset ≤ k < end. The
observer now has a measurement-only `current_readout` override for this
interval; it leaves the physical line status and DAE dynamics unchanged.
Away from the edge, row 220 report 180 gives observed and predicted PMU6
current-magnitude residuals that differ by only 0.000155 normalized units.

The 16-parent aligned V4 TRAIN fit has no solver failures and retains the same
1,941 contiguous temporal pairs as V3. Code 2, 3, and 4 same-state RMS by
event phase are near the calibrated observation scale (approximately
0.61–0.71). Code 1 remains elevated while a fault is active (mean same-state
RMS 4.87; one-step RMS 4.16), so V4 remains `diagnostic_review_only` and is not
approved for CAL, blind, or observer integration. V3 is preserved unchanged.

The open-loop replay helper also had a unit conversion defect: its model
prediction was already normalized, but the conversion left voltage and
current magnitudes in physical units. `_prediction_to_model` now preserves
the normalized magnitudes and only unwraps phase channels; the corrected
round-trip is covered by a unit test. This helper is not used by V3 or V4.
