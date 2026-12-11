"""Forensic torque localization from PMU-only Haar packets and physical trajectories."""
from dataclasses import replace

import numpy as np
from scipy.linalg import solve_triangular
from scipy.optimize import lsq_linear
from scipy.special import logsumexp

from models.iekf_grid import NORMAL
from models.iekf_reader import diff
from models.physical_profile import CHANNEL_SCALE

BUSES = (35, 36)
DURATIONS = (24, 30, 36)
DOSES = np.array([.075, .10, .125])
LOG_PRIOR = np.log([.25, .5, .25])
START, LENGTH = 300, 192
CLOCKS = np.arange(300, 406, 3)
ARMS = ("physics", "empirical", "hybrid", "hybrid_coarse")
HAAR = np.array([[.5, .5, .5, .5], [.5, .5, -.5, -.5],
                 [2**-.5, -2**-.5, 0., 0.], [0., 0., 2**-.5, -2**-.5]])


def window(report, start):
    samples = report[start-18:start+LENGTH]
    if samples.shape != (LENGTH+18, 8, 5) or not (samples[:, :, 4] == 1).all():
        raise ValueError("incomplete forensic PMU window")
    values = samples[:, :, :4].astype(float).reshape(-1, 32)
    centered = diff(values, values[17]) / CHANNEL_SCALE
    return centered[18:] - centered[:18].mean(axis=0)


def physical_bank(grid):
    normal = grid.mode(NORMAL)
    pre = grid.measure(grid.x0, normal)[0]
    curves = np.empty((2, 3, 3, LENGTH, 32))
    for i, bus in enumerate(BUSES):
        mode = grid.mode((3, bus, bus))
        for j, duration in enumerate(DURATIONS):
            for k, dose in enumerate(DOSES):
                pulse = replace(mode, torque=mode.torque * (dose / .10))
                x = grid.x0.copy()
                for t in range(LENGTH):
                    active = pulse if t < duration else normal
                    curves[i, j, k, t] = diff(grid.measure(x, active)[0], pre) / CHANNEL_SCALE
                    x, _ = grid.step(x, active)
    return curves


def at_dose(curves, dose):
    j = 0 if dose < DOSES[1] else 1
    fraction = (dose - DOSES[j]) / (DOSES[j+1] - DOSES[j])
    return curves[j] + fraction * (curves[j+1] - curves[j])


def insert(curve, delay):
    out = np.zeros_like(curve)
    out[delay:] = curve[:LENGTH-delay]
    return out


def packets(curve):
    bins = curve.reshape(8, 4, 6, 32).mean(axis=2)
    return HAAR @ bins


def covariance_factor(samples):
    flat = samples.reshape(-1, 32)
    cov = np.cov(flat.T)
    cov = .75*cov + .25*np.diag(np.diag(cov)) + .04*np.eye(32)
    return np.linalg.cholesky(cov)


def whiten(array, factor):
    flat = array.reshape(-1, 32)
    return solve_triangular(factor, flat.T, lower=True).T.reshape(array.shape)


def phases(curve, duration):
    # Four bins on each side, covering equal elapsed times even for differing durations.
    return np.stack([np.stack([part.mean(axis=0) for part in np.array_split(section, 4)])
                     for section in (curve[:duration], curve[duration:2*duration])])


def fit(grid, training):
    physics = physical_bank(grid)
    discrepancy = np.zeros((2, 3, LENGTH, 32))
    native = np.zeros_like(discrepancy)
    count = np.zeros((2, 3), dtype=int)
    for row, report in training:
        i, j = BUSES.index(row["bus"]), DURATIONS.index(row["duration"])
        dose = row["amplitude"]
        obs = window(report, row["onset"])
        native[i, j] += obs * (.1/dose)
        discrepancy[i, j] += (obs-at_dose(physics[i, j], dose)) * (.1/dose)
        count[i, j] += 1
    if np.any(count < 2):
        raise ValueError("insufficient development references for a source and duration")
    # One zero-discrepancy pseudo-observation anchors the correction to the grid.
    scaled_dose = DOSES[None, None, :, None, None]/.1
    hybrid = physics + scaled_dose * (discrepancy/(count+1)[:, :, None, None])[:, :, None]
    empirical = scaled_dose * (native/count[:, :, None, None])[:, :, None]
    residual_packets, residual_phases, by_block = [], [], {}
    for row, report in training:
        i, j = BUSES.index(row["bus"]), DURATIONS.index(row["duration"])
        mean = at_dose(hybrid[i, j], row["amplitude"])
        residual_packets.append(packets(window(report, START) - insert(mean, row["onset"]-START)))
        error = phases(window(report, row["onset"])-mean, row["duration"])
        residual_phases.append(error)
        by_block.setdefault(row["block"], []).append(error)
    residual_packets = np.asarray(residual_packets)
    factors = np.stack([covariance_factor(residual_packets[:, :, k]) for k in range(4)])
    phase_factor = covariance_factor(np.asarray(residual_phases))
    common = np.stack([whiten(np.mean(rows, axis=0), phase_factor) for rows in by_block.values()
                       if len(rows) == 2])
    common -= common.mean(axis=0)
    common_modes = np.stack([np.linalg.svd(common[:, p].reshape(len(common), -1),
                                          full_matrices=False)[2][:2].T for p in range(2)])
    return dict(physics=physics, empirical=empirical, hybrid=hybrid, counts=count,
                factors=factors, phase_factor=phase_factor, common_modes=common_modes)


def whiten_packets(values, factors):
    return np.stack([whiten(values[..., k, :], factors[k]) for k in range(4)], axis=-2)


class PairReader:
    def __init__(self, model):
        self.model = model
        self.means = {}
        for arm in ("physics", "empirical", "hybrid"):
            # Same observation coordinates and Gaussian normalization for every hypothesis.
            templates = model[arm].reshape(18, LENGTH, 32)
            bank = np.stack([[packets(insert(c, int(t)-START)) for t in CLOCKS] for c in templates])
            self.means[arm] = whiten_packets(bank, model["factors"]).reshape(2,3,3,len(CLOCKS),8,4,32)

    def predict(self, report):
        obs = whiten_packets(packets(window(report, START)), self.model["factors"])
        outputs = {}
        for arm in ARMS:
            coarse = arm == "hybrid_coarse"
            means = self.means["hybrid" if coarse else arm]
            keep = slice(0, 1) if coarse else slice(None)
            residual = obs[:, keep, :] - means[..., keep, :]
            increments = -.5 * np.sum(residual**2, axis=(-1, -2))
            joint = np.cumsum(increments, axis=-1) + LOG_PRIOR[None,None,:,None,None]
            masses = logsumexp(joint, axis=(1,2,3))
            odds = masses[0] - masses[1]
            best = np.unravel_index(np.argmax(joint[..., -1]), joint.shape[:-1])
            outputs[arm] = dict(bus=BUSES[int(odds[-1] < 0)], log_odds_35=odds.tolist(),
                                map_onset=int(CLOCKS[best[3]]), map_duration=DURATIONS[best[1]])
        return outputs


def phase_comparison(model, arm, duration, report_pair):
    """Truth-aligned diagnostic, called only after predictions have been sealed."""
    bank = model[arm]
    j = DURATIONS.index(duration)
    def features(curve, d):
        return whiten(phases(curve, d), model["phase_factor"]).reshape(2, -1)
    curves = np.stack([[features(c, duration) for c in bank[i,j]] for i in range(2)])
    obs = np.stack([features(y, duration) for y in report_pair])
    low, high = max(0,j-1), min(2,j+1)
    length_deriv = np.stack([(features(bank[i,high,1], DURATIONS[high])
                              -features(bank[i,low,1], DURATIONS[low]))/(DURATIONS[high]-DURATIONS[low])
                             for i in range(2)])
    output = []
    for p in range(2):
        u = curves[0,1,p] - curves[1,1,p]
        # Each source can separately vary amplitude and duration. Shared arrival directions are free.
        A = np.column_stack(((curves[0,2,p]-curves[0,0,p])/2,
                             -(curves[1,2,p]-curves[1,0,p])/2,
                             length_deriv[0,p], -length_deriv[1,p], model["common_modes"][p]))
        proj = u - A @ np.linalg.lstsq(A, u, rcond=1e-9)[0]
        actual = obs[0,p] - obs[1,p]
        actual_perp = actual - A @ np.linalg.lstsq(A, actual, rcond=1e-9)[0]
        # Residual u-Az, so actual source offsets are -z for both sources.
        lo = [-1,-1,duration-36,duration-36,-np.inf,-np.inf]
        hi = [1,1,duration-24,duration-24,np.inf,np.inf]
        bounded = lsq_linear(A, u, bounds=(lo,hi), method="bvls", tol=1e-9)
        if not bounded.success:
            raise ArithmeticError(bounded.message)
        phase_scores = -.5*np.sum((obs[:,None,None,p]-curves[None,:,:,p])**2, axis=-1)
        masses = logsumexp(phase_scores + LOG_PRIOR, axis=-1)
        output.append(dict(delta_perp=float(np.linalg.norm(proj)), delta_bounded=float(np.linalg.norm(bounded.fun)),
                           measured_perp=float(np.linalg.norm(actual_perp)),
                           alignment=float(proj@actual_perp/max(1e-15,np.linalg.norm(proj)*np.linalg.norm(actual_perp))),
                           log_odds_35=(masses[:,0]-masses[:,1]).tolist()))
    return output
