"""Evidence-boundary checks for the new prospective experiment entry point."""
import json
from pathlib import Path

import pytest

from cli import review_campaign as pipeline


def test_evidence_files_cannot_be_replaced(tmp_path):
    path = tmp_path / "record.json"
    pipeline.save(path, {"prediction": 3})
    pipeline.save(path, {"prediction": 3})
    with pytest.raises(FileExistsError):
        pipeline.save(path, {"prediction": 4})
    assert json.loads(path.read_text()) == {"prediction": 3}


def test_freeze_detects_a_changed_candidate(tmp_path, monkeypatch):
    run = tmp_path / "run"
    run.mkdir()
    code = tmp_path / "candidate.py"
    code.write_text("parameter = 1\n")
    def material(_run):
        return {"candidate": pipeline.sha(code)}
    monkeypatch.setattr(pipeline, "material", material)
    root = tmp_path / "repo"
    (root / "reproducibility").mkdir(parents=True)
    (root / "reproducibility/review_campaign_protocol.json").write_text("{}")
    monkeypatch.setattr(pipeline, "ROOT", root)
    pipeline.freeze(run)
    pipeline.check_freeze(run)
    code.write_text("parameter = 2\n")
    with pytest.raises(ValueError, match="changed after the freeze"):
        pipeline.check_freeze(run)


def test_measurement_clock_cannot_be_used_for_primary_blind(tmp_path):
    with pytest.raises(ValueError, match="actual elapsed-time"):
        pipeline.replay(tmp_path, tmp_path, "blind", "published", "measurement", 1)


def test_freeze_cannot_follow_the_seed_draw(tmp_path):
    (tmp_path / "draw.json").write_text("{}")
    with pytest.raises(ValueError, match="precede"):
        pipeline.freeze(tmp_path)


def test_cannot_open_primary_labels_with_only_a_selected_reader(tmp_path):
    with pytest.raises(ValueError, match="all four prespecified"):
        pipeline.score(tmp_path, tmp_path, "blind", ["joint"])


def test_robustness_also_requires_elapsed_clock(tmp_path):
    with pytest.raises(ValueError, match="actual elapsed-time"):
        pipeline.replay(tmp_path, tmp_path, "robustness/measurement/noise_0p1", "joint", "measurement", 1)


def test_source_drift_invalidates_calibration_and_blocks_selection(tmp_path, monkeypatch):
    from models import joint_recovery
    repo = tmp_path / "repo"
    for name in ("cli/review_campaign.py", "reproducibility/bootstrap.py", "models/reader.py"):
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("version = 1\n")
    monkeypatch.setattr(pipeline, "ROOT", repo)
    run = tmp_path / "run"
    for split in ("train", "cal"):
        directory = run / "development_balanced" / split
        directory.mkdir(parents=True)
        (directory / "pmu.npy").write_bytes(b"unchanged fixture")
        (directory / "design.json").write_text("[]")
    def fit(_train, destination, **_kwargs):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"fitted weights")
        return {"fixture": True}
    def calibrate(_cal, destination, _source, **_kwargs):
        destination.write_bytes(b"completed weights")
        (repo / "models/reader.py").write_text("version = 2\n")
        return {"sha256": pipeline.sha(destination)}
    monkeypatch.setattr(joint_recovery, "fit", fit)
    monkeypatch.setattr(joint_recovery, "calibrate", calibrate)
    with pytest.raises(ValueError, match="source/data drift"):
        pipeline.calibrate_variant(run, "joint-final", 1)
    assert (run / "weights/joint-final_invalid.json").is_file()
    assert not (run / "weights/joint-final_calibration.json").exists()
    assert (run / "weights/joint_torque_final.npz").read_bytes() == b"completed weights"
    with pytest.raises(ValueError, match="only implementation-locked"):
        pipeline.select_joint(run)
