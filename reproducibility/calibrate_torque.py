"""Calibrate a complete-trajectory torque alarm threshold on development only."""
import argparse
import json
import os
from pathlib import Path
import sys

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[name] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap


def scan(development, output):
    from bayes_v3.electrical import ElectricalObserver
    from models.conditional_torque import LENGTH, PRE, POST, evidence

    output.mkdir(parents=True, exist_ok=True)
    for split in ("train", "cal"):
        x = np.load(development / split / "pmu.npy", mmap_mode="r", allow_pickle=False)
        design = json.loads((development / split / "design.json").read_bytes())
        records = []
        for i, (raw, row) in enumerate(zip(x, design, strict=True)):
            if row["observation"] != "as recorded":
                continue
            network = ElectricalObserver()
            network.update(raw)
            scores = []
            for end in range(LENGTH, len(raw) + 1, 2):
                onset = end - POST
                if any(onset - PRE <= t[0] < end for t in network.transitions):
                    continue
                result = evidence(raw[end - LENGTH:end])
                if result:
                    scores.append([onset, *result])
            records.append(dict(record=i, truth=row["truth"], scores=scores))
        (output / f"{split}_scan.json").write_text(json.dumps(records), encoding="utf8")


def declarations(scores, threshold):
    alarms = []
    last = -100
    for left, peak, right in zip(scores, scores[1:], scores[2:]):
        k, site, positive, negative, amplitude = peak
        sign = 2 if positive >= negative else 3
        if (peak[sign] < threshold or k - last < 8 or peak[sign] < max(left[sign], right[sign])
                or right[0] - left[0] != 4):
            continue
        last = k
        if positive >= negative:
            alarms.append(dict(onset=k, source=site, score=positive))
    return alarms


def counts(records, threshold):
    from models.conditional_torque import POST

    hit = exact = extra = total = 0
    for row in records:
        alarms = declarations(row["scores"], threshold)
        unused = set(range(len(alarms)))
        targets = [e for e in row["truth"] if e["code"] in (3, 6)]
        total += len(targets)
        for event in targets:
            eligible = [j for j in unused if event["onset"] - POST <= alarms[j]["onset"] <= event["onset"] + 15]
            if eligible:
                j = min(eligible, key=lambda n: alarms[n]["onset"])
                unused.remove(j)
                hit += 1
                exact += alarms[j]["source"] == event["source"]
        extra += len(unused)
    return dict(events=total, hit=hit, exact=exact, extras=extra)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", type=Path, default=ROOT / "output/andes7_comparison/development")
    parser.add_argument("--output", type=Path, default=ROOT / "output/conditional_torque_development")
    parser.add_argument("--rescan", action="store_true")
    parser.add_argument("--select", action="store_true", help="write the prespecified low-extra operating point")
    args = parser.parse_args()
    bootstrap.activate()
    if args.rescan:
        scan(args.development, args.output)
    train, cal = [json.loads((args.output / f"{name}_scan.json").read_bytes()) for name in ("train", "cal")]
    frontier = [{"threshold": t, "train": counts(train, t), "cal": counts(cal, t)}
                for t in (2., 5., 10., 20., 40., 80., 160., 320., 640., 1280., 2560.)]
    print(json.dumps(frontier, indent=2))
    if args.select:
        # The incumbent detects two of four physical calibration pulses.
        feasible = [p for p in frontier if p["cal"]["hit"] >= 2 and p["train"]["hit"] >= 2]
        selected = min(feasible, key=lambda p: (p["cal"]["extras"], -p["cal"]["exact"], p["threshold"]))
        from models.conditional_torque import PARAMETERS
        with np.load(PARAMETERS, allow_pickle=False) as archive:
            fitted = {name: archive[name] for name in archive.files}
        fitted["threshold"] = selected["threshold"]
        np.savez_compressed(PARAMETERS, **fitted)
        (args.output / "selection.json").write_text(json.dumps(selected, indent=2), encoding="utf8")
