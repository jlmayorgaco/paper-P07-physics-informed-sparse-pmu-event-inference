"""Compare the executed full-record backward trajectory with a dense Gaussian posterior."""

import unittest
from types import SimpleNamespace

import numpy as np

from models.forensic_sweep import FullRecord


class ScalarGrid:
    x0 = np.zeros(1)

    def mode(self, key):
        return key

    def step(self, post, mode):
        return 0.8 * post, np.array([[0.8]])


def observe(mean, cov, y, mask, sd, mode):
    if not mask[0]:
        return mean, cov, 0.0
    s = cov[0, 0] + sd[0] ** 2
    gain = cov[0, 0] / s
    e = y - mean
    ll = -0.5 * (e[0] ** 2 / s + np.log(2 * np.pi * s))
    return mean + gain * e, (1.0 - gain) * cov, ll


class Smoothing(unittest.TestCase):
    def test_dense_posterior_with_gap_and_clearance(self):
        n = 25
        y = np.sin(np.arange(n)[:, None] / 2)
        mask = np.ones_like(y, dtype=bool)
        mask[3:5] = False
        initial = np.array([[0.9]])
        q, sd = 0.03, np.array([0.25])
        key = (1, 3, 3)
        reader = FullRecord.__new__(FullRecord)
        reader.reader = SimpleNamespace(grid=ScalarGrid(), update=observe, q=np.array([[q]]))
        reader.clearance = {key: np.array([[0.4]])}
        h = ((2, key),)
        start = [(np.zeros(1), initial, 0.0)]
        _, xs, vs = reader.replay(h, True, (0, y, mask, sd, np.ones(n), []), start, smooth=True)
        # Independent covariance of the whole state vector, with release at 2+15.
        noise = np.full(n, q)
        noise[0] = initial[0, 0]
        noise[17] += 0.4**2
        factor = np.zeros((n, n))
        for k in range(n):
            factor[k, : k + 1] = np.sqrt(noise[: k + 1]) * 0.8 ** (k - np.arange(k + 1))
        cov = factor @ factor.T
        observed = np.flatnonzero(mask[:, 0])
        gain = np.linalg.solve(
            cov[np.ix_(observed, observed)] + sd[0] ** 2 * np.eye(len(observed)), cov[observed]
        ).T
        np.testing.assert_allclose(xs[:, 0], gain @ y[mask], atol=1e-10)
        np.testing.assert_allclose(vs[:, 0], (cov - gain @ cov[observed]).diagonal(), atol=1e-10)
