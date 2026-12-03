"""Exact trend-quotient projections for report-wise missing PMU data.

Coordinates are returned channel-major: each available spatial channel owns
its temporal null coordinates. This is a permutation of the legacy
time-major QNULL.T @ values[:, mask] representation when availability is
constant over the window.
"""
from __future__ import annotations

import hashlib
import numpy as np

SCALE = np.array([.0015, .0015, 5., .012], dtype=float)
PMU_COUNT = 8
CHANNEL_COUNT = 4
# Keep the historical 31-coordinate layout as the default. A fully wired
# synthetic observation may retain all 32 channels, including PMU 39 current
# phase; the reduced-basis adapters below support either feature ordering.
FULL_SPATIAL_32 = np.arange(PMU_COUNT * CHANNEL_COUNT)
FULL_SPATIAL_31 = np.delete(FULL_SPATIAL_32, 7 * CHANNEL_COUNT + 3)
FULL_SPATIAL = FULL_SPATIAL_31  # backwards-compatible public constant


def unwrap_available(raw, scale=SCALE, pattern=None):
    """Unwrap voltage/current angles over available samples, then scale.

    ``raw`` may be [L,8,4] or [L,8,5] (last field is availability). With four
    channels, pass the [L,8] report pattern explicitly to leave gaps out of
    the unwrap operation. Missing entries may be NaN and are left untouched.
    """
    x = np.asarray(raw, dtype=float)
    if x.ndim != 3 or x.shape[1] != 8 or x.shape[2] not in (4, 5):
        raise ValueError("raw must have shape [L,8,4] or [L,8,5]")
    if x.shape[2] == 5:
        available = x[..., 4] > .5
        if pattern is not None and not np.array_equal(available, np.asarray(pattern, dtype=bool)):
            raise ValueError("explicit pattern disagrees with raw availability field")
    elif pattern is None:
        available = np.ones(x.shape[:2], dtype=bool)
    else:
        available = np.asarray(pattern, dtype=bool)
        if available.shape != x.shape[:2]:
            raise ValueError("pattern must have shape [L,8]")
    factors = np.asarray(scale, dtype=float)
    if factors.shape != (4,) or np.any(~np.isfinite(factors)) or np.any(factors <= 0):
        raise ValueError("scale must contain four positive finite values")
    values = x[..., :4].copy()
    for pmu in range(8):
        ix = np.flatnonzero(available[:, pmu])
        if len(ix):
            values[ix, pmu, 1] = np.unwrap(values[ix, pmu, 1])
            current_phase = np.deg2rad(values[ix, pmu, 3])
            values[ix, pmu, 3] = np.rad2deg(np.unwrap(current_phase))
    return values / factors


def _trend_null(times: np.ndarray) -> np.ndarray:
    n = len(times)
    if n < 3:
        return np.empty((n, 0), dtype=float)
    t = np.asarray(times, dtype=float)
    t = t - t.mean()
    design = np.column_stack((np.ones(n), t))
    q = np.linalg.qr(design, mode="complete")[0]
    return q[:, 2:]


class AvailableProjection:
    """Trend-remove and project the actually available reports in a window.

    Parameters
    ----------
    pattern : bool array [L, 8]
        One bit per PMU report. Missing values are never imputed or zero-filled.
    length : int, optional
        Explicit horizon, at most 48 and equal to pattern length.
    excludephase39 : bool
        Exclude PMU 39 current phase. Defaults to the legacy 31-channel layout.
    """

    def __init__(self, pattern, length=None, excludephase39=True):
        p = np.asarray(pattern, dtype=bool)
        if p.ndim != 2 or p.shape[1] != PMU_COUNT or not 1 <= p.shape[0] <= 48:
            raise ValueError("pattern must have shape [L,8], 1 <= L <= 48")
        if length is not None and int(length) != len(p):
            raise ValueError("length must equal pattern horizon")
        self.length = int(len(p))
        self.pattern = p.copy()
        self.pattern.setflags(write=False)
        self.excludephase39 = bool(excludephase39)
        self.full_spatial = FULL_SPATIAL_31 if self.excludephase39 else FULL_SPATIAL_32
        self.feature_count = int(len(self.full_spatial))
        self._channels = []
        for pmu in range(PMU_COUNT):
            times = np.flatnonzero(p[:, pmu])
            if len(times) < 3:
                continue
            qnull = _trend_null(times)
            for channel in range(CHANNEL_COUNT):
                if self.excludephase39 and pmu == 7 and channel == 3:
                    continue
                self._channels.append((pmu, channel, times, qnull))
        self.active_pmus = tuple(sorted({pmu for pmu, _, _, _ in self._channels}))
        self.dimension = int(sum(q.shape[1] for _, _, _, q in self._channels))
        self.key = hashlib.sha256(
            b"available-projection-v1\0" + np.asarray(self.pattern, dtype=np.uint8).tobytes()
            + (b"\0excludephase39=1" if self.excludephase39 else b"\0excludephase39=0")
        ).hexdigest()

    def apply(self, values):
        """Return per-channel Q_j.T @ (raw[j,channel]/SCALE[channel])."""
        x = np.asarray(values, dtype=float)
        if x.shape != (self.length, PMU_COUNT, CHANNEL_COUNT):
            raise ValueError("values must have shape [L,8,4] matching pattern")
        scaled = unwrap_available(x, pattern=self.pattern)
        pieces = [q.T @ scaled[times, pmu, channel]
                  for pmu, channel, times, q in self._channels]
        if any(not np.isfinite(piece).all() for piece in pieces):
            raise ValueError("values at available projected coordinates must be finite")
        return np.concatenate(pieces) if pieces else np.empty((0,), dtype=float)

    def _project_raw_basis(self, raw_basis):
        # raw_basis: [L,31|32,r], with channels in the corresponding public
        # full-spatial order. A legacy 31-channel basis has zero support for
        # PMU 39 current phase when projected into a 32-channel observation.
        nfeatures = int(raw_basis.shape[1])
        if nfeatures == 31:
            basis_spatial = FULL_SPATIAL_31
        elif nfeatures == 32:
            basis_spatial = FULL_SPATIAL_32
        else:
            raise ValueError("raw basis must have 31 or 32 spatial features")
        pieces = []
        for pmu, channel, times, q in self._channels:
            full_coordinate = pmu * CHANNEL_COUNT + channel
            spatial = int(np.searchsorted(basis_spatial, full_coordinate))
            # Reduced signatures already live in standardized coordinates;
            # only observations in apply() receive the physical SCALE divide.
            if spatial < nfeatures and int(basis_spatial[spatial]) == full_coordinate:
                pieces.append(q.T @ raw_basis[times, spatial, :])
            else:
                pieces.append(np.zeros((q.shape[1], raw_basis.shape[-1]), dtype=float))
        return (np.concatenate(pieces, axis=0) if pieces else
                np.empty((0, raw_basis.shape[-1]), dtype=float))

    def basis_from_reduced(self, basis, Q48):
        """Map reduced basis [rank,46*features] to available trend coordinates.

        Fuse the Q48 lift and each channel's available-report projection as
        ``(Q_j.T @ Q48[times]) @ coefficients``. The small temporal transform
        is shared by the four channels on a PMU. Full 48-report channels have
        an identity transform (up to roundoff), so their coefficients can be
        copied without constructing a window-length basis tensor.
        """
        b, q48 = np.asarray(basis, dtype=float), np.asarray(Q48, dtype=float)
        if b.ndim != 2 or b.shape[1] not in (46 * 31, 46 * 32):
            raise ValueError("basis must have shape [rank,46*31] or [rank,46*32]")
        if q48.shape != (48, 46) or not np.isfinite(q48).all():
            raise ValueError("Q48 must be finite with shape [48,46]")
        if not np.allclose(q48.T @ q48, np.eye(46), rtol=1e-8, atol=1e-10):
            raise ValueError("Q48 columns must be orthonormal")
        nfeatures = b.shape[1] // 46
        basis_spatial = FULL_SPATIAL_31 if nfeatures == 31 else FULL_SPATIAL_32
        coefficients = b.T.reshape(46, nfeatures, b.shape[0])
        pieces = []
        transforms = {}
        for pmu, channel, times, qnull in self._channels:
            coordinate = pmu * CHANNEL_COUNT + channel
            spatial = int(np.searchsorted(basis_spatial, coordinate))
            if spatial >= nfeatures or int(basis_spatial[spatial]) != coordinate:
                pieces.append(np.zeros((qnull.shape[1], b.shape[0]), dtype=float))
                continue
            if pmu not in transforms:
                transforms[pmu] = qnull.T @ q48[times]
            transform = transforms[pmu]
            if transform.shape == (46, 46) and np.allclose(
                    transform, np.eye(46), rtol=0., atol=1e-12):
                pieces.append(coefficients[:, spatial, :].copy())
            else:
                pieces.append(transform @ coefficients[:, spatial, :])
        return (np.concatenate(pieces, axis=0) if pieces else
                np.empty((0, b.shape[0]), dtype=float))

    def from_reduced_vector(self, vector, Q48):
        """Lift one reduced 46*31 native load signature and project it."""
        s, q48 = np.asarray(vector, dtype=float), np.asarray(Q48, dtype=float)
        if s.shape not in ((46 * 31,), (46 * 32,)):
            raise ValueError("reduced vector must have shape [46*31] or [46*32]")
        if q48.shape != (48, 46) or not np.isfinite(q48).all():
            raise ValueError("Q48 must be finite with shape [48,46]")
        if not np.allclose(q48.T @ q48, np.eye(46), rtol=1e-8, atol=1e-10):
            raise ValueError("Q48 columns must be orthonormal")
        return self.basis_from_reduced(s[None, :], q48)[:, 0]
