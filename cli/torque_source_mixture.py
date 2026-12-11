"""Reproduce the retrospective, conditional source ablation on the V2 archive."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import seven_successor_trial as trial
from models.torque_source_mixture import AMPLITUDES, PRIOR, source_mixture


def evaluate(item):
    rid, report, history = item
    return dict(id=rid, **source_mixture(trial.successor.full, report, history))


def run(workers):
    trial.checked()
    pred_path = trial.DEST / "predictions.json"
    obs_path = trial.DEST / "observations.zip"
    archive = trial.base.read(pred_path)
    if archive["protocol"] != trial.base.digest(trial.DEST / "protocol.json"):
        raise ValueError("predictions refer to a different V2 protocol")
    if archive["observations"] != trial.base.digest(obs_path):
        raise ValueError("observations differ from prediction seal")
    jobs, controls = [], {}
    with zipfile.ZipFile(obs_path) as observations:
        reports = dict(trial.atlas.observed(observations))
        for row in archive["records"]:
            v2 = row["arms"]["successor"]
            if "failure" in v2:
                continue
            winner = v2["histories"][v2["winner"]]
            history = winner["history"]
            if sum(e["key"][0] == 3 for e in history) != 1:
                continue
            jobs.append((row["id"], reports[row["id"]], history))
            event = next(e for e in history if e["key"][0] == 3)
            controls[row["id"]] = (event["key"][1], winner["log_weight"])
    with ProcessPoolExecutor(workers, initializer=trial.init_reader) as pool:
        rows = list(pool.map(evaluate, jobs))
    # Read reference labels only after all predictions. The only variable graded
    # here is generator identity, conditional on the archived inferred chronology.
    results = trial.base.read(trial.DEST / "results.json")
    pred_digest = trial.base.digest(pred_path)
    if results["predictions"] != pred_digest:
        raise ValueError("the V2 grading receipt refers to different predictions")
    labels = {r["id"]: [e["i"] for e in r["events"] if e["code"] in (3, 6)]
              for r in results["records"] if r["arm"] == "successor"}
    for row in rows:
        original, score = controls[row["id"]]
        actual = row["scores"][row["buses"].index(original)][1]
        if actual is None or abs(actual - score) > 1e-6:
            raise ArithmeticError("nominal winning score disagrees with V2")
        row["v2_bus"] = original
        row["true_buses"] = labels[row["id"]]
    return dict(scope="Retrospective generator ranking at the inferred V2 times and other modes.",
                predictions_sha256=pred_digest, observations_sha256=archive["observations"],
                amplitude_multipliers=AMPLITUDES, prior=PRIOR, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    output = run(args.workers)
    encoded = json.dumps(output, indent=2, allow_nan=False)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(encoded + "\n")
