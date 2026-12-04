# Cartesian current-error diagnostic

`models/phasor_error_coordinates.py` maps saved V4 polar current residuals to
complex current error coordinates. For observed current magnitude `A_o`, angle
`φ_o`, and normalized polar residuals `r_A`, `r_φ`, the reconstructed native
prediction is `A_p = A_o − 5 r_A` and `φ_p = φ_o − 0.012° r_φ`. The exact
normalized complex error is

`(A_o exp(jφ_o) − A_p exp(jφ_p)) / 5 A`.

The Jacobian used to push the calibrated 19-state sensor covariance into these
coordinates is evaluated at the predicted phasor. It uses normalized inputs
`(Δ|I|/5 A, Δφ/0.012°)` and normalized Cartesian outputs `(ΔI_re/5 A,
ΔI_im/5 A)`. C0 and C1 are averaged equally by parent; C1 only uses consecutive
target reports. Open-current placeholders are omitted from discrepancy fitting
for their two Cartesian coordinates, while known sensor covariance is retained
on valid rows.

The script `scripts/fit_phasor_error_coordinates.py` reads only the saved
baseline-aligned V4 TRAIN residuals and writes a review-only model and receipt
to `output/native_uncertainty_20261203/cartesian_v4_pmu/`. It does not call
ANDES or read CAL/blind data. In 42 code-1 active PMU39 samples, median
predicted current magnitude was 153 A; median absolute phase error was 0.173°,
while Cartesian complex-error RMS was 0.340 normalized (1.70 A). Across all
code-1 active PMUs the complex RMS was 0.614 normalized. This supports the
low-current phase-coordinate explanation for PMU39. The fitted covariance is
a development candidate; this diagnostic does not establish event accuracy,
delivery time or calibration on independent data.
