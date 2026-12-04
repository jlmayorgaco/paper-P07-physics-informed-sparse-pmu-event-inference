"""Batched local-affine wrapper around the causal native state tracker.

The Gaussian filter still assimilates every PMU report.  The native nonlinear
plant is advanced every report, but its state correction and tangent refresh
are performed once per batch.  Within a batch, the plant trajectory anchors a
local affine prediction; this is an explicit approximation, not an exact EKF
for the switched nonlinear DAE.
"""
from __future__ import annotations

from time import perf_counter

import numpy as np
from scipy.linalg import block_diag

from models.native_state_tracker import NativeStateTracker


class BatchedNativeTracker(NativeStateTracker):
    """Assimilate every report and project/relinearize each ``batch_size`` reports."""

    def __init__(self, plant, noise_fit, current_center, *, batch_size=2, **kwargs):
        if int(batch_size) < 1:
            raise ValueError("batch_size must be a positive integer")
        self.batch_size = int(batch_size)
        self._batch_count = 0
        self._batch_lin = None
        self._native_amp_anchor = np.zeros(0)
        super().__init__(plant, noise_fit, current_center, **kwargs)
        self._refresh_tangent()

    def _refresh_tangent(self):
        """Project the posterior into the plant and start a fresh local epoch."""
        if self.inputs:
            self._sync_native_input()
        self._native_amp_anchor = self.filter.mean[self.np+self.nn:].copy()
        self.plant.set_state(self.filter.mean[:self.np])
        self._batch_lin = self.plant.linearize()
        self.previous_linearization = self._batch_lin
        self._batch_count = 0

    def flush(self):
        """End the current local-affine epoch without changing Gaussian moments."""
        if self._batch_count:
            self._refresh_tangent()

    def _augmented_transition(self, lin):
        F = block_diag(lin["F"], self.noise["F"], np.eye(len(self.inputs)))
        B, D = self._input_maps(lin)
        if self.inputs:
            F[:self.np, self.np+self.nn:] = B
        return F, D

    def _observation_offset(self, D):
        """Return direct instrument-bias offsets; subclasses may override."""
        offset = np.zeros(32)
        for j, item in enumerate(self.inputs):
            if item["code"] == 7:
                offset += D[:, j]*self.filter.mean[self.np+self.nn+j]
        return offset

    def _measurement_model(self, lin, D):
        """Local observation mean and Jacobian; subclasses can change coordinates."""
        H = np.column_stack((lin['H'], self.noise['H'], D))
        delta = self.filter.mean[:self.np]-self.plant.state()
        predicted = (self.plant.measurement()+lin['H']@delta
                     +self.noise['H']@self.filter.mean[self.np:self.np+self.nn]
                     +self._observation_offset(D))
        return H, predicted

    def _apply_queued_electrical(self, queue, *, flush=True):
        if not queue:
            return False
        # A mode switch changes both the native response and its local tangent.
        if flush:
            self.flush()
        for code, site, active, amplitude in queue:
            self.plant.apply_electrical(code, site, active=active, amplitude=amplitude)
        queue.clear()
        self._refresh_tangent()
        return True

    def step(self, report):
        """Assimilate one report while refreshing the native tangent by batch."""
        start = perf_counter()
        self.index += 1
        oldmean = self.filter.mean.copy()
        lin = self._batch_lin
        if lin is None:
            self._refresh_tangent()
            lin = self._batch_lin

        # Flush the prior epoch before the transition into a report whose
        # accepted electrical mode changes at that report.
        if self.pending_electrical:
            self.flush()
            lin = self._batch_lin

        gamma_in = None if not self.index else np.asarray(lin.get("Gamma")).copy()
        if self.index:
            F, D = self._augmented_transition(lin)
            base_before = self.plant.state()
            noise_before = oldmean[self.np:self.np+self.nn].copy()
            self.plant.advance(self.plant.dt)
            base_after = self.plant.state()
            base_prediction = np.r_[base_after,
                                    self.noise["F"]@noise_before,
                                    self._native_amp_anchor]
            # The native base holds the amplitudes installed at epoch refresh.
            # Center c on those amplitudes so a newly updated Gaussian mean is
            # still propagated through the input columns of F.
            base_anchor = np.r_[base_before, noise_before, self._native_amp_anchor]
            c = base_prediction-F@base_anchor
            self.filter.predict(F, self.Q, c)
        else:
            F, D, c = None, self._input_maps(lin)[1], None

        self._apply_queued_electrical(self.pending_electrical, flush=False)
        # Electrical changes refresh the tangent. Otherwise retain this batch's tangent.
        lin = self._batch_lin
        _, D = self._input_maps(lin)
        H, predicted_observation = self._measurement_model(lin, D)
        d = predicted_observation-H@self.filter.mean
        y, mask = self._observation(report, predicted_observation)
        prior_mean, prior_cov = self.filter.mean.copy(), self.filter.covariance.copy()
        log_before = self.filter.log_evidence
        fields = np.flatnonzero(mask)
        if self.assimilate:
            innovation, S, nis = self.filter.update(y, H, self.R, mask, d)
        else:
            innovation = y[fields]-predicted_observation[fields]
            S = H[fields]@prior_cov@H[fields].T+self.R[np.ix_(fields, fields)]
            nis = float(innovation@np.linalg.solve(S, innovation)) if len(fields) else np.nan
        gain = getattr(self.filter, 'last_gain', None) if self.assimilate else None
        if gain is None:
            gain = (prior_cov@H[fields].T@np.linalg.inv(S)
                    if len(fields) else np.zeros((self.n, 0)))

        self._batch_count += 1
        flush_now = self._batch_count >= self.batch_size or bool(self.pending_after_observation)
        if flush_now:
            self._refresh_tangent()
        row = dict(index=self.index, F=F, c=c, Q=self.Q, H=H, d=d, Y=y,
                   mask=mask, R=self.R, prior_mean=prior_mean, prior_cov=prior_cov,
                   Gamma=lin.get("Gamma"), Gamma_in=gamma_in,
                   innovation=innovation.copy(), innovation_covariance=S.copy(),
                   gain=gain, nis=float(nis), observed=int(mask.sum()),
                   log_evidence=self.filter.log_evidence-log_before,
                   state=self.filter.mean[:self.np].copy())
        # The outgoing input template uses the tangent valid for the next transition.
        row["Gamma"] = self._batch_lin["Gamma"].copy()
        self.rows.append(row)
        self._apply_queued_electrical(self.pending_after_observation)
        # after-observation mode switches define the outgoing (next report)
        # tangent; retain the incoming tangent separately as Gamma_in.
        row["Gamma"] = self._batch_lin["Gamma"].copy()
        elapsed = perf_counter()-start
        self.timings.append(elapsed)
        row["compute_seconds"] = elapsed
        return row

    def commit_birth(self, *args, **kwargs):
        self.flush()
        result = super().commit_birth(*args, **kwargs)
        self._batch_lin = self.previous_linearization
        self._batch_count = 0
        self._native_amp_anchor = self.filter.mean[self.np+self.nn:].copy()
        return result

    def commit_end(self, *args, **kwargs):
        self.flush()
        result = super().commit_end(*args, **kwargs)
        self._batch_lin = self.previous_linearization
        self._batch_count = 0
        self._native_amp_anchor = self.filter.mean[self.np+self.nn:].copy()
        return result
