from pathlib import Path
import unittest

import numpy as np

from models.iekf_grid import Grid, NORMAL
from models.iekf_reader import Reader, project


class IndependentIEKF(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = Grid(Path(__file__).resolve().parents[1]/"reproducibility/iekf/grid.json")

    def test_ac_stamps_equilibrium_and_jacobians(self):
        grid = self.grid
        self.assertEqual((len(grid.stamps), len(grid.catalogue())), (46, 122))
        self.assertLess(grid.pf_error, 1e-8)
        np.testing.assert_allclose(grid.flow(grid.x0, grid.mode(NORMAL))[0], 0, atol=1e-9)
        rng = np.random.default_rng(431)
        x = grid.x0 + rng.normal(0., .0005, 40)
        u = rng.normal(size=40)
        eps = 1e-7
        for key in [NORMAL, (1, 14, 14), (2, 1, 39), (3, 36, 36), (4, 8, 8), (7, 5, 5)]:
            for fun in [grid.step, grid.measure]:
                mode = grid.mode(key)
                _, j = fun(x, mode)
                d = (fun(x+eps*u, mode)[0] - fun(x-eps*u, mode)[0])/(2*eps)
                np.testing.assert_allclose(d, j @ u, rtol=8e-6, atol=5e-5)

    def test_iterating_one_linear_report_counts_it_once(self):
        class Linear:
            eye = np.eye(1)

            def measure(self, x, mode):
                return np.full(32, x[0]), np.ones((32, 1))

        reader = Reader.__new__(Reader)
        reader.grid = Linear()
        valid = np.zeros(32, bool)
        valid[0] = True
        x, p, likelihood = reader.update(np.array([0.]), np.array([[4.]]), np.ones(32),
                                          valid, np.ones(32), None)
        np.testing.assert_allclose(x, .8)
        np.testing.assert_allclose(p, .8)
        self.assertAlmostEqual(likelihood, -.5*(.2+np.log(10*np.pi)))
        _, empty_cov, ell = reader.update(x, p, np.zeros(32), ~np.ones(32, bool), np.ones(32), None)
        np.testing.assert_array_equal(empty_cov, p)
        self.assertEqual(ell, 0.)

    def test_count_and_tensor_with_overlapping_labels(self):
        rows = [dict(key=[0, 0, 0], onset=90, log_probability=np.log(.3)),
                dict(key=[3, 35, 35], onset=91, log_probability=np.log(.7))]
        gaps = [dict(code=5, i=5, j=5, onset=95, end=115)]
        result = project([dict(candidates=rows)], gaps)
        np.testing.assert_allclose(result["count_probability"], [0, 1])
        self.assertAlmostEqual(result["probability"][34, 34, 6], .7)
        self.assertAlmostEqual(result["probability"][4, 4, 5], .3)
        self.assertAlmostEqual(result["mixed_probability"][34, 1], .7)
        self.assertTrue(np.isnan(result["probability"][0, 0, 4]))


if __name__ == "__main__":
    unittest.main()
