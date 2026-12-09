from itertools import product
import unittest

import numpy as np

from models.forensic_sweep import Forcing, GaussianSweep, marginals


class SweepIdentities(unittest.TestCase):
    def test_dense_likelihood_all_starts_before_after_and_partial_boundaries(self):
        # A dense Gaussian calculation independent of the forward/backward scan.
        a = np.array([[0.86, 0.2], [0, 0.77]])
        c = np.array([[1.0, 0.4], [-0.2, 1.0]])
        p = np.diag([0.8, 0.9])
        q = np.diag([0.03, 0.04])
        sd = np.array([0.2, 0.3])
        n = 11
        scale = np.linspace(1, 1.5, n)
        rng = np.random.default_rng(531)
        y = rng.normal(size=(n, 2))
        mask = rng.random(y.shape) > 0.2
        mask[5] = False
        sig = Forcing([(1, 1, 1), (1, 2, 2)], rng.normal(size=(3, 2, 2)), rng.normal(size=(3, 2, 2)))
        sweep = GaussianSweep(a, c, p, q, sd, scale, y, mask)
        u = sweep.linear(sweep.e, [sig])[0]
        v = sweep.quadratic(sig)
        chol = np.zeros((2 * n, 2 * n))
        for k in range(n):
            for i in range(k + 1):
                factor = np.linalg.cholesky(p if i == 0 else q * scale[i - 1] ** 2)
                chol[2 * k : 2 * k + 2, 2 * i : 2 * i + 2] = c @ np.linalg.matrix_power(a, k - i) @ factor
        cov = (chol @ chol.T + np.diag(np.tile(sd**2, n)))[np.ix_(mask.ravel(), mask.ravel())]
        for t, j in product(range(n), range(2)):
            x = np.zeros(2)
            s = np.zeros_like(y)
            for k in range(t, n):
                age = k - t
                s[k] = c @ x
                x = a @ x
                if age < len(sig.b):
                    s[k] += sig.d[age, :, j]
                    x += sig.b[age, :, j]
            ci_s = np.linalg.solve(cov, s[mask])
            self.assertAlmostEqual(u[t, j], y[mask] @ ci_s, places=8)
            self.assertAlmostEqual(v[t, j], s[mask] @ ci_s, places=8)
            expected = sweep.signature(t, sig, j)
            self.assertAlmostEqual(v[t, j], (expected * (sweep.prec @ expected[..., None])[..., 0]).sum())
        first, second = sweep.signature(1, sig, 0), sweep.signature(7, sig, 1)
        cross = sweep.linear(first, [sig])[0][7, 1]
        self.assertAlmostEqual(cross, (first * (sweep.prec @ second[..., None])[..., 0]).sum())
        # A measurement after clearance changes evidence for the earlier onset.
        y2 = y.copy()
        y2[-1, mask[-1]] += 2.0
        alt = GaussianSweep(a, c, p, q, sd, scale, y2, mask)
        self.assertGreater(abs(alt.linear(alt.e, [sig])[0][1, 0] - u[1, 0]), 1.0e-8)

    def test_episode_marginals_do_not_double_count_repeated_site(self):
        call = dict(code=4, i=8, j=8)
        mixed = dict(code=6, i=35, j=35, pmu=19)
        rows = [dict(calls=[]), dict(calls=[call, call]), dict(calls=[mixed])]
        result = marginals(rows, np.log([0.2, 0.3, 0.5]))
        np.testing.assert_allclose(result["count"], [0.2, 0.5, 0.3])
        self.assertAlmostEqual(result["tensor"][7, 7, 4], 0.3)
        self.assertAlmostEqual(result["tensor"][7, 7, 0], 0.7)
        self.assertAlmostEqual(result["mixed"][34, 4], 0.5)
        self.assertTrue(np.isnan(result["tensor"][1, 1, 4]))
