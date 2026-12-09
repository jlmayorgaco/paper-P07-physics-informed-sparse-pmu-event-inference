"""Paired BUS8 prehistory control, with fixed common first event and blinded second source."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import fault_site_trial as trial
from cli import iekf_trial as base
from models import fault_site_certificate as cert
from models.forensic_sweep import inputs
from models.iekf_grid import DURATION
import numpy as np

DEST = trial.DEST
FREEZE = DEST/"context_freeze.json"
FOLDER = trial.RUN/"context"
LOAD_CLOCK = 178


def plan():
    from cli import forensic_stress as plant
    doc = trial.verify()
    simulator = plant.base.Plant(base.RUNTIME)
    rows = [r for r in doc["records"] if r["split"] == "test"]
    for r in rows:
        load = simulator.spec(plant.base.Event(LOAD_CLOCK, 4, "BUS8"), .10)
        r["parent"]["physical"].insert(0, load)
        r["parent"]["truth"].insert(0, load)
    return dict(freeze=base.digest(trial.FREEZE), calibration=base.digest(trial.LOCK),
                source=base.digest(Path(__file__)), records=rows, load_clock=LOAD_CLOCK,
                purpose="Matched intervention: add the same preceding BUS8 load to each of the 16 held-out "
                "records. Preserve native seed, clock, dynamics, sensor noise and hidden nuisance. Diagnostic "
                "replay conditions on the common known load; second fault onset from measured voltage. "
                "For both sites compare active and post-clearance support, using both fixed and uncertain "
                "covariance at both releases. First load applied from first affected report (command+1). "
                "Independent PMU witness and cutoffs remain locked; no training or scoring changes.")


def measure(args):
    path, sha, centroids = args
    if base.digest(path) != sha:
        raise ValueError("input differs from native receipt")
    try:
        model = trial.model
        reader = model.reader
        report = np.load(path, allow_pickle=False)
        first, y, mask, sd, scale, _ = inputs(reader, report)
        onset = cert.locate_drop(report)
        t, end = onset-first, onset-first+DURATION[1]
        load = (4, 8, 8)
        a = LOAD_CLOCK+1-first
        if t < a + DURATION[4]:
            raise ValueError("voltage onset precedes common load clearance")
        result = dict(onset=onset)
        for variant, uncertain in (("fixed",False), ("uncertain",True)):
            state = reader.grid.x0, reader.p0
            def advance(state, k, key, release=None):
                x, p = state
                if uncertain and release:
                    b = model.clearance[release]
                    p = p+b@b.T
                mode = reader.normal if key is None else reader.grid.mode(key)
                return reader.advance((x,p), y[k], mask[k], sd, mode, scale[k])
            for k in range(t):
                state, _ = advance(state, k, load if a <= k < a+DURATION[4] else None,
                                   load if k == a+DURATION[4] else None)
            sums = {}
            for bus in cert.PAIR:
                key = (1,bus,bus)
                branch, phases = state, np.zeros(2)
                for k in range(t,len(y)):
                    branch, inc = advance(branch, k, key if k < end else None, key if k == end else None)
                    phases[int(k >= end)] += inc
                sums[bus] = phases
            active, recovery = sums[35]-sums[23]
            result[variant] = dict(active=active, after=recovery, full=active+recovery)
        result["witness"] = [min(cert.PAIR, key=lambda b: np.linalg.norm(x-np.array(centroids[str(b)][i])))
                             for i,x in enumerate(cert.phase_features(report,onset))]
        return result
    except Exception as exc:
        return dict(failure=repr(exc))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze","generate","score"])
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    if args.stage == "freeze":
        base.write(FREEZE, plan())
        return
    doc = base.read(FREEZE)
    trial.verify()
    if (doc["source"] != base.digest(Path(__file__)) or doc["freeze"] != base.digest(trial.FREEZE)
            or doc["calibration"] != base.digest(trial.LOCK)):
        raise ValueError("context study changed since freeze")
    if args.stage == "generate":
        from cli import forensic_stress as plant
        if doc != json.loads(json.dumps(plan())):
            raise ValueError("context generator changed")
        FOLDER.mkdir(parents=True, exist_ok=False)
        with ProcessPoolExecutor(args.workers, initializer=plant.init_worker, initargs=(base.RUNTIME,)) as pool:
            rows = list(pool.map(trial.generate_one, [(r, FOLDER) for r in doc["records"]]))
        base.write(FOLDER/"manifest.json", dict(freeze=base.digest(FREEZE), records=rows))
        trial.archive(DEST/"context_pmu.zip", FOLDER, FOLDER.iterdir())
        return
    manifest = base.read(FOLDER/"manifest.json")
    if manifest["freeze"] != base.digest(FREEZE):
        raise ValueError("unbound observations")
    records = {r["id"]:r for r in manifest["records"]}
    if set(records) != {r["id"] for r in doc["records"]} or len(manifest["records"]) != len(records):
        raise ValueError("incomplete context inputs")
    ids = sorted(i for i in records if "failure" not in records[i])
    centers = base.read(trial.LOCK)["centroids"]
    with ProcessPoolExecutor(args.workers, initializer=trial.init_reader) as pool:
        scores = dict(zip(ids, pool.map(measure, [(FOLDER/(i+".npy"), records[i]["sha"],centers)
                                                  for i in ids]), strict=True))
    scores.update({i:r for i,r in records.items() if "failure" in r})
    base.write(DEST/"context_scores.json",scores)
    rows = []
    for r in doc["records"]:
        s = scores[r["id"]]
        if "failure" in s:
            rows.append(dict(id=r["id"],failure=s["failure"]))
            continue
        sign = 1 if r["bus"] == 35 else -1
        rows.append(dict(id=r["id"], bus=r["bus"], pair=r["pair"], onset_error=s["onset"]-r["time"],
                         witness=[b==r["bus"] for b in s["witness"]],
                         **{key:{p:sign*x for p,x in s[key].items()} for key in ("fixed","uncertain")}))
    base.write(DEST/"context_results.json",dict(freeze=base.digest(FREEZE), rows=rows,
               predictions=base.digest(DEST/"context_scores.json"), observations=base.digest(DEST/"context_pmu.zip")))


if __name__ == "__main__":
    main()
