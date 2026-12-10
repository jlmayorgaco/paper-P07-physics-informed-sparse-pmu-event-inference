import numpy as np
from scipy.special import softmax
from scipy.stats import multivariate_normal

from cli.gaussian_site_trace import solve


def test_each_prefix_matches_correlated_gaussian_marginal():
    y = np.array([1.1, -.8, .2])
    A = np.array([[1., 2.], [.5, -.3], [1., .2]])
    bank = {11: (np.zeros(3), A, .8), 12: (np.ones(3), -A*.2, .3), 20: (y, A, 0.)}
    out = solve(y, bank)
    for k, row in enumerate(out["trace"],start=1):
        ll = [multivariate_normal.logpdf(y[:k], mean=mu[:k], cov=np.eye(k)+var*axes[:k]@axes[:k].T)
              for mu,axes,var in bank.values()]
        np.testing.assert_allclose(row["p"],softmax(ll),atol=1.e-12)
    assert out["max_log_weight_difference"] < 1.e-12
