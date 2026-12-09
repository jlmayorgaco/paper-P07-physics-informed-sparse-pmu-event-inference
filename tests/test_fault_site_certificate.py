import numpy as np
from scipy.special import logsumexp

from models.fault_site_certificate import calibrate, global_bound, locate_drop, log_caps, omitted_bound, site_set


def test_all_onsets_and_pairs_count_and_bound():
    # One short and one long event, including a partial event at the right boundary.
    keys = [(1, 1, 1), (2, 1, 2)]
    durations = [1, 2]
    prefix = -np.array([0., 1., 2., 4., 7.])
    n = len(prefix)-1
    weights = {(): prefix[-1]}
    for t in range(n):
        for k, d in zip(keys, durations):
            e = ((t, k),)
            weights[e] = prefix[t]-1.-np.log(2*n)
            for t2 in range(t+d, n):
                for k2 in keys:
                    weights[e+((t2, k2),)] = prefix[t]-3.-2*np.log(2*n)
    for keep in [list(weights)[1:3], list(weights)[::2], list(weights)]:
        result = global_bound(prefix, durations, {h: weights[h] for h in keep})
        missing = [v for h, v in weights.items() if h not in keep]
        assert result["omitted"] == len(missing)
        actual = np.exp(logsumexp(missing)-logsumexp(list(weights.values())))
        assert actual <= result["upper_mass"] + 1.e-14
    assert result["upper_mass"] == 0.


def test_density_ceiling_and_total_variation():
    sd = np.array([.03, 4.])
    mask = np.array([[True,True], [True, False], [False, False]])
    cap = log_caps(mask, sd)
    assert cap[-1] == 0.
    for row, bound in zip(mask[:2], cap):
        R = np.diag(sd[row]**2)
        S = R + .1*np.ones_like(R)
        peak = -.5*(len(R)*np.log(2*np.pi)+np.linalg.slogdet(S)[1])
        assert peak <= bound
    mass = np.array([.3, .64, .06])
    trimmed = np.array([.3/.94, .64/.94, 0.])
    np.testing.assert_allclose(.5*abs(mass-trimmed).sum(), omitted_bound(np.log(.94), np.log(.06)))


def test_site_set_calibration_onset_and_ties():
    rows = [(b, {"gaps": {str(b): float(j)}}) for b in (23,35) for j in range(9)]
    assert calibrate(rows) == 8.
    assert site_set({"credible":[35], "gaps":{"23":8., "35":0., "8":9.}}, 8.) == [23,35]
    y = np.zeros((50, 8, 5))
    y[3:, :, 4] = 1.
    y[20:30, :, 0] = -.1
    assert locate_drop(y) == 20
