"""Compare the original and calibration-centered BUS35/BUS23 full-record decisions."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import fault_site_trial as trial
from cli.fault_pair_read import pair_read
from cli.iekf_trial import digest, read, write
import numpy as np


THRESHOLD = -1046.8318974888307
CALIBRATION_INPUTS = {
    "freeze.json": "6dc7bc8ab18f2bd3ff306b57ec7473dca8e92bc6b9bcf8fc2d9baf785cc6f7a8",
    "development_scores.json": "a305c44ad1c700002ca42348fd20c6e94f1710045d851def39a3076d9527c4d0",
    "calibration.json": "0ce310bfd2fb0d608521a971beb38014274ba156b5e9ca3e5a3fc8309a43cd48",
}
_centroids = None


def init_reader():
    """Initialize once per fresh prediction worker, separate from the ANDES generator."""
    global _centroids
    if _centroids is not None:
        return
    for name, expected in CALIBRATION_INPUTS.items():
        if digest(trial.DEST / name) != expected:
            raise ValueError(f"Archived calibration input changed: {name}")
    design = trial.verify()
    scores = read(trial.DEST / "development_scores.json")
    medians = []
    for bus in (23, 35):
        rows = [row for row in design["records"]
                if row["split"] == "calibration" and row["bus"] == bus]
        if len(rows) != 9 or len({row["pair"] for row in rows}) != 9:
            raise ValueError("Expected nine independent paired calibration parents per site.")
        medians.append(np.median([scores[row["id"]]["pair_full"] for row in rows]))
    if not np.isclose(np.mean(medians), THRESHOLD, rtol=0, atol=1.e-10):
        raise ValueError("The full-record threshold does not reproduce the calibration medians.")
    trial.init_reader()
    _centroids = read(trial.LOCK)["centroids"]


def _winner(score, threshold):
    if score == threshold:
        return None
    return 35 if score > threshold else 23


def predict(report, load_start=None):
    """Read one anonymous PMU array. load_start is the first affected BUS8 report."""
    init_reader()
    result = pair_read(trial.model, report, _centroids, load_start)
    out = dict(result, threshold=THRESHOLD, winner_zero=None, winner_offset=None)
    if "full" in result:
        if not np.isfinite([result["active"], result["after"], result["full"]]).all():
            raise ValueError("Nonfinite log likelihood ratio.")
        out["winner_zero"] = _winner(result["full"], 0.)
        out["winner_offset"] = _winner(result["full"], THRESHOLD)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bus8-start", type=int, metavar="K")
    args = parser.parse_args()
    write(args.output, predict(np.load(args.report, allow_pickle=False), args.bus8_start))


if __name__ == "__main__":
    main()
