"""Recount selected CAL engineering profiles; these are not blind results."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility.verify_results import recount


def main():
    folder = ROOT / "reproducibility/review_development"
    pairs = (("preflight_predictions.json", "shared_window_preflight.json"),
             ("support_preflight_predictions.json", "shared_window_support_preflight.json"))
    for prediction_name, result_name in pairs:
        prediction_path = folder / prediction_name
        result = json.loads((folder / result_name).read_text(encoding="utf-8"))
        if hashlib.sha256(prediction_path.read_bytes()).hexdigest() != result["predictions_sha256"]:
            raise ValueError("prediction hash mismatch")
        prediction = json.loads(prediction_path.read_text(encoding="utf-8"))
        records = prediction["rows"]
        if any(row["status"] != "complete" for row in records):
            raise ValueError("incomplete engineering profile")
        truth = [{"truth": row["truth"]} for row in records]
        alarms = [{"record": i, "alarms": row["alarms"]} for i, row in enumerate(records)]
        metrics, confusion = recount(truth, alarms)
        if confusion != result["confusion"] or any(abs(metrics[k]-result["point_metrics"][k]) > 1e-12 for k in metrics):
            raise ValueError("recount disagrees with the recorded result")
        print(json.dumps({"artifact": result_name, "scope": result["scope"],
                          "counts": result["counts"], "advance_to_blind": False}))


if __name__ == "__main__":
    main()
