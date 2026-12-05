import numpy as np
import pytest

from models.asset_evidence import AssetEvidence


class FakeEvidence:
    families = np.array([3, 3, 3, 3])
    candidates = np.array(["G35", "G35", "G36", "G36"])
    times = np.array([0, 4, 0, 4])
    templates = np.zeros((4, 7, 32))
    templates[0, :, 0] = 1.
    templates[2, :, 0] = -1.
    mean = np.zeros(320)
    cov = np.eye(320)
    loss_onset = 20
    loss_site = "PMU6"

    def evaluate(self, raw, pubs):
        n = len(pubs)
        feat = np.zeros((n, 8, 9))
        sites = np.full((n, 8), "", dtype="<U14")
        onsets = np.full((n, 8), self.loss_onset, dtype=int)
        sites[:, 5] = self.loss_site
        return feat, sites, onsets

    def _operators(self, bits, channels):
        # Zero residual makes each source tie, exercising deterministic ranking.
        return (np.ones(32, bool), np.zeros(96), np.zeros(224), np.zeros((96, 224)),
                (np.eye(224), True), np.zeros((224, 4)), np.ones(4))


def test_returns_full_source_ranking_and_fixed_template_onset():
    adapter = AssetEvidence(FakeEvidence())
    raw = np.zeros((60, 8, 5))
    raw[:, :, 4] = 1
    raw[20:47, :, 0] = 1.
    result = adapter.evaluate(raw, np.array([47]))
    assert len(result) == 4
    candidates = result[3]
    assert candidates["sites"].shape == (1, 8)
    ranked = candidates["ranked"][0, 3]
    assert [x["site"] for x in ranked] == ["G35", "G36"]
    assert ranked[0]["onset"] == 20
    assert candidates["margin"][0, 3] > 0
    assert candidates["sites"][0, 3] == "G35"


def test_prefix_is_causal_and_ignores_nonfinite_dropped_pmu():
    adapter = AssetEvidence(FakeEvidence())
    raw = np.zeros((60, 8, 5))
    raw[:, :, 4] = 1
    raw[20:48, :, 0] = 1.
    raw[30:45, 5, 0] = np.nan
    pubs = np.array([47])
    first = adapter.evaluate(raw, pubs)[3]
    changed = raw.copy()
    changed[48:, :, :4] = 1000.
    second = adapter.evaluate(changed, pubs)[3]
    assert first["ranked"][0, 3] == second["ranked"][0, 3]


def test_mixed_candidate_carries_observed_pmu_and_torque_source():
    adapter = AssetEvidence(FakeEvidence())
    raw = np.zeros((60, 8, 5))
    raw[:, :, 4] = 1
    raw[20:47, :, 0] = 1.
    _, _, _, candidates = adapter.evaluate(raw, np.array([47]))
    assert candidates["sites"][0, 6] == "G35"
    assert candidates["pmus"][0, 6] == "PMU6"
    assert candidates["onsets"][0, 6] == candidates["onsets"][0, 3]


def test_mixed_candidate_rejects_distant_loss_onset():
    evidence = FakeEvidence()
    evidence.loss_onset = 55
    adapter = AssetEvidence(evidence)
    raw = np.zeros((60, 8, 5))
    raw[:, :, 4] = 1
    raw[20:47, :, 0] = 1.
    candidates = adapter.evaluate(raw, np.array([47]))[3]
    assert candidates["sites"][0, 6] == ""
    assert candidates["pmus"][0, 6] == ""


def test_catalogue_without_torque_has_no_mechanical_candidate():
    evidence = FakeEvidence()
    evidence.families = np.full(4, 2)
    candidates = AssetEvidence(evidence).evaluate(np.ones((60, 8, 5)), [47])[3]
    assert candidates["sites"][0, 3] == candidates["sites"][0, 6] == ""


def test_wrapped_angle_increment_uses_frozen_reference_convention():
    raw = np.zeros((8, 8, 5))
    raw[:, :, 4] = 1.
    raw[:4, 0, 1] = np.deg2rad(179.)
    raw[4:, 0, 1] = np.deg2rad(-179.)
    got = AssetEvidence._bin_means(raw, 4, 1, 0)[0, 1]
    assert got == pytest.approx(np.deg2rad(2.)/.001)


def test_mixed_batch_rows_match_individual_evaluation():
    class RowEvidence(FakeEvidence):
        def evaluate(self, raw, pubs):
            n = len(pubs)
            feat = np.zeros((n, 8, 9))
            sites = np.full((n, 8), "", dtype="<U14")
            onsets = np.broadcast_to(np.asarray(pubs)[:, None], (n, 8)).copy()
            sites[:, 5] = "PMU6"
            onsets[:, 3] = pubs - 27
            onsets[:, 5] = np.where(pubs < 50, 20, 30)
            return feat, sites, onsets

    raw = np.zeros((64, 8, 5))
    raw[:, :, 4] = 1.
    raw[20:48, :, 0] = 1.
    raw[30:58, :, 0] = 1.
    adapter = AssetEvidence(RowEvidence())
    batch = adapter.evaluate(raw, np.array([47, 57]))[3]
    for idx, pub in enumerate((47, 57)):
        single = adapter.evaluate(raw, np.array([pub]))[3]
        for key in ("sites", "onsets", "margin", "pmus"):
            np.testing.assert_array_equal(batch[key][idx], single[key][0])
        assert batch["ranked"][idx, 6] == single["ranked"][0, 6]
