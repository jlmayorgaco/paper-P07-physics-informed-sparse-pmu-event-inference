import pytest

from models.joint_recovery import _ordered_calibration_map


def _record_worker(job):
    record_id, values = job
    return {"record": record_id, "score": sum(values), "ordered": tuple(values)}


def test_calibration_worker_map_matches_serial_values_and_order():
    jobs = [(i, [i, i + 1, i + 2]) for i in range(6)]
    serial = _ordered_calibration_map(_record_worker, jobs, workers=1)
    parallel = _ordered_calibration_map(_record_worker, jobs, workers=2)
    assert parallel == serial


def test_calibration_worker_count_must_be_positive():
    with pytest.raises(ValueError, match="workers must be at least 1"):
        _ordered_calibration_map(_record_worker, [], workers=0)
