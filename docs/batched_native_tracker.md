# Batched native state tracker

`models.batched_native_tracker.BatchedNativeTracker` keeps the causal
Gaussian update at every PMU report while reducing how often the nonlinear
ANDES plant is projected to the posterior mean and relinearized. Use the same
constructor inputs as `NativeStateTracker`, plus `batch_size` (default in
the class is 2). A size of 1 gives reportwise projection and tangent refresh.

The plant is advanced at every report. At the start of each local epoch, its
native state and tangent define an affine anchor. After a native advance, the
offset is recomputed as `c = base_prediction - F @ base_anchor`; the
Gaussian mean then follows `F @ mean + c`. This preserves the posterior
correction around the nonlinear base trajectory instead of replacing that
correction with the plant state. Measurements use the current native
measurement plus the cached tangent applied to the difference between
posterior physical mean and base physical state, then add the colored-noise
and accepted instrument-bias terms.

At a batch boundary, `flush()` projects the current physical posterior into
the plant and evaluates a new tangent without changing Gaussian moments.
Queued electrical changes force a flush and tangent refresh at their stated
report boundary. Accepted input births and ends flush before changing the
input state. The `compare_births`, `compare_ends`, `commit_birth`, and
`commit_end` interfaces are inherited from `NativeStateTracker`.

Subclasses can extend `_input_maps` and `_sync_native_input` for additional
physical inputs. If an input's effect is already present in the nonlinear
plant base, override `_observation_offset` so its derivative is included in
the observation matrix but its posterior amplitude is not added a second time
as a direct observation bias. Each row retains the innovation, its covariance,
Kalman gain, and incoming torque template for streaming diagnostics.

This is a local-affine approximation to the nonlinear switched DAE. It does
not claim equivalence to per-report relinearization outside a linear or
affine regime. The contract tests compare against reportwise filtering on a
linear fake plant with missing PMU data, a mode switch, and a persistent
instrument-bias input; they are not seven-class accuracy results and do not
establish a runtime target for ANDES.
