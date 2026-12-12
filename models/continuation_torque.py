"""Prefix-only forecasts of post-switch recovery and a common sparse-PMU torque likelihood."""
from copy import copy

import numpy as np
from scipy.linalg import eigh
from scipy.optimize import minimize
from scipy.signal import savgol_filter

from models import heldout_line_torque as m
from models.physical_profile import CHANNEL_SCALE

LINES = (*m.LINES, (26, 29))
ARMS = ("references", "post_data", "post_physics")
NAMES = ("spatial_data", "temporal_data", "spatial_physics", "temporal_physics")


def time_basis(curves):
    # Each terminal/channel trajectory contributes on its own amplitude scale.
    x = curves.transpose(0, 2, 1).reshape(-1, m.REC)
    x = x / np.maximum(np.sqrt(np.mean(x*x, axis=1, keepdims=True)), .15)
    _, vec = eigh(x.T @ x, subset_by_index=(m.REC-6, m.REC-1))
    return vec.T[::-1] * np.sqrt(m.REC)


def empirical_basis(reports):
    paths = []
    for report in reports:
        y, mask = m.coordinates(report)
        start = m.switch(y[:m.START], mask[:m.START])[0]+24
        x = y[start:start+m.REC]
        if len(x) != m.REC or not mask[start:start+m.REC].all():
            raise ValueError("development basis needs complete full-view control paths")
        x = savgol_filter(x, 7, 2, axis=0)
        paths.append(x-x[:18].mean(axis=0))
    curves = np.stack(paths)
    flat = curves.reshape(len(paths), -1)
    _, _, vt = np.linalg.svd(flat, full_matrices=False)
    scale = np.linalg.norm(flat @ vt[:8].T, axis=0) / np.sqrt(len(paths))
    return (vt[:8]*scale[:, None]).reshape(-1, m.REC, 32), time_basis(curves)


def physical_basis(grid, model):
    extra = []
    for mass in m.MASSES:
        g = copy(grid)
        g.mass = grid.mass*mass
        extra.append(m.native_curve(g, g.mode((2, *LINES[-1])), 24, 24+m.REC))
    physical = np.concatenate((model["phys_bg"], np.array(extra)[None, :, 24:]))
    jumps = np.vstack((model["jumps"], extra[1][0]))
    return dict(physical=physical, jumps=jumps, physical_time=np.stack([time_basis(p) for p in physical]))


def temporal_forecast(basis, y, valid):
    n = len(y)
    result = np.zeros((basis.shape[1], y.shape[1]))
    for used in np.unique(valid[2:].T, axis=0):
        if not np.any(used):
            continue
        columns = np.flatnonzero((valid[2:].T == used).all(axis=1))
        x = basis[:, 2:n][:, used]
        z = y[2:][used][:, columns]
        xm, zm = x.mean(axis=1, keepdims=True), z.mean(axis=0)
        x = x-xm
        coefs = np.linalg.solve(x@x.T + 3*np.eye(len(basis)), x@(z-zm))
        result[:, columns] = (basis-xm).T@coefs + zm
    return result


def forecasts(y, mask, fixed, space, time, physics):
    """Only the first START rows may be passed. Returns the lag row plus the entire future."""
    if y.shape != (m.START, 32) or mask.shape != y.shape:
        raise ValueError("recovery input must end exactly at prefix")
    start, score = m.switch(y, mask)
    if score <= fixed["switch_threshold"]:
        return np.zeros((5, m.STOP-m.START+1, 32)), None
    release = start+24
    local, valid = y[release:], mask[release:]
    end = len(local)
    seen = mask[start-1] & mask[start]
    atlas = physics["jumps"][:, seen]
    cosine = (atlas@(y[start]-y[start-1])[seen])/np.maximum(np.linalg.norm(atlas, axis=1), 1e-9)
    line = int(np.argmax(cosine))
    extended = np.concatenate((space, physics["physical"][line]/np.sqrt(3.)))
    def fit(basis):
        return m.project_background(basis, local, valid, slice(2, end))
    candidates = [fit(fixed["bg"]), fit(space), temporal_forecast(time, local, valid),
                  fit(extended), temporal_forecast(physics["physical_time"][line], local, valid)]
    # Each extrapolation has its own fitted terminal offsets. Anchoring uses prefix masks only.
    count = np.maximum(valid[-18:].sum(axis=0), 1)
    paths = [p[end-1:m.STOP-release] - (p[end-18:end]*valid[-18:]).sum(axis=0)/count for p in candidates]
    return np.stack(paths), list(LINES[line])


def innovations(y, mask):
    curve = m.centered(y, mask, slice(m.START-18, m.START))[m.START-1:m.STOP]
    valid = mask[m.START:m.STOP] & mask[m.START-1:m.STOP-1]
    return curve[1:]-m.AR*curve[:-1], valid


def gram(errors, valid, cov):
    result = np.zeros((len(errors), len(errors)))
    for active in np.unique(valid, axis=0):
        if not active.any():
            continue
        W = np.linalg.inv(cov[np.ix_(active, active)])
        q = (np.tile([0., 1., 0., 180/np.pi], 8)/CHANNEL_SCALE)[active]
        v = W@q
        if q@v > 0:
            W -= np.outer(v, v)/(q@v)
        E = errors[:, (valid==active).all(axis=1)][:, :, active]
        result += np.einsum("itc,jtc->ij", E@W, E)
    return result


def learn_weights(G, count):
    G = G[:count, :count]
    ref = np.eye(count)[0]
    def loss(w):
        d = w-ref
        return w@G@w + .005*(d@d), 2*(G@w+.005*d)
    sol = minimize(loss, ref, jac=True, method="SLSQP", bounds=[(0., 1.)]*count,
                   constraints=[dict(type="eq", fun=lambda w: w.sum()-1, jac=lambda w: np.ones(count))],
                   options=dict(ftol=1e-12, maxiter=250))
    if not sol.success:
        raise ArithmeticError(sol.message)
    w = np.clip(sol.x, 0, 1)
    return w/w.sum()


def read_record(report, reader, bank):
    y, mask = m.coordinates(report)
    paths, line = forecasts(y[:m.START], mask[:m.START], reader.model, bank["space"], bank["time"], bank)
    forecasts_ar = paths[:, 1:]-m.AR*paths[:, :-1]
    obs, valid = innovations(y, mask)
    errors = obs-np.stack([forecasts_ar[0], np.einsum("i,itc->tc", bank["data_w"], forecasts_ar[1:3]),
                           np.einsum("i,itc->tc", bank["phys_w"], forecasts_ar[1:])])
    energy = gram(errors, valid, reader.model["cov"]).diagonal()
    pmu29 = mask[:, 4*m.PMUS.index(29)]
    view = "absent" if not pmu29.any() else "full" if pmu29.all() else "gap"
    gaps = [(int(t+m.START), int(pmu)) for k, pmu in enumerate(m.PMUS)
            for t in np.flatnonzero(mask[m.START-1:m.STOP-1,4*k] & ~mask[m.START:m.STOP,4*k])]
    arms = {}
    for name, error in zip(ARMS, errors, strict=True):
        r = reader.scores(error, valid, 0)
        nearby = [(abs(t-r["onset"]), p) for t, p in gaps if abs(t-r["onset"])<=8]
        arms[name] = dict(r, gap_pmu=min(nearby)[1] if nearby else None)
    return dict(view=view, inferred_line=line, energy=dict(zip(ARMS, energy.tolist(), strict=True)), arms=arms)
