"""Freeze, calibrate and test pruning and source resolution on paired new ANDES faults."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
import zipfile

for env in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[env] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import iekf_trial as base
from cli.forensic_sweep_trial import archive
from models import fault_site_certificate as cert

DEST = ROOT / "reproducibility/fault_site_certificate"
RUN = ROOT / "output/fault_site_certificate"
GRID = ROOT / "reproducibility/iekf/grid.json"
FREEZE = DEST / "freeze.json"
LOCK = DEST / "calibration.json"
SOURCES = [n for n in base.SOURCES if n != "models/__init__.py"] + [
    "models/forensic_sweep.py", "cli/forensic_sweep_trial.py", "models/fault_site_certificate.py",
    "cli/fault_site_trial.py", "tests/test_fault_site_certificate.py"]


def hashes():
    return {name: hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for name in SOURCES}


def protocol():
    from cli import forensic_stress as plant
    p = plant.base.Plant(base.RUNTIME)
    rng = np.random.default_rng(77129031)
    records = []
    for pair in range(20):
        split = "reference" if pair < 3 else ("calibration" if pair < 12 else "test")
        clock = int(rng.integers(340, 421))
        nuisance = rng.uniform(-.006, .006, 2).tolist()
        inertia = float(rng.choice([1., 1.2]))
        rho = float(rng.choice([0., .001]))
        seed = int(rng.integers(1300000, 90000000))
        for bus in cert.PAIR:
            name = rng.bytes(8).hex()
            row = (name, nuisance, ((clock, 1, f"BUS{bus}", 1.),), ())
            parent = plant.nominal_parent(p, row, seed)
            records.append(dict(id=name, pair=pair, split=split, bus=bus, time=clock,
                                inertia=inertia, rho=rho, parent=parent))
    return dict(sources=hashes(), native=p.runtime_hashes, case=p.case_hash,
                versions={k: version(k) for k in ("numpy", "scipy", "andes")},
                epsilon=cert.EPSILON, alpha=cert.ALPHA, records=records,
                primary="39 locations conditional on one shunt at strongest observed voltage drop. "
                "Uniform site prior. Model 90% credible set with 1% pruning budget UNION split-calibrated plausible sites.",
                calibration="Three reference pairs for the independent centroid witness only. Nine new matched "
                "parents per bus calibrate the min(active gap,full gap) with each missing score replaced "
                "by its upper bound. Use maximum of the two class quantiles. Lock before test generation.",
                attribution="Independent eight-PMU witness supports separability in a phase if correct for "
                "at least 7 of 8 test parents at EACH site in that phase. Recovery reversals are physical "
                "pair-odds correct during the fault and wrong in total. Also count errors already active, "
                "recovery repairs and the sign of recovery-only evidence. Otherwise attribution can be inconclusive.",
                scope="Pairs share nuisance, inertia, onset and noise within pair. Units are eight test pairs. "
                "Truth hidden from readers. No quiet or other fault families. Report all failures. "
                "Exhaustively audit omitted weights on test; global all-onset singles/pairs bound separate.")


def verify():
    doc = base.read(FREEZE)
    if hashes() != doc["sources"] or any(doc["versions"][k] != version(k) for k in ("numpy", "scipy")):
        raise ValueError("frozen sources or versions changed")
    return doc


def generate_one(args):
    row, folder = args
    from cli import forensic_stress as plant
    from cli.forensic_topology import simulator
    try:
        raw, audit = plant.generate_native(row["parent"], row["inertia"])
        stochastic = base.read(simulator.runtime / "data/andes_reference/stochastic_model.json")
        centers = np.array(stochastic["families"]["current_magnitude"]["normalization_center"])
        report, rms = plant.add_error(raw, row["rho"], row["parent"]["added_noise_seed"], centers)
        report[:plant.START] = 0
        path = folder / (row["id"] + ".npy")
        np.save(path, report, allow_pickle=False)
        return dict(id=row["id"], sha=base.digest(path), rms=rms, audit=audit)
    except Exception as error:
        return dict(id=row["id"], failure=repr(error))


def generate(doc, stage, workers):
    from cli import forensic_stress as plant
    if json.loads(json.dumps(protocol())) != doc:
        raise ValueError("plant configuration differs from freeze")
    folder = RUN / stage
    folder.mkdir(parents=True, exist_ok=False)
    rows = [r for r in doc["records"] if (r["split"] == "test") == (stage == "test")]
    with ProcessPoolExecutor(workers, initializer=plant.init_worker, initargs=(base.RUNTIME,)) as pool:
        ledger = list(pool.map(generate_one, [(r, folder) for r in rows]))
    base.write(folder / "manifest.json", dict(freeze=base.digest(FREEZE),
               calibration=base.digest(LOCK) if stage == "test" else None, records=ledger))
    archive(DEST / (stage + "_pmu.zip"), folder, folder.iterdir())


def init_reader():
    global model
    from cli.iekf_read import NoPlant
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulation module in blind reader")
    sys.meta_path.insert(0, NoPlant())
    from models.forensic_sweep import FullRecord
    from models.iekf_grid import Grid
    model = FullRecord(Grid(GRID))


def read_one(args):
    path, sha, role, lock = args
    if base.digest(path) != sha:
        raise ValueError("record integrity mismatch")
    try:
        report = np.load(path, allow_pickle=False)
        onset = cert.locate_drop(report)
        features = cert.phase_features(report, onset)
        if role == "reference":
            return dict(onset=onset, features=[x.tolist() for x in features])
        result = cert.physical_scores(model, report, audit=role == "test")
        if lock is not None:
            result["set"] = cert.site_set(result, lock["cutoff"])
            predictions = []
            for i, x in enumerate(features):
                distances = {b: np.linalg.norm(x - np.array(lock["centroids"][str(b)][i]))
                             for b in cert.PAIR}
                predictions.append(min(distances, key=distances.get))
            result["witness"] = predictions
        return result
    except Exception as exc:
        return dict(failure=repr(exc))


def read_split(doc, stage, workers):
    folder = RUN / stage
    manifest = base.read(folder / "manifest.json")
    lock = base.read(LOCK) if stage == "test" else None
    if manifest["freeze"] != base.digest(FREEZE) or (lock and manifest["calibration"] != base.digest(LOCK)):
        raise ValueError("input generation does not match frozen model")
    roles = {row["id"]: row["split"] for row in doc["records"] if (row["split"] == "test") == bool(lock)}
    records = {r["id"]: r for r in manifest["records"]}
    if set(records) != set(roles) or len(records) != len(manifest["records"]):
        raise ValueError("incomplete input ledger")
    ids = sorted(i for i in roles if "failure" not in records[i])
    args = [(folder / (i+".npy"), records[i]["sha"], roles[i], lock) for i in ids]
    with ProcessPoolExecutor(workers, initializer=init_reader) as pool:
        scores = dict(zip(ids, pool.map(read_one, args), strict=True))
    scores.update({i: r for i, r in records.items() if "failure" in r})
    base.write(DEST / (stage+"_scores.json"), scores)
    return base.read(DEST / (stage+"_scores.json"))


def seal_calibration(doc, scores):
    rows = [r for r in doc["records"] if r["split"] != "test"]
    if any("failure" in scores[r["id"]] for r in rows):
        raise RuntimeError("incomplete calibration; inspect sealed ledger")
    refs = {b: [scores[r["id"]]["features"] for r in rows if r["bus"] == b and r["split"] == "reference"]
            for b in cert.PAIR}
    centroids = {b: [np.mean([x[i] for x in features], axis=0).tolist() for i in range(2)]
                 for b, features in refs.items()}
    cutoff = cert.calibrate([(r["bus"], scores[r["id"]]) for r in rows if r["split"] == "calibration"])
    base.write(LOCK, dict(freeze=base.digest(FREEZE), data=base.digest(DEST/"development_pmu.zip"),
               predictions=base.digest(DEST/"development_scores.json"), cutoff=cutoff, centroids=centroids))


def grade(doc, scores):
    rows = []
    for r in doc["records"]:
        if r["split"] != "test":
            continue
        b, s = r["bus"], scores[r["id"]]
        meta = {k: r[k] for k in ("id", "bus", "pair", "inertia", "rho")}
        if "failure" in s:
            rows.append(dict(meta, failure=s["failure"]))
            continue
        sign = 1 if b == 35 else -1
        a, f = sign*s["pair_active"], sign*s["pair_full"]
        rows.append(dict(meta, onset_error=s["onset"]-r["time"], active=a, after=f-a, full=f,
                         witness_active=s["witness"][0] == b, witness_after=s["witness"][1] == b,
                         credible=s["credible"], site_set=s["set"], covered=b in s["set"],
                         pruned=len(s["stopped"]), bound=s["upper_mass"], actual=s["actual_omitted"],
                         global_bound=s["global_bank"]["upper_mass"]))
    base.write(DEST/"test_results.json", dict(freeze=base.digest(FREEZE),
               calibration=base.digest(LOCK), predictions=base.digest(DEST/"test_scores.json"),
               observations=base.digest(DEST/"test_pmu.zip"), rows=rows))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "generate-development", "calibrate", "generate-test", "score"])
    p.add_argument("--workers", type=int, default=5)
    args = p.parse_args()
    if args.stage == "freeze":
        DEST.mkdir(parents=True, exist_ok=True)
        base.write(FREEZE, protocol())
        return
    doc = verify()
    if args.stage.startswith("generate"):
        stage = args.stage.split("-")[1]
        if stage == "test":
            lock = base.read(LOCK)
            if lock["freeze"] != base.digest(FREEZE) or lock["predictions"] != base.digest(DEST/"development_scores.json"):
                raise ValueError("calibration lock does not match")
        generate(doc, stage, args.workers)
    elif args.stage == "calibrate":
        seal_calibration(doc, read_split(doc, "development", args.workers))
    else:
        grade(doc, read_split(doc, "test", args.workers))


if __name__ == "__main__":
    main()
