"""Shared-prefix replay equivalence with a linear Gaussian mode switch."""
from types import SimpleNamespace
import numpy as np
import pytest

from models.autonomous_native_reader import AutonomousNativeReader
from models.cached_gaussian import CachedGaussianFilter


class Tracker:
    def __init__(self):
        self.filter = CachedGaussianFilter(np.zeros(1), np.eye(1))
        self.index = -1
        self.mode = False
        self.calls = []

    def step(self, report, current_readout=None):
        self.index += 1
        self.calls.append(self.index)
        self.filter.predict(np.eye(1), np.eye(1)*.03)
        offset = np.array([.7*int(self.mode)+(-.4 if current_readout is not None else 0.)])
        self.filter.update(np.array([report[0, 0]]), np.eye(1), np.eye(1)*.2, offset=offset)
        return {'index': self.index}

    def apply_mode_now(self, _code, _site, active=True):
        self.mode = bool(active)

    def snapshot(self):
        return dict(mean=self.filter.mean.copy(), covariance=self.filter.covariance.copy(),
            log_evidence=self.filter.log_evidence, report_count=self.filter.report_count,
            index=self.index, mode=self.mode)

    def restore(self, state):
        self.filter = CachedGaussianFilter(state['mean'], state['covariance'])
        self.filter.log_evidence = state['log_evidence']
        self.filter.report_count = state['report_count']
        self.index, self.mode = state['index'], state['mode']
        self.calls = []


class Decoder:
    def update(self, _row, decide=False):
        assert not decide

    def snapshot(self):
        return None

    def restore(self, _state):
        pass


@pytest.mark.parametrize('code,terminals,shared_end', [(1, {}, 4), (2, {'LINE_A': [0]}, 3)])
def test_reusing_unaffected_prefix_preserves_posterior_and_absolute_evidence(code, terminals, shared_end):
    reader = object.__new__(AutonomousNativeReader)
    reader.tracker, reader.decoder = Tracker(), Decoder()
    reader.controls = {}
    reader.proposer = SimpleNamespace(terminals=terminals)
    reader.raw = np.zeros((10, 8, 5))
    reader.raw[:, 0, 0] = np.linspace(-.2, 1., 10)
    reader.cost = 1000.
    checkpoints = {}
    for k, frame in enumerate(reader.raw):
        reader.tracker.step(frame)
        checkpoints[k] = reader._core_snapshot()
    proposal = dict(code=code, site='LINE_A', closing=False)

    def replay(start):
        return reader._replay_candidate(checkpoints[start], start, 9, proposal, 4,
            density_caps=np.full(9-start, 1e6), log_prior=-5., reference_ll=-1e12,
            reference_mass=0., candidate_count=1)[0]

    ordinary = replay(2)
    reused = replay(shared_end)
    assert reader.tracker.calls == list(range(shared_end+1, 10))
    np.testing.assert_allclose(reused['mean'], ordinary['mean'], atol=1e-14, rtol=1e-14)
    np.testing.assert_allclose(reused['covariance'], ordinary['covariance'], atol=1e-14, rtol=1e-14)
    assert reused['log_evidence'] == pytest.approx(ordinary['log_evidence'], abs=1e-13)
