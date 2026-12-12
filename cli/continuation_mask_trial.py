"""Apply calibration by the actual PMU29 availability during acquisition."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import continuation_trial as trial
import numpy as np
from threadpoolctl import threadpool_limits

LOCK = trial.DEST/"availability.json"


def view(report):
    flags = report[:, :, 4]==1
    active_frames = flags.any(axis=1)
    live = flags[active_frames, trial.m.PMUS.index(29)]
    if not live.size:
        raise ValueError("no acquired frames")
    return "absent" if not live.any() else "full" if live.all() else "gap"


def freeze():
    trial.check()
    trial.plant.write(LOCK, dict(method=trial.plant.digest(trial.METHOD),
        source=trial.plant.old.code_hash(["cli/continuation_mask_trial.py"]),
        definition="Determine instrument availability over acquired frames (at least one reporting PMU). "
                   "Never-reporting PMU29 = absent, always reporting on acquired frames = full, else gap. "
                   "Historical records include a common 45-frame empty startup prefix. The original reader "
                   "treated the full view as gap for calibration selection. This amendment is limited to "
                   "selecting the availability stratum. All scores, fits, design and endpoints are frozen."))


def check():
    d = trial.plant.read(LOCK)
    assert d["method"]==trial.plant.digest(trial.METHOD) and d["source"]==trial.plant.old.code_hash(d["source"])
    return trial.check()


def predict(split):
    trial.previous.base.block_plant()
    reader, bank = check()
    settings = trial.limits() if split=="test" else None
    if split=="test":
        check_predictions("cal")
    rows = []
    for rid, report in trial.panel.reports(split):
        row = dict(id=rid)
        if report is None:
            row["failure"] = "ANDES generation"
        else:
            try:
                row.update(trial.method.read_record(report, reader, bank))
                row["view"] = view(report)
                if settings:
                    row["arms"] = {a:trial.previous.base.publish(r, settings[a][row["view"]])
                                   for a,r in row["arms"].items()}
            except (ArithmeticError, ValueError, np.linalg.LinAlgError) as exc:
                row["failure"] = repr(exc)
        rows.append(row)
    trial.plant.write(trial.DEST/(split+"_predictions.json"), dict(method=trial.plant.digest(trial.METHOD),
        availability=trial.plant.digest(LOCK), calibration=trial.plant.digest(trial.CAL) if settings else None,
        generation=trial.plant.digest(trial.DEST/(split+"_generation.json")),rows=rows))


def check_predictions(split):
    check()
    d = trial.plant.read(trial.DEST/(split+"_predictions.json"))
    if d.get("availability")!=trial.plant.digest(LOCK):
        raise ValueError("prediction uses a different mask definition")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("freeze","cal-predict","calibrate","test-predict","grade","verify"))
    action = p.parse_args().action
    with threadpool_limits(limits=1):
        if action=="freeze": freeze()
        elif action.endswith("-predict"): predict(action.split("-")[0])
        elif action=="calibrate":
            check_predictions("cal")
            trial.calibrate()
        else:
            check_predictions("cal")
            check_predictions("test")
            results=trial.grade()
            if action=="grade": trial.plant.write(trial.DEST/"results.json",results)
            else: assert results==trial.plant.read(trial.DEST/"results.json")
