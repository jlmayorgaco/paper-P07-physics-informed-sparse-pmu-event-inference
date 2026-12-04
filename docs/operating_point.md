# Causal load operating-point estimate

`models.operating_point` estimates one common scalar multiplier for the native
constant-power PQ loads from only the first 24 reports. It does not accept the
campaign's `condition.load_scale`; that field is used only after estimation in
the four-row development diagnostic.

## Reference bank

`build_operating_point_bank()` creates seven IEEE-39 ANDES references at
`gamma = {0.94, 0.96, 0.98, 1.00, 1.02, 1.04, 1.06}`. Each point runs the
native PQ power flow, scales its solved P and Q setpoints by gamma, resolves
the power flow, then calls `TDS.init()`. It does not schedule an event and does
not call `TDS.run()`. The bank receipt records the ANDES version and SHA-256
hashes of the case, terminal map, stochastic calibration, calibration source,
and the fitted TRAIN noise model. The NPZ stores the mapped complex initial
voltage/current, the initialized 220-coordinate DAE state and names, the
current magnitudes, and the fixed channel centers.

The eight current channels follow PMU bus order `{2,5,6,10,19,22,29,39}` and
the calibrated terminal operators. Current-magnitude measurements are
`|I| + center`; voltage magnitude and phase observations are relative to the
record's initial value. Therefore this estimator uses current magnitudes after
subtracting the calibrated centers. It assumes the calibrated terminal map and
current-center metadata are correct.

## GLS fit and uncertainty

For the first 24 reports, it computes the eight-channel current mean and fits a
natural cubic interpolation through the bank references. Bounded generalized
least squares uses the covariance of a 24-report mean from the 19-state
TRAIN-fitted noise model. The covariance includes all lags of the first nine
current-magnitude latent states and the white measurement term, then converts
standardized units to A² using the stored channel scales. It is not an IID
sample-mean approximation.

The returned conditional variance is the local one-parameter GLS inverse
information, `(Jᵀ Σ⁻¹ J)⁻¹`. It is conditional on the bank, centers, and fitted
noise model: it omits uncertainty in those quantities and interpolation error.
The residual chi-square is a diagnostic, not a goodness-of-fit guarantee for
all physical conditions. Inputs outside the bank range are not extrapolated;
the fit is bounded to `[0.94, 1.06]` and flags estimates at a boundary.

## Development smoke

`output/state_input_observer_20261203/operating_point_smoke.json` records
diagnostic fits on CAL rows 2, 86, 3, and 13 using the first 24 reports only.
Rows 2 and 3 share a parent and consequently give identical prefix estimates.
The comparison to design gamma is reported after fitting; it is not an input to
the estimator. This smoke is not an independent validation result and does not
use blind data.

## Interface

```python
from models.operating_point import (
    build_operating_point_bank,
    load_operating_point_bank,
    estimate_load_scale,
)

bank = load_operating_point_bank("output/state_input_observer_20261203/operating_point_bank.npz")
estimate = estimate_load_scale(first24[..., 2], bank)
```

Pass the current-magnitude field from a raw window, for example
`raw[:24, :, 2]`. The estimator requires shape `[24,8]` and the channel center
must still be present.
