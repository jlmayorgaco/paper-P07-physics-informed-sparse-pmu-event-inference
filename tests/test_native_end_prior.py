from __future__ import annotations

import json

import numpy as np
import pytest

from models.native_end_prior import NativeEndPrior, geometric_mle_hazard, load_native_end_prior
from models.native_duration_prior import load_duration_prior
from scripts.export_native_end_prior import unique_train_durations


def test_unique_durations_count_a_physical_event_once_across_views():
    event = {"code": 1, "source": "BUS11", "onset": 10, "end": 14, "duration": 4}
    rows = [
        {"split": "train", "parent": "p1", "physical_truth": [event]},
        {"split": "train", "origin_parent": "p1", "parent": "p1::overlay", "physical_truth": [event]},
        {"split": "train", "parent": "p2", "physical_truth": [
            {"code": 2, "source": "LINE3-4", "onset": 20, "end": 23, "duration": 3}]},
    ]
    durations, audit = unique_train_durations(rows)
    assert durations == {"fault": [4], "line": [3]}
    assert audit["unique_physical_parents"] == 2
    assert audit["repeated_integrity_views_ignored"] == 1


def test_unique_durations_reject_view_disagreement_and_nontrain():
    e1 = {"code": 1, "source": "BUS11", "onset": 10, "end": 14, "duration": 4}
    e2 = {"code": 1, "source": "BUS11", "onset": 10, "end": 15, "duration": 5}
    with pytest.raises(ValueError, match="disagree"):
        unique_train_durations([
            {"split": "train", "parent": "p", "physical_truth": [e1]},
            {"split": "train", "origin_parent": "p", "physical_truth": [e2]},
        ])
    with pytest.raises(ValueError, match="split=train"):
        unique_train_durations([{"split": "cal", "parent": "p", "physical_truth": []}])


def test_parent_ids_are_namespaced_across_source_campaigns():
    event = {"code": 1, "source": "BUS11", "onset": 10, "end": 14, "duration": 4}
    rows = [{"split": "train", "parent": f"{origin}::p1", "origin_parent": "p1",
             "origin_campaign_uid": origin, "physical_truth": [event]}
            for origin in ("campaign-A", "campaign-B")]
    durations, audit = unique_train_durations(rows)
    assert durations['fault'] == [4, 4]
    assert audit['unique_physical_parents'] == 2


def test_geometric_hazard_is_soft_and_has_no_duration_cutoff():
    prior = NativeEndPrior(.25, .5, 4, 2, "a", "b")
    assert prior.hazard("fault") == .25
    assert prior.log_survival("fault", 10) == pytest.approx(10*np.log(.75))
    assert prior.log_duration_probability("line", 1000) < 0


def test_geometric_mle_and_reader_loader_contract(tmp_path):
    assert geometric_mle_hazard([2, 4, 6]) == pytest.approx(1/4)
    with pytest.raises(ValueError, match="positive integers"):
        geometric_mle_hazard([0, 3])
    npz_path = tmp_path / "end_prior.npz"
    np.savez_compressed(npz_path, hazards=np.asarray([.1, .2]), event_counts=np.asarray([3, 4]))
    import hashlib
    (tmp_path / "end_prior.json").write_text(json.dumps({
        "npz_sha256": hashlib.sha256(npz_path.read_bytes()).hexdigest(),
        "families": {"fault": {"event_count": 3}, "line": {"event_count": 4}},
        "source": {"design_sha256": "a", "manifest_sha256": "b"}}), encoding="utf-8")
    assert load_duration_prior(tmp_path) == {1: .1, 2: .2}


def test_loader_checks_npz_hash(tmp_path):
    np.savez_compressed(tmp_path / "end_prior.npz", hazards=np.asarray([.1, .2]),
                        event_counts=np.asarray([3, 4]))
    (tmp_path / "end_prior.json").write_text(json.dumps({
        "npz_sha256": "wrong", "families": {"fault": {"event_count": 3},
                                             "line": {"event_count": 4}},
        "source": {"design_sha256": "a", "manifest_sha256": "b"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="hash"):
        load_native_end_prior(tmp_path)
