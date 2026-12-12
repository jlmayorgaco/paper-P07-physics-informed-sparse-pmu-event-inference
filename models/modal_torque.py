"""Retrospective two-source experiment with a stochastic modal recovery.

The comparison uses the existing empirical pulse bank. Only the model of
free motion changes. No switch decision or line identity is required.
"""
import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.special import logsumexp

from models import heldout_line_torque as bank
from models.iekf_grid import DT, NORMAL
from models.physical_profile import CHANNEL_SCALE

PRE = 30
SPATIAL_RANK = 4
VARIANTS = ("flat", "uniform", "midpoint", "grid", "gate", "mixture",
            "mixture_uniform", "mixture_midpoint", "mixture_grid", "learned_gate", "learned_mixture")


def poles(grid):
    mode = grid.mode(NORMAL)
    A = grid.flow(grid.x0, mode)[1]
    roots = np.linalg.eigvals(A)
    roots = roots[roots.imag > 1e-6]
    roots = roots[np.argsort(roots.imag)]
    euler = DT * roots
    midpoint = np.log(1 + euler + .5*euler**2) / DT
    uniform = 2j*np.pi*np.arange(1, len(roots)+1)*.2
    return dict(grid=roots, midpoint=midpoint, uniform=uniform)


def temporal_factors(roots):
    # Center and difference the response using the same linear map as the data.
    k = np.arange(-PRE-1, bank.STOP-bank.START)
    z = np.exp(np.outer(k*DT, roots))
    modes = np.column_stack((z.real, z.imag)) / np.sqrt(len(roots))
    modes -= modes[PRE-17:PRE+1].mean(axis=0)
    return modes[1:] - bank.AR*modes[:-1]


def precision(cov, active):
    W = np.zeros_like(cov)
    subset = np.ix_(active, active)
    W[subset] = np.linalg.inv(cov[subset])
    rotation = np.tile([0., 1., 0., 180/np.pi], 8)/CHANNEL_SCALE
    v = W@rotation
    if rotation@v > 0:
        W -= np.outer(v, v)/(rotation@v)
    return W


def spatial_factors(prefix, valid, cov):
    # Use only the past to estimate directions, never the torque interval.
    seen = valid.all(axis=0)
    W = precision(cov, seen)
    x = (prefix-prefix.mean(axis=0))*seen
    values, u = np.linalg.eigh(x@W@x.T / (len(x)-1))
    # Remove the unit noise floor in standardized coordinates.
    s = values[-SPATIAL_RANK:]
    scales = np.sqrt(np.maximum(s-1, 0)/np.maximum(s, 1))
    return (x.T @ u[:, -SPATIAL_RANK:])*scales / np.sqrt(len(x)-1)


def integrate(u, v, energy, gram, matched, cross):
    """Exact finite-prior Gaussian elimination for fixed factors and metric."""
    factor = cho_factor(gram + np.eye(len(gram)))
    flat = cross.reshape(-1, len(gram))
    z = cho_solve(factor, matched.T).T
    effective = energy - np.sum(z*matched, axis=1)
    shift = (z @ flat.T).reshape(u.shape)
    loss = np.sum(flat * cho_solve(factor, flat.T).T, axis=1)
    return u-shift, v-loss.reshape(v.shape), effective


def scores(u, v):
    if np.min(v) < -1e-6:
        raise ArithmeticError("negative effective signature information")
    values = u[..., None]*bank.DOSES - .5*v[..., None]*bank.DOSES**2
    return values.reshape(len(bank.CLOCKS), 2, 3, 3, 3)


def summarize(values):
    masses = logsumexp(values, axis=(0,2,3,4)) - np.log(len(bank.CLOCKS)*27)
    winner = int(np.argmax(masses))
    onset = np.argmax(logsumexp(values[:,winner], axis=(1,2,3)))
    return dict(bus=bank.BUSES[winner], onset=int(bank.CLOCKS[onset]), score=float(masses[0]-masses[1]),
                detection=float(logsumexp(masses)-np.log(2.)))


def recovery(y, mask, model):
    """Include the switch branch even if its observed prefix jump was small."""
    opening, jump = bank.switch(y, mask)
    release = opening+24
    end = bank.START-release
    valid = mask[release:]
    forecast = bank.project_background(model["bg"], y[release:], valid, slice(2,end))
    center = np.sum(forecast[end-18:end]*valid[-18:], axis=0)/np.maximum(valid[-18:].sum(axis=0),1)
    future = forecast[end-1:bank.STOP-release]-center
    # Pre-window observations have already been used for this forecast.
    return future[1:]-bank.AR*future[:-1], jump>model["switch_threshold"]


def mixed_scores(first, second, energy):
    # Each per-branch score is relative to its OWN null. First restore the
    # relative density of those nulls, then marginalize both alternatives.
    shift = -.5*(energy[1]-energy[0])
    return np.logaddexp(first, second+shift)-np.logaddexp(0., shift)


def residual_factors(training, fixed):
    """Leave each historical line out of the forecast used to learn its error."""
    from models.continuation_torque import empirical_basis, innovations
    samples = []
    for line, cases in training.items():
        basis, _ = empirical_basis(r for other, rows in training.items() if other!=line for r in rows)
        model = dict(fixed, bg=basis)
        for report in cases:
            y, mask = bank.coordinates(report)
            forecast, _ = recovery(y[:bank.START], mask[:bank.START], model)
            obs, valid = innovations(y, mask)
            if not valid.all():
                raise ValueError("the discrepancy bank needs complete training controls")
            samples.append(obs-forecast)
    return np.stack(samples)/np.sqrt(len(samples))


def read(report, reader, temporal, residuals):
    """Compare all masked onsets using one forecast-error model shared by all sources."""
    y, mask = bank.coordinates(report)
    prefix = slice(bank.START-PRE, bank.START)
    cov = reader.model["cov"]
    D = spatial_factors(y[prefix], mask[prefix], cov)
    window = slice(bank.START-PRE-1, bank.STOP)
    x = bank.centered(y, mask, slice(bank.START-18, bank.START))[window]
    errors = x[1:]-bank.AR*x[:-1]
    background, gate = recovery(y[:bank.START], mask[:bank.START], reader.model)
    alternate = errors.copy()
    alternate[PRE:] -= background
    branches = np.stack((errors,alternate))
    live = mask[window]
    valid = live[1:] & live[:-1]
    ix = (bank.CLOCKS-bank.START+PRE)[:,None]+np.arange(bank.LENGTH)
    patterns = reader.banks[0]
    u = np.zeros((len(ix), len(patterns)))
    u_switch = np.zeros_like(u)
    energy = np.zeros(2)
    v = np.zeros_like(u)
    groups = []
    rank = len(residuals)
    scatter = np.zeros((rank,rank))
    coefficients = np.zeros((2,rank))
    overlap = np.zeros((*u.shape,rank))
    for active in np.unique(valid, axis=0):
        if not active.any():
            continue
        use = np.all(valid==active, axis=1)
        W = precision(cov, active)
        dual = patterns@W
        u += np.einsum("jtc,btc->jb", (errors*use[:,None])[ix], dual, optimize=True)
        u_switch += np.einsum("jtc,btc->jb", (alternate*use[:,None])[ix], dual, optimize=True)
        v += use[ix]@np.sum(dual*patterns, axis=2).T
        observed = branches[:,use]
        energy += np.sum((observed@W)*observed,axis=(1,2))
        groups.append((use, D.T@W@D, branches@W@D, dual@D))
        present = use[PRE:]
        delta = residuals[:,present]
        white = (delta@W).reshape(rank,-1)
        scatter += white @ delta.reshape(rank,-1).T
        coefficients += branches[:,PRE:][:,present].reshape(2,-1) @ white.T
        local = residuals*present[None,:,None]
        for j,start in enumerate(bank.CLOCKS-bank.START):
            segment = local[:,start:start+bank.LENGTH].reshape(rank,-1)
            overlap[j] += dual.reshape(len(patterns),-1) @ segment.T
    flat = scores(u,v)
    switch = scores(u_switch,v)
    result = dict(flat=summarize(flat), gate=summarize(switch if gate else flat),
                  mixture=summarize(mixed_scores(flat,switch,energy)))
    both_u = np.stack((u,u_switch))
    reduced, information, effective = integrate(both_u,v,energy,scatter,coefficients,overlap)
    first, second = (scores(x,information) for x in reduced)
    result["learned_gate"] = summarize(second if gate else first)
    result["learned_mixture"] = summarize(mixed_scores(first,second,effective))
    for label, F in temporal.items():
        latent = F.shape[1]*D.shape[1]
        gram = np.zeros((latent, latent))
        matched = np.zeros((2,latent))
        cross = np.zeros((*u.shape, latent))
        for use, spatial, residual, patterns_d in groups:
            F_used = F*use[:,None]
            gram += np.kron(F_used.T@F_used, spatial)
            matched += (F_used.T@residual).reshape(2,latent)
            product = np.einsum("jtf,btd->jbfd", F_used[ix], patterns_d, optimize=True)
            cross += product.reshape(cross.shape)
        reduced, information, effective = integrate(both_u,v,energy,gram,matched,cross)
        first, second = (scores(x,information) for x in reduced)
        result[label] = summarize(first)
        result["mixture_"+label] = summarize(mixed_scores(first,second,effective))
    return result
