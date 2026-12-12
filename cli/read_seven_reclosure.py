"""Read a P07 PMU record with the frozen full-history and post-reclosure estimators."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import seven_reclosure_trial as trial
import numpy as np


def read(path):
    trial.check()
    trial.init_reader()
    report = np.load(path, allow_pickle=False)
    if report.ndim != 3 or report.shape[1:] != (8, 5):
        raise ValueError("expected a P07 NumPy array with shape (reports, 8, 5)")
    result = trial.predict_one(("input", report))
    if "forecast_blend" not in result["arms"]:
        raise ValueError(result.get("failure", "no integrated result"))
    return result["arms"]["forecast_blend"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    print(json.dumps(read(args.report), indent=2, allow_nan=False))
