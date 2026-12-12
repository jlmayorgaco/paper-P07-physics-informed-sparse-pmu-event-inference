"""Localize one queried BUS35/BUS36 torque after the registered LINE16-17 reclosure."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import torque_forecast_blend as trial
import numpy as np


def localize(report):
    trial.checked()
    fit = trial.spec.read(trial.FIT)
    if (fit["freeze"] != trial.spec.digest(trial.LOCK)
            or fit["calibration"] != trial.spec.digest(trial.DEST/"cal_predictions.json")):
        raise ValueError("registered localization thresholds have changed")
    trial.spec.first.forbid_plant()
    scores = trial.Forecaster().read(report, fit["thresholds"])
    arm = "forecast_blend"
    odds = scores["scores"][arm]
    return dict(top_bus=35 if odds>=0 else 36, published_buses=scores["sites"][arm],
                score_35_over_36=odds, publication_threshold=fit["thresholds"][arm],
                estimated_reclosure_frame=scores["release"], recovery=scores["estimates"][arm],
                scope="One torque in the registered 300..405 window after a 24-report LINE16-17 opening. "
                      "Candidate buses 35 and 36; eight complete P07 PMU streams at 30 Hz.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="P07 NumPy array with shape (reports, 8, 5)")
    args = parser.parse_args()
    print(json.dumps(localize(np.load(args.report, allow_pickle=False)), indent=2, allow_nan=False))
