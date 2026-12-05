"""Regression checks for masked likelihoods, matched physical controls and publication."""
import numpy as np
import pytest

from models.rival_evidence import PhysicalEvidence
from models.rival_reader import publish_from_scores


def small_bank(tmp_path):
    rng = np.random.default_rng(182)
    response = rng.normal(0, .02, (4, 31, 8, 4))
    path = tmp_path/"templates.npz"
    np.savez(path, codes=np.arange(1,5), sites=["BUS3","LINE1-2","BUS35","BUS4"],
             response=response, valid_reports=[31]*4)
    return PhysicalEvidence(path)


def test_prefix_available_only_and_mixed_sites(tmp_path):
    model = small_bank(tmp_path)
    raw = np.zeros((100,8,5))
    raw[...,4] = 1
    raw[63:85,2,4] = 0
    alternative = raw.copy()
    alternative[63:85,2,:4] = np.nan
    alternative[79:,:,:4] = 1.e3
    for channels in ("V","I","both"):
        left = model.evaluate(raw, [78], channels)
        right = model.evaluate(alternative[:79], [78], channels)
        for a,b in zip(left,right):
            np.testing.assert_array_equal(a,b)
        assert left[1][0,5] == "PMU6" and left[1][0,6] == "BUS35"
        assert left[1][0,7] != "PMU6"
        assert left[2][0,5] == 63


def test_paired_fit_rejects_unmatched_history(tmp_path):
    model = small_bank(tmp_path)
    records = np.zeros((2,160,8,5))
    records[...,4] = 1
    cause = dict(code=1, source="BUS3", onset=35, end=46)
    pulse = dict(code=3, source="BUS35", onset=88, end=118, strength=.1)
    rows = [dict(arm="no_second", parent="a", matched_family="j",truth=[cause]),
            dict(arm="torque35_100", parent="b", matched_family="j", truth=[cause,pulse])]
    records[1,1,0,0] = 1.
    with pytest.raises(ValueError, match="Unmatched prehistory"):
        model.fit_background(records,rows)


def test_known_native_input_recovers_amplitude_and_onset(tmp_path):
    model = small_bank(tmp_path)
    with np.load(tmp_path/"templates.npz") as archive:
        response = archive["response"][2]
    raw = np.zeros((120,8,5))
    raw[...,4] = 1.
    raw[72:100,:,:4] = 1.25*response[:28]
    features, sites, onsets = model.evaluate(raw,[99])
    assert sites[0,3] == "BUS35" and onsets[0,3] == 72
    assert features[0,3,3] == pytest.approx(1.25,abs=1e-9)
    assert features[0,3,1] == pytest.approx(1.,abs=1e-9)


def test_batch_publication_matches_each_received_report():
    pubs = np.arange(75,111,3)
    scores = np.full((len(pubs),8), -100.)
    sources = np.full(scores.shape,"",dtype="<U8")
    onsets = np.full(scores.shape,68)
    scores[:5,3], sources[:5,3] = 12., "BUS35"
    scores[5:,6], sources[5:,6], sources[5:,5] = 13., "BUS35", "PMU22"
    together, _ = publish_from_scores(pubs,scores,sources,onsets,threshold=1.)
    pieces, state = [], None
    for k in range(len(pubs)):
        r = slice(k,k+1)
        emitted, state = publish_from_scores(pubs[r],scores[r],sources[r],onsets[r],threshold=1.,state=state)
        pieces.extend(emitted)
    assert [a["code"] for a in together] == [3]
    assert pieces == together
