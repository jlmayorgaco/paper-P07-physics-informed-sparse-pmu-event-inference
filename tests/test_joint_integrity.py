import json

import numpy as np
from scipy.special import log_ndtr

from models.joint_integrity import (IntegrityGaussian, _LowRankCovariance,
                                    PHYSICAL_CODES, _atomic_physical_hypotheses,
                                    _halfnormal_logbf_many)


def _fixture(tmp_path, noise=.05, include_current_phase39=False):
    response = np.zeros((3, 31, 8, 4), dtype=float)
    response[0, :4, :, 0] = .001
    response[0, :4, :, 2] = 2.0
    response[1, :4, 0, 0] = .001
    response[1, :4, 0, 2] = -2.0
    response[2, :4, 1, 0] = .001
    response[2, :4, 1, 2] = 2.0
    bank_path = tmp_path / "native_bank.npz"
    np.savez(bank_path, codes=np.array([1, 2, 4]), sites=np.array(["fault", "line", "load"]),
             response=response, valid_reports=np.array([31, 31, 31]),
             open_mask=np.zeros((3, 8), dtype=bool))
    weights = {
        "basis": np.zeros((1, 46*(32 if include_current_phase39 else 31))),
        "eigenvalues": np.zeros(1), "noise_scale": noise,
        "native_response": np.zeros((1, 31, 8, 4)), "native_sites": np.array(["torque"]),
        "native_load_response": np.zeros((1, 31, 8, 4)), "native_load_sites": np.array(["load"]),
        "pulse_mean": 1.0, "pulse_variance": .25, "load_mean": 1.0, "load_variance": .25,
        "pulse_scale": 1.0, "load_scale": 1.0, "bias_scale": 1.0,
        "bias_log_voltage": .015, "bias_current_A": 25.0,
    }
    if include_current_phase39:
        weights["include_current_phase39"] = np.array(True)
    return IntegrityGaussian(weights, bank_path), response


def _quiet():
    raw = np.zeros((28, 8, 5), dtype=float)
    raw[:, :, 4] = 1.0
    return raw


def _insert_event(raw, response, pmu=None, sign=1.0):
    out = raw.copy()
    if pmu is None:
        out[24:28, :, :4] += sign * response[:4]
    else:
        out[24:28, pmu, 0] += sign*.015
        out[24:28, pmu, 2] += sign*25.0
    return out


def test_halfnormal_evidence_matches_independent_dense_gaussian_integral():
    rng = np.random.default_rng(314)
    n, rank = 12, 3
    f = rng.normal(size=(n, rank))
    rho = .7
    c = rho*np.eye(n) + f@f.T
    covariance = _LowRankCovariance(f, rho)
    y, h, tau = rng.normal(size=n), rng.normal(size=n), .8
    actual = _halfnormal_logbf_many(y, covariance, h[:, None], tau)[0][0]
    ci_y, ci_h = np.linalg.solve(c, y), np.linalg.solve(c, h)
    precision = 1 + tau*tau*(h@ci_h)
    z = tau*(h@ci_y)/np.sqrt(precision)
    cm = c + tau*tau*np.outer(h, h)
    dense_logbf = (np.linalg.slogdet(c)[1]-np.linalg.slogdet(cm)[1])*.5
    dense_logbf += .5*(y@np.linalg.solve(c, y)-y@np.linalg.solve(cm, y))
    dense_logbf += np.log(2.) + log_ndtr(z)
    np.testing.assert_allclose(actual, dense_logbf, rtol=1e-10, atol=1e-10)


def test_selection_is_joint_map_even_when_marginal_family_map_differs():
    many_entries = [(f"fault{i}", 0, np.zeros(1)) for i in range(1000)]
    many, family_a_evidence = _atomic_physical_hypotheses(
        "fault", 1, many_entries, np.full(1000, 10.0), np.ones(1000))
    one, family_b_evidence = _atomic_physical_hypotheses(
        "line", 2, [("lineB", 0, np.zeros(1))], np.array([5.0]), np.ones(1))
    assert family_a_evidence > family_b_evidence  # marginal family MAP: fault
    joint = max([*many, *one], key=lambda row: row["logposterior"])
    assert joint["family"] == "line"  # joint family/site MAP


def test_physical_family_prior_is_normalized_over_four_families():
    assert set(PHYSICAL_CODES) == {1, 2, 3, 4}
    rows, _ = _atomic_physical_hypotheses(
        "torque", 3, [("t", 0, np.zeros(1))], np.array([2.]), np.array([1.]))
    assert np.isclose(np.exp(rows[0]["logposterior"]-rows[0]["logbf"]), .15/4)


def test_alignment_offset_is_marginalized_within_site_not_selected_as_label():
    entries = [("siteA", 0, np.zeros(1)), ("siteA", 1, np.zeros(1)),
               ("siteB", 0, np.zeros(1)), ("siteB", 1, np.zeros(1))]
    rows, _ = _atomic_physical_hypotheses(
        "fault", 1, entries, np.array([4.0, -10.0, 3.5, 3.5]), np.array([1., 9., 2., 4.]))
    selected = max(rows, key=lambda row: row["logposterior"])
    assert selected["site"] == "siteB"
    assert selected["offset_map"] == 0
    # The conditional amplitude is averaged over both alignments at the site.
    assert np.isclose(selected["amplitude"], 3.0)


def test_electrical_proposal_adjudication_uses_normalized_conditional_families(tmp_path):
    old, _ = _fixture(tmp_path)
    weights = dict(old.weights, fast_electrical_only=np.asarray(True))
    head = IntegrityGaussian(weights, tmp_path/"native_bank.npz")
    assert set(head.physical_codes) == {1, 2, 4}
    rows, _ = _atomic_physical_hypotheses(
        "line", 2, [("line", 0, np.zeros(1))], np.array([2.]),
        np.array([1.]), family_count=len(head.physical_codes))
    assert np.isclose(np.exp(rows[0]["logposterior"]-rows[0]["logbf"]), .15/3)
    assert head.score(_quiet(), 24)["decision"] == "continue"


def test_global_fault_beats_single_pmu_bias_with_same_gaussian(tmp_path):
    detector, response = _fixture(tmp_path)
    fault = np.zeros((31, 8, 4))
    fault[:4, :, 0] = .03
    fault[:4, :, 2] = 8.0
    # Replace the code-1 bank row with a broad global physical response.
    np.savez(tmp_path/"native_bank.npz", codes=np.array([1, 2, 4]),
             sites=np.array(["fault", "line", "load"]),
             response=np.stack([fault, response[1], response[2]]),
             valid_reports=np.array([31, 31, 31]), open_mask=np.zeros((3, 8), bool))
    detector = IntegrityGaussian(detector.weights, tmp_path/"native_bank.npz")
    result = detector.score(_insert_event(_quiet(), fault), onset=24)
    assert result["decision"] == "physical"
    assert result["code"] == 1
    assert result["family"] == "fault"
    assert result["site"] == "fault"
    assert result["log_posterior_odds"] > 0


def test_native_torque_signature_is_a_physical_code3_rival_to_bias(tmp_path):
    detector, _ = _fixture(tmp_path)
    # A local torque terminal response deliberately matches the integrity-bias
    # dose so the normalized family/site priors decide the exact tie.
    native = detector.weights["native_response"].copy()
    native[0, :5, 3, 0] = .015
    native[0, :5, 3, 2] = 25.0
    detector.weights["native_response"] = native
    detector.weights["native_sites"] = np.array(["torque_site"])
    raw = _quiet()
    raw[24:28, 3, 0] = .015
    raw[24:28, 3, 2] = 25.0
    result = detector.score(raw, onset=24)
    assert result["decision"] == "physical"
    assert result["code"] == 3
    assert result["family"] == "torque"
    assert result["site"] == "torque_site"


def test_bias_birth_is_local_and_accepted_clear_is_not_a_new_birth(tmp_path):
    detector, _ = _fixture(tmp_path)
    birth = detector.score(_insert_event(_quiet(), None, pmu=3), onset=24)
    assert birth["decision"] == "bias_birth"
    assert birth["code"] == 7
    assert birth["pmu"] == "PMU10"
    assert birth["pmu_index"] == 3
    assert not detector.active_biases  # score is side-effect free
    detector.accept(birth)
    assert detector.active_biases == {3: 24}
    clear = detector.score(_insert_event(_quiet(), None, pmu=3, sign=-1), onset=30)
    assert clear["decision"] == "bias_end"
    assert clear["pmu"] == "PMU10"
    assert clear["pmu_index"] == 3
    detector.accept(clear)
    assert detector.active_biases == {}
    repeated_negative = detector.score(_insert_event(_quiet(), None, pmu=3, sign=-1), onset=36)
    assert repeated_negative["decision"] != "bias_birth"


def test_dropout_is_masked_and_cannot_be_named_as_bias_pmu(tmp_path):
    detector, _ = _fixture(tmp_path)
    raw = _insert_event(_quiet(), None, pmu=3)
    raw[:, 3, 4] = 0
    raw[:, 3, :4] = np.nan
    result = detector.score(raw, onset=24)
    assert result["decision"] != "bias_birth" or result["pmu_index"] != 3
    assert 3 not in result["available_pmus"]


def test_too_few_available_pmus_is_explicitly_unusable(tmp_path):
    detector, _ = _fixture(tmp_path)
    raw = _quiet()
    raw[:, 2:, 4] = 0
    raw[:, 2:, :4] = np.nan
    result = detector.score(raw, onset=24)
    assert result["decision"] == "continue"
    assert result["usable"] is False
    assert result["reason"] == "insufficient_available_pmus"


def test_integrity_weights_keep_31_default_and_accept_explicit_32_coordinate_layout(tmp_path):
    (tmp_path / "legacy").mkdir()
    (tmp_path / "v3").mkdir()
    legacy, _ = _fixture(tmp_path / "legacy")
    v3, _ = _fixture(tmp_path / "v3", include_current_phase39=True)
    assert legacy.include_current_phase39 is False
    assert v3.include_current_phase39 is True
    raw = _quiet()
    assert legacy._window(raw, 24)[1].feature_count == 31
    assert v3._window(raw, 24)[1].feature_count == 32


def test_joint_readers_route_weight_flag_to_31_or_32_channel_projection():
    from collections import OrderedDict
    from models.joint_load import JointLoad
    from models.joint_window import JointTorque

    raw = _quiet()
    load = JointLoad.__new__(JointLoad)
    load.weights = {"include_current_phase39": np.array(True)}
    packed_load = load._window(raw, 24)
    assert packed_load[1].feature_count == 32
    assert len(packed_load[2]) == 32*26

    torque = JointTorque.__new__(JointTorque)
    torque.weights = {"include_current_phase39": np.array(True),
        "basis": np.zeros((1, 46*32)), "eigenvalues": np.zeros(1),
        "load_signatures": np.zeros((1, 46*32)), "native_response": np.zeros((1, 31, 8, 4))}
    torque.geometry = OrderedDict()
    torque.pulses = []
    raw48 = np.zeros((48, 8, 5), dtype=float)
    raw48[:, :, 4] = 1.0
    packed_torque = torque._window_model(raw48, 24)
    assert packed_torque[2].feature_count == 32
    assert len(packed_torque[0]) == 32*46


def test_score_uses_only_supplied_prefix_and_result_is_finite_json(tmp_path):
    detector, _ = _fixture(tmp_path)
    prefix = _insert_event(_quiet(), None, pmu=2)
    longer = np.concatenate([prefix, np.zeros((12, 8, 5))])
    longer[28:, :, :4] = 1e6
    longer[28:, :, 4] = 1
    first = detector.score(prefix, onset=24)
    second = detector.score(longer, onset=24)
    assert first == second
    json.dumps(first, allow_nan=False)


def test_active_torque_and_load_history_are_integrated_as_prior_factors(tmp_path):
    detector, _ = _fixture(tmp_path)
    raw = _quiet()
    result = detector.score(raw, onset=24,
                            torque_history=[{"site": "torque", "onset": 10, "end": None}],
                            load_history=[{"site": "load", "onset": 12, "end": None}])
    assert result["decision"] in {"continue", "physical", "bias_birth"}
    json.dumps(result, allow_nan=False)
