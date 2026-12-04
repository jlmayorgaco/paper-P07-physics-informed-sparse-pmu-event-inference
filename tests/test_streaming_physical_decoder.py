"""Causal integration tests for the joint streaming input decoder."""
from __future__ import annotations

import numpy as np
from types import SimpleNamespace

from models.autonomous_native_reader import AutonomousNativeReader
from models.streaming_physical_decoder import StreamingPhysicalDecoder
from models.source_moments import source_moments
from test_physical_input_tracker import _add_inputs, _report, _tracker


def _prior_fit(path):
    np.savez(path, pulse_mean=np.array(.1), pulse_variance=np.array(.2),
             load_mean=np.array(.2), load_variance=np.array(.3),
             bias_mean=np.array(.1), bias_variance=np.array(.4))
    return path


def test_decoder_streams_all_input_families_and_keeps_birth_load_template_separate(tmp_path):
    tracker = _tracker()
    decoder = StreamingPhysicalDecoder(tracker, _prior_fit(tmp_path/"priors.npz"),
                                       false_action_cost=1e30, window=8)
    row0 = tracker.step(_report(.05))
    decoder.update(row0, decide=False)
    row1 = tracker.step(_report(.04))
    decoder.update(row1, decide=False)
    labels = decoder.latest_birth.labels
    B, D, Dnew, live = decoder._templates(row1)
    load_col = next(i for i, label in enumerate(labels) if label[:2] == (4, 6))
    bias_col = next(i for i, label in enumerate(labels) if label[:2] == (7, 10))
    np.testing.assert_allclose(B[:tracker.np, load_col], row1["Gamma_load_in"][:, 1])
    np.testing.assert_allclose(D[:, load_col], row1["D_load_current"][live, 1])
    assert np.count_nonzero(Dnew[:, load_col]) == 0
    assert Dnew.shape[0] == row1["innovation"].shape[0]
    assert np.any(D[:, bias_col] != 0.)


def test_decoder_checkpoint_replay_reproduces_streaming_scores(tmp_path):
    tracker = _tracker()
    decoder = StreamingPhysicalDecoder(tracker, _prior_fit(tmp_path/"priors.npz"),
                                       false_action_cost=1e30, window=8)
    for value in (.05, .02, -.01):
        decoder.update(tracker.step(_report(value)), decide=False)
    tstate, dstate = tracker.snapshot(), decoder.snapshot()
    next_report = _report(.03)
    decoder.update(tracker.step(next_report), decide=False)
    score = decoder.latest_birth.log_bayes_factors.copy()
    tracker.restore(tstate)
    decoder.restore(dstate)
    decoder.update(tracker.step(next_report), decide=False)
    np.testing.assert_allclose(decoder.latest_birth.log_bayes_factors, score,
                               atol=1e-11, rtol=1e-11)


def test_decoder_snapshot_reuses_immutable_labels_but_owns_numeric_arrays(tmp_path):
    tracker = _tracker()
    _add_inputs(tracker, [(3, 35)], [.2])
    tracker.step(_report(0.))
    decoder = StreamingPhysicalDecoder(tracker, _prior_fit(tmp_path/'priors.npz'),
                                       false_action_cost=1e30, window=8)
    for value in (.05, .02, -.01):
        decoder.update(tracker.step(_report(value)), decide=False)
    decoder.decisions.append(dict(report=2, selected=['end', 0], log_odds=1.5))

    checkpoint = decoder.snapshot()
    copied, decisions = checkpoint
    copied_birth = copied[4]
    copied_end = copied[5][0]
    birth_scores = copied_birth.log_bayes_factors.copy()
    end_scores = copied_end.log_bayes_factors_vs_continuation.copy()
    row_innovation = copied[6]['innovation'].copy()
    assert copied_birth.labels is decoder.latest_birth.labels
    assert copied_end.labels is decoder._latest_end_results[0].labels
    assert copied_birth._state_sensitivity_a is copied[0]._ua
    assert copied_birth.final_sensitivities is not decoder.latest_birth.final_sensitivities
    assert not np.shares_memory(copied_birth.final_sensitivities,
                                decoder.latest_birth.final_sensitivities)
    assert decisions == ((2, ('end', 0), 1.5),)

    # Mutating every source-side mutable value after the checkpoint must not
    # alter either the saved scores or the restored decision history.
    decoder.latest_birth.log_bayes_factors[:] = -999.
    decoder._latest_end_results[0].log_bayes_factors_vs_continuation[:] = -888.
    decoder._latest_row['innovation'][:] = -777.
    decoder.decisions[0]['selected'][0] = 'mutated'
    decoder.restore(checkpoint)
    np.testing.assert_array_equal(decoder.latest_birth.log_bayes_factors, birth_scores)
    np.testing.assert_array_equal(decoder._latest_end_results[0].log_bayes_factors_vs_continuation,
                                  end_scores)
    np.testing.assert_array_equal(decoder._latest_row['innovation'], row_innovation)
    assert decoder.decisions == [dict(report=2, selected=['end', 0], log_odds=1.5)]
    assert decoder.latest_birth.labels is copied_birth.labels
    assert decoder._latest_end_results[0].labels is copied_end.labels
    assert decoder.latest_birth._state_sensitivity_a is decoder.births._ua
    decoder.latest_birth.log_bayes_factors[:] = 123.
    decoder.restore(checkpoint)
    np.testing.assert_array_equal(decoder.latest_birth.log_bayes_factors, birth_scores)
    assert decoder.latest_birth.log_bayes_factors is not copied_birth.log_bayes_factors
    assert decoder.latest_birth._state_sensitivity_a is decoder.births._ua


def test_decoder_decision_path_is_prefix_bounded_and_high_cost_suppresses_actions(tmp_path):
    tracker = _tracker()
    decoder = StreamingPhysicalDecoder(tracker, _prior_fit(tmp_path/"priors.npz"),
                                       false_action_cost=1e30, window=8)
    emitted = []
    for k in range(26):
        row = tracker.step(_report(0.))
        emitted.extend(decoder.update(row))
        if k < 24:
            assert not decoder.decisions
    assert not emitted
    assert decoder.decisions
    assert all(item["report"] <= tracker.index for item in decoder.decisions)


def test_pure_loss_posterior_mixes_only_physical_onsets_inside_association_radius():
    reader = object.__new__(AutonomousNativeReader)
    reader.association_radius = 10
    reader.decoder = SimpleNamespace(latest_birth=SimpleNamespace(
        labels=((3, 35, 90), (4, 5, 110), (4, 6, 111), (7, 10, 100)),
        log_bayes_factors=np.array([2., 1., 8., 20.])))
    posterior = reader._mixed_mass({"onset": 100})
    # Exactly-on-boundary physical candidates (age +/-10) are included, the
    # +11 load and arbitrarily large PMU-bias evidence are excluded.
    physical_log_mass = np.log(.1)+np.logaddexp(2., 1.)-np.log(2.)
    expected = np.exp(physical_log_mass-np.logaddexp(np.log(.9), physical_log_mass))
    assert np.isclose(posterior, expected)


def test_unresolved_network_hypothesis_prevents_a_confident_input_announcement(tmp_path):
    tracker = _tracker()
    decoder = StreamingPhysicalDecoder(tracker, _prior_fit(tmp_path/'priors.npz'),
                                        false_action_cost=1000., window=32)
    for _ in range(36):
        decoder.update(tracker.step(_report()), decide=False)
    decoder.latest_birth.log_bayes_factors[:] = -100.
    choice = next(j for j, label in enumerate(decoder.latest_birth.labels)
                  if label[0] == 3 and label[-1] <= tracker.index-10)
    decoder.latest_birth.log_bayes_factors[choice] = 100.
    assert decoder.decide_current(network_masses=[101.]) == []
    assert decoder.history == []
    assert decoder.decisions[-1]['selected'][0] == 'network'


def test_timed_bank_source_moments_commit_through_the_real_decoder_interface(tmp_path):
    tracker = _tracker()
    decoder = StreamingPhysicalDecoder(tracker, _prior_fit(tmp_path/'priors.npz'),
                                        false_action_cost=1000., window=32)
    for _ in range(36):
        decoder.update(tracker.step(_report()), decide=False)
    assert not hasattr(decoder.latest_birth, 'null')
    decoder.latest_birth.log_bayes_factors[:] = -100.
    choice = next(j for j, label in enumerate(decoder.latest_birth.labels)
                  if label[:2] == (3, 35) and label[-1] <= tracker.index-10)
    decoder.latest_birth.log_bayes_factors[choice] = 100.
    prior_dimension = tracker.n
    emitted = decoder.decide_current()
    assert len(emitted) == 1 and emitted[0]['code'] == 3
    assert emitted[0]['source'] == 'BUS35'
    assert tracker.n == prior_dimension+1
    assert np.isfinite(tracker.filter.mean).all()
    assert np.isfinite(tracker.filter.covariance).all()


def test_refined_component_evidence_can_veto_an_initially_confident_birth(tmp_path):
    tracker = _tracker()
    calls = []

    def refine(bank, choice, indices):
        calls.append((choice, indices.copy()))
        moments = source_moments(bank, [choice])
        return dict(index=choice, mean_aug=moments['mean_aug'],
                    covariance_aug=moments['cov_aug'], log_bayes_factor=-100.)

    decoder = StreamingPhysicalDecoder(tracker, _prior_fit(tmp_path/'priors.npz'),
        false_action_cost=1000., window=32, birth_refiner=refine)
    for _ in range(36):
        decoder.update(tracker.step(_report()), decide=False)
    decoder.latest_birth.log_bayes_factors[:] = -100.
    choice = next(j for j, label in enumerate(decoder.latest_birth.labels)
                  if label[:2] == (3, 35) and label[-1] <= tracker.index-10)
    decoder.latest_birth.log_bayes_factors[choice] = 100.
    prior_dimension = tracker.n
    assert decoder.decide_current() == []
    assert len(calls) == 1 and calls[0][0] == choice
    assert decoder.decisions[-1]['refined'] is True
    assert decoder.history == [] and tracker.n == prior_dimension


def test_refinement_moments_are_committed_with_source_evidence_not_a_second_prior(tmp_path):
    tracker = _tracker()
    replacement = {}

    def refine(bank, choice, indices):
        moments = source_moments(bank, [choice])
        mean = moments['mean_aug'].copy()
        mean[-1] = 1.7
        replacement.update(index=choice, mean_aug=mean,
            covariance_aug=moments['cov_aug'], log_bayes_factor=120.)
        return replacement

    prior_path = _prior_fit(tmp_path/'priors.npz')
    decoder = StreamingPhysicalDecoder(tracker, prior_path,
        false_action_cost=1000., window=32, birth_refiner=refine)
    original_priors = dict(decoder.priors)
    for _ in range(36):
        decoder.update(tracker.step(_report()), decide=False)
    decoder.latest_birth.log_bayes_factors[:] = -100.
    choice = next(j for j, label in enumerate(decoder.latest_birth.labels)
                  if label[:2] == (3, 35) and label[-1] <= tracker.index-10)
    decoder.latest_birth.log_bayes_factors[choice] = 100.
    emitted = decoder.decide_current()
    assert len(emitted) == 1
    np.testing.assert_allclose(tracker.filter.mean, replacement['mean_aug'], atol=1e-10)
    np.testing.assert_allclose(tracker.filter.covariance, replacement['covariance_aug'], atol=1e-10)
    assert emitted[0]['amplitude_scale'] == 1.7
    assert decoder.priors == original_priors
