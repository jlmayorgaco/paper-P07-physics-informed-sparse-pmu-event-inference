"""Retrospective, affine-background profile score on each template's own support."""
from __future__ import annotations

import numpy as np
from scipy.signal import fftconvolve


def profile_curve(residual, available, shape, before, first):
    """Return one score per report. Only fully observed channels enter each window.

    The input coordinates have fixed per-channel innovation scaling. Removing a
    local affine trend is the same projection on observations and template.
    """
    size, channels = residual.shape
    length = len(shape)
    scores = np.full(size, -np.inf)
    if length > size:
        return scores
    if length < 3 or not 0 <= before < length or shape.shape[1] != channels:
        raise ValueError("invalid template support")
    time = np.linspace(-1., 1., length)
    basis, _ = np.linalg.qr(np.column_stack((np.ones(length), time)))
    signature = shape - basis @ (basis.T @ shape)
    missing = np.vstack((np.zeros((1, channels), dtype=int), (~available).cumsum(axis=0)))
    usable = missing[length:] == missing[:-length]
    dots = fftconvolve(residual, signature[::-1], axes=0, mode="valid")
    numerator = (dots * usable).sum(axis=1)
    energy = usable @ np.sum(signature**2, axis=0)
    starts = np.arange(len(energy)) + before
    eligible = (starts - before >= first) & (energy > 1e-12)
    scores[starts[eligible]] = .5 * np.maximum(0., numerator[eligible])**2 / energy[eligible]
    return scores


def neighborhood(curves, excluded, separation, radius, keep):
    """Rank only finite candidates supported at a given anchor."""
    ranked = []
    for identity, curve in curves.items():
        valid = np.isfinite(curve)
        if excluded is not None:
            valid[max(0, excluded-separation):excluded+separation+1] = False
        if valid.any():
            position = int(np.argmax(np.where(valid, curve, -np.inf)))
            ranked.append((float(curve[position]), position, identity))
    if not ranked:
        return None
    _, anchor, _ = min(ranked, key=lambda row: (-row[0], row[1], row[2]))
    ranked.clear()
    for identity, curve in curves.items():
        lo, hi = max(0, anchor-radius), min(len(curve), anchor+radius+1)
        if lo >= hi:
            continue
        indices = np.arange(lo, hi)
        valid = np.isfinite(curve[indices])
        if excluded is not None:
            valid &= np.abs(indices - excluded) > separation
        if valid.any():
            position = int(indices[np.argmax(np.where(valid, curve[indices], -np.inf))])
            ranked.append((float(curve[position]), position, identity))
    return anchor, sorted(ranked, key=lambda row: (-row[0], row[1], row[2]))[:keep]
