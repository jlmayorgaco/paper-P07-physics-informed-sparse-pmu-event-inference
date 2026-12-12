"""Forecast the no-torque trajectory after reconnection, using only the early PMU prefix."""
from copy import copy

import numpy as np
from scipy.signal import savgol_filter

from models.iekf_grid import NORMAL
from models.iekf_reader import diff
from models.paired_torque import LENGTH, START
from models.physical_profile import CHANNEL_SCALE

OPEN_FRAMES = 24
REFERENCE_FRAMES = 353
INERTIAS = np.linspace(.95, 1.22, 55)
MODES = ("physical", "references", "hybrid")


def values(report, start, stop):
    selected = report[start:stop]
    if selected.shape != (stop-start, 8, 5) or not (selected[:, :, 4] == 1).all():
        raise ValueError("incomplete PMU input")
    raw = selected[:,:,:4].astype(float).reshape(-1,32)
    if not np.isfinite(raw).all():
        raise ValueError("nonfinite PMU input")
    return raw


def reclosure_frame(report):
    first = 119
    raw = values(report, first, 280)
    jump = np.linalg.norm(diff(raw[1:],raw[:-1])/CHANNEL_SCALE,axis=1)
    # The two power-system switches are 24 reports apart in this case study.
    starts = np.arange(120, 255)
    ix = starts-first-1
    return int(starts[np.argmax(jump[ix]+jump[ix+OPEN_FRAMES])] + OPEN_FRAMES)


def measured_reference(report):
    release = reclosure_frame(report)
    start = release-OPEN_FRAMES-18
    raw = values(report, start, release+REFERENCE_FRAMES)
    relative = diff(raw, raw[0])/CHANNEL_SCALE
    trajectory = relative[OPEN_FRAMES+18:]-relative[:18].mean(axis=0)
    return savgol_filter(trajectory, 7, 2, axis=0)


def physical_recovery(grid, inertia):
    grid = copy(grid)
    grid.mass = grid.mass*inertia
    normal = grid.mode(NORMAL)
    opened = grid.mode((2,16,17))
    state = grid.x0.copy()
    initial = grid.measure(state, normal)[0]
    for _ in range(OPEN_FRAMES):
        state, _ = grid.step(state, opened)
    curve = []
    for _ in range(REFERENCE_FRAMES):
        curve.append(diff(grid.measure(state,normal)[0],initial)/CHANNEL_SCALE)
        state, _ = grid.step(state,normal)
    return np.array(curve)


def fit_bank(grid, knots, training):
    physical = np.stack([physical_recovery(grid, inertia) for inertia in INERTIAS])
    knot_ix = [np.abs(INERTIAS-knot).argmin() for knot in knots]
    if not np.allclose(INERTIAS[knot_ix],knots):
        raise ValueError("reference knots must be present in the physics bank")
    empirical = []
    counts = []
    for knot in knots:
        rows = [measured_reference(report) for inertia,report in training if np.isclose(inertia,knot)]
        if len(rows) < 2:
            raise ValueError("at least two independent references needed per knot")
        empirical.append(np.mean(rows,axis=0))
        counts.append(len(rows))
    empirical = np.stack(empirical)
    n = np.array(counts)[:,None,None]
    # A quarter-reference at zero discrepancy shrinks uncertain plant correction.
    discrepancy = n/(n+.25)*(empirical-physical[knot_ix])
    def interpolate(data):
        j = np.clip(np.searchsorted(knots,INERTIAS)-1,0,len(knots)-2)
        alpha = ((INERTIAS-knots[j])/(knots[j+1]-knots[j]))[:,None,None]
        return (1-alpha)*data[j] + alpha*data[j+1]
    return dict(physical=physical, references=interpolate(empirical),
                hybrid=physical+interpolate(discrepancy), counts=np.array(counts))


def forecast(report, bank, release):
    """Fit inertia index, offset per channel and one scale on frames strictly before START."""
    start = release+2
    raw = values(report,start,START)
    centered = diff(raw,raw[0])/CHANNEL_SCALE
    centered -= centered.mean(axis=0)
    candidates = bank[:,2:START-release]
    if candidates.shape[1] != len(centered) or len(centered)<18:
        raise ValueError("insufficient closed-line pre-torque history")
    candidates = candidates-candidates.mean(axis=1,keepdims=True)
    energy = np.einsum("itc,itc->i",candidates,candidates)
    product = np.einsum("itc,tc->i",candidates,centered)
    scale = np.clip(product/np.maximum(energy,1e-12), .25, 1.75)
    loss = (centered**2).sum() - 2*scale*product + scale**2*energy
    i = int(loss.argmin())
    # Use the identical 18-frame baseline as the observation operator.
    rel = START-release
    selected = bank[i, rel:rel+LENGTH] - bank[i,rel-18:rel].mean(axis=0)
    if selected.shape != (LENGTH,32):
        raise ValueError("incomplete counterfactual horizon")
    return scale[i]*selected, dict(inertia=float(INERTIAS[i]),scale=float(scale[i]),
                                   prefix_rmse=float(np.sqrt(max(0.,loss[i])/centered.size)))
