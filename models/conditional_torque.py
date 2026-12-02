"""Conditional shaft-input evidence against free recovery and electrical changes.

Past PMUs update a Gaussian free-swing state. Native responses supply
generator and load interventions, while development data determine the
recovery covariance. Marginalizing state and amplitude gives signed input
evidence against the quiet/recovery and load-change mixture.
"""
from functools import lru_cache
import os
from pathlib import Path

import numpy as np
from scipy.special import log_ndtr, logsumexp

PRE, POST = 24, 24
LENGTH = PRE + POST
SCALE = np.array([.0015, .0015, 5., .012])
PARAMETERS = Path(__file__).resolve().parent / "weights/conditional_torque.npz"
TIME = np.arange(-PRE, POST, dtype=float)
TREND = np.stack((np.ones(LENGTH), TIME), axis=1)
EXTRAPOLATE = TREND @ np.linalg.pinv(TREND[:PRE])


def coordinates(raw):
    values = raw[:, :, :4].astype(float)
    values[:, :, 1] = np.unwrap(values[:, :, 1], axis=0)
    values[:, :, 3] = np.rad2deg(np.unwrap(np.deg2rad(values[:, :, 3]), axis=0))
    return values / SCALE


@lru_cache(maxsize=10)
def operator(bits):
    from reproducibility.bootstrap import DEFAULT_RUNTIME

    with np.load(PARAMETERS, allow_pickle=False) as fitted:
        basis = fitted["basis"]
        eigenvalues = fitted["eigenvalues"]
    mask = np.repeat(np.array([bool(bits & (1 << j)) for j in range(8)])[:, None], 4, axis=1)
    mask[-1, 3] = False
    spatial = np.flatnonzero(mask.ravel())
    columns = (np.arange(LENGTH)[:, None] * 32 + spatial).ravel()
    nuisance = basis[:, columns].T * np.sqrt(eigenvalues)
    before, after = np.split(nuisance, [PRE * mask.sum()])
    prior = np.eye(nuisance.shape[1])
    past_covariance = prior + before.T @ before
    # The past determines the recovery state; the candidate input starts later.
    forecast = np.linalg.solve(past_covariance, before.T)
    conditional_precision = np.linalg.solve(past_covariance + after.T @ after, after.T)
    runtime = Path(os.environ.get("P07_RUNTIME_ROOT", DEFAULT_RUNTIME))
    with np.load(runtime / "src/bayes_v3/torque_history.npz") as native:
        response = native["response"] / SCALE
        sites = native["sites"]
    signatures = []
    offsets = np.arange(-8, 13, 2)
    for offset in offsets:
        step = np.zeros((len(sites), LENGTH, 8, 4))
        step[:, PRE + offset:] = response[:, :POST - offset]
        step = step[:, :, mask]
        step = step - np.einsum("ij,njc->nic", EXTRAPOLATE, step[:, :PRE])
        pre = step[:, :PRE].reshape(len(sites), -1)
        post = step[:, PRE:].reshape(len(sites), -1)
        signatures.append(post - (pre @ forecast.T) @ after.T)
    h = np.vstack(signatures)
    precision_h = h - (h @ after) @ conditional_precision
    norm = np.einsum("ij,ij->i", h, precision_h)
    with np.load(runtime / "src/bayes_v3/native_bank.npz") as electrical:
        pick = (electrical["codes"] == 4) & (electrical["valid_reports"] >= POST)
        loads = (electrical["response"][pick, :POST] / SCALE)[:, :, mask]
    load_h = loads.reshape(len(loads), -1)
    precision_load = load_h - (load_h @ after) @ conditional_precision
    load_norm = np.einsum("ij,ij->i", load_h, precision_load)
    return mask, after, forecast, conditional_precision, sites, offsets, precision_h, norm, precision_load, load_norm


def evidence(window):
    live = (window[:, :, 4] > .5).all(axis=0)
    if live.sum() < 4:
        return None
    bits = sum(1 << j for j in np.flatnonzero(live))
    mask, after, forecast, factor, sites, offsets, precision_h, norm, precision_load, load_norm = operator(bits)
    values = coordinates(window)[:, mask]
    residual = values - EXTRAPOLATE @ values[:PRE]
    y = residual[PRE:].ravel() - after @ (forecast @ residual[:PRE].ravel())
    cross = precision_h @ y
    energy = max(0., y @ y - (y @ after) @ (factor @ y))
    gain = cross**2 / np.maximum(norm, 1.e-12)
    # A window-specific noise scale is profiled identically for every source.
    variance = max(1., (energy - gain.max()) / (POST * mask.sum()))
    n, q = norm / variance, cross / variance
    z = q / np.sqrt(1 + n)
    common = .5 * q * q / (1 + n) - .5 * np.log1p(n) + np.log(2.)
    positive = common + log_ndtr(z)
    negative = common + log_ndtr(-z)
    load_q, load_n = (precision_load @ y) / variance, load_norm / variance
    load_common = .5 * load_q**2 / (1 + load_n) - .5 * np.log1p(load_n)
    rival = np.logaddexp(0., logsumexp(load_common) - np.log(len(load_common)))
    positive -= rival
    negative -= rival
    scores = np.maximum(positive, negative).reshape(len(offsets), len(sites))
    timing, site = np.unravel_index(np.argmax(scores), scores.shape)
    if offsets[timing] != 0:
        return str(sites[site]), -1.e6, -1.e6, 0.
    j = timing * len(sites) + site
    return str(sites[site]), float(positive[j]), float(negative[j]), float(q[j] / (1 + n[j]))


class ConditionalTorque:
    def __init__(self):
        with np.load(PARAMETERS, allow_pickle=False) as fitted:
            self.threshold = float(fitted["threshold"])
        self.cursor = LENGTH
        self.buffer = []
        self.last = -LENGTH

    def update(self, raw, transitions=()):
        fresh = []
        for end in range(self.cursor, len(raw) + 1):
            onset = end - POST
            if onset % 2:
                continue
            if any(onset - PRE <= event[0] < end for event in transitions):
                self.buffer.clear()
                continue
            result = evidence(raw[end - LENGTH:end])
            if result is None:
                self.buffer.clear()
                continue
            self.buffer.append((onset, *result))
            if len(self.buffer) < 3:
                continue
            left, peak, right = self.buffer[-3:]
            self.buffer = self.buffer[-2:]
            k, site, positive, negative, amplitude = peak
            if max(positive, negative) < self.threshold or k - self.last < 8:
                continue
            sign = 2 if positive >= negative else 3
            if peak[sign] < max(left[sign], right[sign]):
                continue
            if positive >= negative:
                fresh.append(dict(code=3, source=site, onset_est=k, detected=end - 1,
                                  published=end - 1, route="marginal_recovery_innovation",
                                  log_bayes_factor=positive, amplitude_scale=amplitude))
            self.last = k
            self.buffer.clear()
        self.cursor = max(self.cursor, len(raw) + 1)
        return fresh


def build(seed=7):
    from bayes_v3.model import NetworkObserver

    class RecoveryObserver(NetworkObserver):
        def __init__(self):
            super().__init__()
            self.torques = ConditionalTorque()
            for bits in (255, *(255 ^ (1 << j) for j in range(8))):
                operator(bits)

    return RecoveryObserver()
