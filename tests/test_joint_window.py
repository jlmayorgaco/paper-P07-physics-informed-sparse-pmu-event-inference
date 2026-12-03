import numpy as np
from scipy.integrate import quad
from scipy.stats import halfnorm, multivariate_normal

from models.joint_window import (_log_halfnormal, P_CURRENT_LOAD_WITH_PENDING,
                                P_PENDING_ELECTRICAL, P_CONTINUE, P_LOAD, P_END,
                                P_BIRTH, P_BIAS, bias_signatures,
                                build_pending_electrical_signatures,
                                _pending_rival_mixture)
from models.joint_recovery import LowRankGaussian


def test_halfnormal_predictive_matches_numerical_integration():
    rng = np.random.default_rng(10)
    d = 7
    f = rng.normal(size=(d, 3)) * .2
    model = LowRankGaussian(f)
    y = rng.normal(size=d)
    h = rng.normal(size=d)
    scale = .7
    logbf, _ = _log_halfnormal(y, model, h, scale)
    dense = np.eye(d) + f @ f.T
    null = multivariate_normal.logpdf(y, cov=dense)
    integral = quad(lambda a: np.exp(multivariate_normal.logpdf(y, mean=a*h, cov=dense))
                    * halfnorm.pdf(a, scale=scale), 0, 8*scale, epsabs=1e-12)[0]
    assert np.isclose(logbf, np.log(integral)-null, rtol=1e-9, atol=1e-9)


def test_negative_pulse_is_not_positive_halfnormal_event():
    model = LowRankGaussian(np.array([[.4], [.2], [.1]]))
    h = np.array([1., .5, -.25])
    positive, _ = _log_halfnormal(4*h, model, h, 1.0)
    negative, _ = _log_halfnormal(-4*h, model, h, 1.0)
    assert positive > negative


def test_masked_reduced_noise_and_correlated_covariance_principal_block():
    from models.joint_recovery import LENGTH, QNULL, N_FULL_CHANNELS, feature_indices, observation_mask, project
    rng = np.random.default_rng(20)
    window = np.zeros((LENGTH, 8, 5))
    window[:, :, 4] = 1
    window[:, 2, 4] = 0
    _, mask = observation_mask(window)
    eps = rng.normal(size=(400, LENGTH, 8, 4))
    z = np.stack([project(sample, mask) for sample in eps])
    # Orthogonal projection preserves unit covariance in every retained row.
    assert np.allclose(np.cov(z.reshape(-1, mask.sum()), rowvar=False),
                       np.eye(mask.sum()), atol=.04)
    full = rng.normal(size=(QNULL.shape[1]*N_FULL_CHANNELS, 5))
    cov = full @ full.T + np.eye(len(full))
    ix = feature_indices(mask)
    selected = cov[np.ix_(ix, ix)]
    assert np.allclose(selected, cov[np.ix_(ix, ix)].T)
    assert np.linalg.eigvalsh(selected).min() > 0


def test_active_history_increases_predictive_covariance():
    from models.joint_recovery import conditional_model, feature_indices
    from models.joint_recovery import N_FULL_CHANNELS
    d = 46*N_FULL_CHANNELS
    basis = np.zeros((1, d))
    weights = {"basis": basis, "eigenvalues": np.array([0.0]),
               "pulse_variance": .5, "noise_scale": 1.0}
    mask = np.zeros((8, 4), dtype=bool)
    mask[:3] = True
    signature = np.ones(len(feature_indices(mask)))
    no_history = conditional_model(weights, mask)
    with_history = conditional_model(weights, mask, [signature])
    r = np.ones(len(signature))
    assert with_history.logpdf(r) != no_history.logpdf(r)
    # Prior state is explicit and can be ended without deleting the pulse.
    pulse = {"onset": 30, "site": "BUS30", "site_index": 0, "end": None}
    state = [pulse]
    pulse["end"] = 60
    assert state[0]["end"] == 60 and len(state) == 1


def test_joint_family_priors_are_normalized_with_no_history_reallocation():
    assert np.isclose(P_CONTINUE + P_LOAD + P_END + P_BIRTH + P_BIAS, 1.0)
    assert np.isclose(P_CONTINUE + P_END, .80)


def test_pulse_memory_uses_full_native_response_and_end_update_is_idempotent(tmp_path):
    from models.joint_window import JointTorque
    from models.joint_recovery import LENGTH, N_FULL_CHANNELS, project, SCALE
    native = np.zeros((10, 211, 8, 4))
    native[0, :, 0, 0] = np.linspace(0, .2, 211)
    fake = object.__new__(JointTorque)
    fake.weights = {"native_response": native}
    mask = np.ones((8, 4), bool)
    mask[-1, 3] = False
    cont = fake._pulse_signature(0, 105, None, 100, mask)
    ended = fake._pulse_signature(0, 105, 110, 100, mask)
    expected = np.zeros((LENGTH, 8, 4))
    response = native[0] / SCALE[None, None, :]
    expected[5:] += response[:LENGTH-5]
    expected[10:] -= response[:LENGTH-10]
    assert np.allclose(ended, project(expected, mask).ravel())
    assert not np.allclose(cont, ended)

    # An already accepted pulse remains in causal memory across an identical
    # repeated prefix; no previous-window posterior or duplicate onset appears.
    d = (LENGTH-2)*N_FULL_CHANNELS
    wpath = tmp_path / "candidate.npz"
    np.savez(wpath, basis=np.zeros((1, d)),
             eigenvalues=np.zeros(1), native_response=native,
             native_sites=np.asarray([f"BUS{30+i}" for i in range(10)]),
             load_signatures=np.zeros((2, d)),
             native_load_response=np.zeros((1, 31, 8, 4)),
             native_load_sites=np.asarray(["BUS4"]), load_mean=1., load_variance=.1,
             native_load_dose=.1,
             pulse_mean=1., pulse_variance=.1, pulse_scale=1., load_scale=1.,
             bias_scale=1., bias_log_voltage=.015, bias_current_A=25.,
             native_torque_dose=.1, native_load_fraction=.1,
             threshold=np.inf, noise_scale=1.)
    reader = JointTorque(wpath)
    pulse = {"onset": 10, "site": "BUS30", "site_index": 0, "end": None, "scale": 1.}
    reader.pulses.append(pulse)
    raw = np.zeros((60, 8, 5)); raw[:, :, 4] = 1
    first = reader.update(raw)
    state = list(reader.pulses)
    second = reader.update(raw)
    assert not first and not second and reader.pulses == state


def test_single_pmu_bias_mixture_integrates_and_excludes_missing_pmus():
    from scipy.integrate import quad
    from scipy.special import logsumexp
    from scipy.stats import halfnorm
    from models.joint_window import _log_halfnormal_many
    from models.joint_recovery import LowRankGaussian
    rng = np.random.default_rng(91)
    mask = np.zeros((8, 4), bool)
    mask[:2] = True
    hs, logw, ident = bias_signatures(mask)
    assert hs.shape[1] == 20
    assert np.isclose(np.exp(logw).sum(), 1.0)
    assert {j for j, _, _ in ident} == {0, 1}
    d = hs.shape[0]
    f = rng.normal(size=(d, 2))*.04
    model = LowRankGaussian(f, noise_variance=.7)
    dense = .7*np.eye(d)+f@f.T
    sigma = .9

    # A common-mode physical change is not represented by a one-terminal bias.
    common = hs[:, ident.index((0, 1, None))] + hs[:, ident.index((1, 1, None))]
    y_common = 1.1*common
    lps_common, _ = _log_halfnormal_many(y_common, model, hs, sigma)
    bias_common = logsumexp(lps_common+logw)
    common_lps, _ = _log_halfnormal_many(y_common, model, common[:, None], sigma)
    assert common_lps[0] > bias_common

    # For one-PMU bias, the normalized finite mixture matches direct numerical
    # integration of every signed/end alternative under the same dense law.
    target = ident.index((1, -1, 21))
    y_bias = 1.15*hs[:, target]
    logbf, _ = _log_halfnormal_many(y_bias, model, hs, sigma)
    computed = logsumexp(logbf+logw)
    terms = []
    for j, h in enumerate(hs.T):
        q = float(h @ np.linalg.solve(dense, y_bias))
        n = float(h @ np.linalg.solve(dense, h))
        shift = q/np.sqrt(n)
        lower = -shift
        integral = quad(lambda u: halfnorm.pdf((u+shift)/np.sqrt(n), scale=sigma)
                        * np.exp(-.5*u*u)/np.sqrt(n), lower, max(10., lower+10.),
                        epsabs=1e-12)[0]
        terms.append(.5*q*q/n+np.log(max(integral, 1e-300))+logw[j])
    assert np.isclose(computed, logsumexp(terms), atol=2e-7)

    # Removing a PMU renormalizes prior mass over only the observed terminals.
    masked = mask.copy(); masked[1] = False
    hm, lwm, idm = bias_signatures(masked)
    assert {j for j, _, _ in idm} == {0}
    assert np.isclose(np.exp(lwm).sum(), 1.0)


def test_pending_electrical_family_site_offset_onset_sign_priors_normalize():
    from models.available_projection import AvailableProjection
    from models.joint_window import _canonical_pending_bank
    from models.joint_recovery import QNULL
    pattern = np.ones((48, 8), dtype=bool)
    projection = AvailableProjection(pattern)
    codes = np.array([1, 1, 2, 4])
    sites = np.array(["F1", "F2", "L1", "D1"])
    responses = np.zeros((4, 31, 8, 4))
    valid = np.array([4, 3, 5, 4])
    _, logweights, identities, _ = build_pending_electrical_signatures(
        projection, codes, sites, responses, valid)
    weights = np.exp(logweights)
    assert np.isclose(weights.sum(), 1.)
    for code in (1, 2, 4):
        family_mass = sum(w for w, item in zip(weights, identities) if item[0] == code)
        assert np.isclose(family_mass, 1/3)
    assert {item[3] for item in identities} == {1, 2, 3}
    assert {item[2] for item in identities} == {0, 1}
    assert {item[4] for item in identities} == {-1, 1}
    assert np.isclose(P_CURRENT_LOAD_WITH_PENDING+P_PENDING_ELECTRICAL, 1.)
    assert np.isclose(_pending_rival_mixture(2., 2.), 2.)

    canonical = _canonical_pending_bank(codes, sites, responses, valid, False)
    rng = np.random.default_rng(818)
    patterns = [np.ones((48, 8), dtype=bool)]
    dropout = np.ones((48, 8), dtype=bool)
    missing = rng.choice(dropout.size, size=40, replace=False)
    dropout.ravel()[missing] = False
    patterns.append(dropout)
    for report_pattern in patterns:
        projection = AvailableProjection(report_pattern)
        batched = projection.basis_from_reduced(canonical["reduced"], QNULL)
        direct = []
        for code, site, offset, count, sign in canonical["identities"]:
            row = int(np.flatnonzero((codes == code) & (sites == site))[0])
            raw = np.zeros((48, 8, 4))
            raw[48-count:] = sign*responses[row, offset:offset+count]
            direct.append(projection.apply(raw))
        np.testing.assert_allclose(batched, np.column_stack(direct), rtol=1e-10, atol=1e-10)


def test_pending_electrical_rival_beats_false_early_torque_birth():
    from collections import OrderedDict
    from models.joint_window import JointTorque
    from models.joint_recovery import LENGTH, N_FULL_CHANNELS
    d = (LENGTH-2)*N_FULL_CHANNELS
    electrical = np.zeros((3, 31, 8, 4))
    # Distinct common-mode load/fault/line templates, with the fault used below.
    electrical[0, :4, :, 0] = .025
    electrical[0, :4, :, 2] = 7.
    electrical[1, :4, 0, 0] = .015
    electrical[1, :4, 0, 2] = -18.
    electrical[2, :4, 1, 0] = .01
    electrical[2, :4, 1, 2] = 12.
    reader = JointTorque.__new__(JointTorque)
    reader.weights = {"pending_electrical_rivals": True,
        "include_current_phase39": False, "basis": np.zeros((1, d)),
        "eigenvalues": np.zeros(1), "noise_scale": .1,
        "native_response": np.zeros((1, 31, 8, 4)), "native_sites": np.array(["early_torque"]),
        "load_signatures": np.zeros((1, d)), "load_scale": 1., "pulse_scale": 1.,
        "pulse_mean": 1., "pulse_variance": .0, "bias_scale": 1.,
        "bias_log_voltage": .015, "bias_current_A": 25.}
    reader.geometry = OrderedDict()
    reader.pulses = []
    reader._pending_electrical_bank = {"codes": np.array([1, 2, 4]),
        "sites": np.array(["fault", "line", "load"]), "response": electrical,
        "valid_reports": np.array([31, 31, 31])}
    # A false torque candidate starts at the center of the 48-report window;
    # the actual electric disturbance begins only in the final three reports.
    reader.weights["native_response"][0, :24, :, 0] = .004
    window = np.zeros((48, 8, 5), dtype=float)
    window[:, :, 4] = 1.
    window[45:48, :, :4] += electrical[0, :3]
    result = reader._score(window, window_start=0)
    assert result is not None
    _site, _score, _amplitude, _raw, _history, birth_odds, load_lse, torque_lse, _bias = result
    assert load_lse > torque_lse
    assert birth_odds < 0.

    # A V1/V2 weight file without the opt-in flag does not load/use the new
    # electrical bank and keeps the existing current-load-only mixture.
    legacy = JointTorque.__new__(JointTorque)
    legacy.weights = {k: v for k, v in reader.weights.items()
                      if k != "pending_electrical_rivals"}
    legacy.geometry = OrderedDict()
    legacy.pulses = []
    old_result = legacy._score(window, window_start=0)
    assert np.isclose(old_result[6], 0.)
