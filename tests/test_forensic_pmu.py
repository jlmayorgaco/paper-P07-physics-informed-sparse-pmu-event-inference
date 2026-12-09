import numpy as np
from scipy.special import logsumexp

from models.forensic_pmu import Information, NoiseModel, backward_evidence, evaluate_until_bounded


def test_forward_backward_amplitudes_match_direct_marginal_and_suffix_bound():
    rng = np.random.default_rng(27)
    residual = rng.normal(size=(128, 4))
    signatures = rng.normal(size=(128, 4, 2))
    prior_sd = .25
    chunks = [Information.from_reports(r, d) for r, d in zip(
        np.split(residual, 4), np.split(signatures, 4), strict=True)]
    matrix = signatures.reshape(-1, 2)
    vector = residual.ravel()
    dense_covariance = np.eye(len(vector)) + prior_sd**2 * (matrix @ matrix.T)
    dense_evidence = -.5 * (vector @ np.linalg.solve(dense_covariance, vector)
                            + np.linalg.slogdet(dense_covariance)[1])
    for _, _, evidence in backward_evidence(chunks[0], chunks[1:], prior_sd):
        assert np.isclose(evidence, dense_evidence)
    suffix = chunks[1] + chunks[2] + chunks[3]
    assert dense_evidence <= chunks[0].posterior(prior_sd)[2] + suffix.maximum_log_likelihood()


def test_pruning_bounds_exhaustive_posterior_and_checks_winner():
    exact = np.array([-1., -15., -22., -30.])
    envelope = [-.5, -12., -20., -25.]
    retained, bound, log_bound = evaluate_until_bounded(envelope, exact.__getitem__, .01)
    truth = np.exp(exact - logsumexp(exact))
    assert list(retained) == [0]
    assert sum(truth[i] for i in range(len(truth)) if i not in retained) <= bound <= .01
    assert np.isclose(bound, np.exp(log_bound))


def test_pruning_keeps_finite_log_bound_after_numeric_underflow():
    retained, bound, log_bound = evaluate_until_bounded([0., -2000.], [0., -2001.].__getitem__, .01)
    assert list(retained) == [0]
    assert bound > 0
    assert log_bound == -2000.


def test_unavailable_reports_dont_pollute_future_innovations():
    model = NoiseModel(np.full(32, .8), np.eye(32))
    mask = np.ones((4, 32), dtype=bool)
    mask[1, 5] = False
    samples = np.zeros((4, 32))
    samples[1, 5] = 1e7
    assert not model.whiten(samples, mask).any()
