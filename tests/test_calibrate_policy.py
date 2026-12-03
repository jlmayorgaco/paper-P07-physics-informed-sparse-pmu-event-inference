import json
import math

import numpy as np
import pytest

from cli import calibrate_policy as policy


def _spawn_safe_worker(item):
    return item[0], sum(item[1])


def test_frontier_uses_micro_f1_then_fewer_extras_then_larger_c():
    trials = [
        {"C": 1, "event_micro_f1": .8, "extras": 4},
        {"C": 10, "event_micro_f1": .8, "extras": 3},
        {"C": 100, "event_micro_f1": .8, "extras": 3},
        {"C": 1000, "event_micro_f1": .79, "extras": 0},
    ]
    assert policy.select_frontier(trials)["C"] == 100


def test_decision_cost_converts_to_the_correct_score_units():
    assert policy.birth_threshold(100, posterior_odds=True) == pytest.approx(math.log(100))
    assert policy.birth_threshold(100) == pytest.approx(math.log(19)+math.log(100))
    with pytest.raises(ValueError):
        policy.birth_threshold(0)


@pytest.mark.parametrize("changed", ["source", "data"])
def test_source_and_data_guard_rejects_any_drift(changed):
    source_before, data_before = {"model.py": "a"}, {"cal/pmu.npy": "b"}
    source_after, data_after = dict(source_before), dict(data_before)
    if changed == "source":
        source_after["model.py"] = "changed"
    else:
        data_after["cal/pmu.npy"] = "changed"
    with pytest.raises(policy.SourceDriftError):
        policy._guard_unchanged(source_before, source_after, data_before, data_after)


def test_workers_one_and_two_preserve_ordered_worker_results():
    jobs = [(i, [i, i+1, 2*i]) for i in range(6)]
    expected = policy._ordered_map(_spawn_safe_worker, jobs, workers=1)
    assert policy._ordered_map(_spawn_safe_worker, jobs, workers=2) == expected


def test_policy_replay_builds_fixed_model_sets_threshold_and_uses_all_prefixes(monkeypatch):
    class FakeTorque:
        weights = {"threshold": np.asarray(-999.)}

    class FakeReader:
        def __init__(self):
            self.torque = FakeTorque()
            self.lengths = []
        def predict(self, prefix):
            self.lengths.append(len(prefix))
            return [{"code": 3, "source": "BUS32", "published": 90,
                     "detected": 89, "onset_est": 80}]

    reader = FakeReader()
    monkeypatch.setattr("models.joint_observer.build", lambda path: reader)
    raw = np.zeros((720, 8, 5), dtype=np.float32)
    monkeypatch.setattr(policy, "_WORKER_PMU", raw[None, ...])
    c_value, threshold = 100, math.log(19)+math.log(100)
    record_id, alarms = policy._replay_record((0, c_value, threshold, "frozen.npz"))
    assert record_id == 0
    assert reader.torque.weights["threshold"] == pytest.approx(threshold)
    assert reader.lengths == list(range(1, 721))
    assert alarms[0]["publish_call_end_seconds"] == 3.


def test_score_summary_reports_micro_f1_and_budget_failure_without_filtering():
    def fake_scorer(design, records, *, rate_hz, deadline_s, block_count):
        assert rate_hz == 30 and deadline_s == 1.5 and block_count == 1
        return {"point_metrics": {"macro_f1": .7, "detection": .8,
                                  "family": .6, "joint": .5, "extras": 9.},
                "counts": {"events": 10, "detected": 8, "family": 6,
                           "joint": 5, "extras": 9},
                "by_class": {}, "extras_by_code": {"3": 9},
                "fault_open_confusion": {}, "fault_and_torque_extras": {}}
    trial = policy._score_threshold([{"block": 0}], [], 10, 1.0, fake_scorer)
    assert trial["event_micro_f1"] == pytest.approx(12/27)
    assert trial["metrics"]["joint"] == .5
    assert trial["extras"] == 9
    assert trial["within_extra_alarm_budget"] is False


def test_immutable_rows_detect_tampering_and_refuse_overwrite(tmp_path):
    path = tmp_path/"row.json"
    row = {"record": 1, "identity": {"C": 1}, "alarms": []}
    row["row_sha256"] = policy._row_digest(row)
    policy._write_immutable_json(path, row)
    assert policy._read_valid_row(path, identity={"C": 1}, record=1) == row
    with pytest.raises(FileExistsError):
        policy._write_immutable_json(path, {**row, "alarms": [{"code": 3}]})
    damaged = json.loads(path.read_text())
    damaged["alarms"].append({"code": 3})
    path.write_text(json.dumps(damaged))
    with pytest.raises(ValueError, match="checksum"):
        policy._read_valid_row(path, identity={"C": 1}, record=1)
