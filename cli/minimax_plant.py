"""Preregister independent calibration and blind ANDES records for the minimax site study."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
from importlib.metadata import version
from itertools import combinations
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import fault_site_trial as previous
from cli import iekf_trial as base
import numpy as np

DEST = ROOT/"reproducibility/minimax_sites"
RUN = ROOT/"output/minimax_sites"
DESIGN = DEST/"design.json"
LOCK = DEST/"estimator.json"
BUSES = (11, 12, 13, 20, 33, 34)
CONTEXTS = ("isolated", "bus8")


def sources(names):
    return {n:hashlib.sha256((ROOT/n).read_bytes().replace(b"\r\n",b"\n")).hexdigest() for n in names}


def plan():
    from cli import forensic_stress as plant
    p = plant.base.Plant(base.RUNTIME)
    rng = np.random.default_rng(327124105)
    rows = []
    for split, count in (("noise",12), ("calibration",19), ("test",8)):
        for parent in range(count):
            time = int(rng.integers(320,425))
            nuisance = rng.uniform(-.006,.006,2).tolist()
            inertia = float(rng.choice([1.,1.2]))
            dose = float(rng.uniform(.08,.12))
            rho = float(rng.choice([0.,.001]))
            # Distinct noise seeds by physical block; identical across locations and contexts of that block.
            seed = int(rng.integers(210000000,700000000))
            for context in (("quiet",) if split=="noise" else CONTEXTS):
                for bus in ((0,) if split=="noise" else BUSES):
                    events = []
                    if context=="bus8":
                        events.append((time-150,4,"BUS8",dose))
                    if bus:
                        events.append((time,1,f"BUS{bus}",1.))
                    name = rng.bytes(8).hex()
                    scenario = plant.nominal_parent(p,(name,nuisance,events,()),seed)
                    rows.append(dict(id=name,split=split,block=parent,bus=bus,time=time,context=context,
                                     inertia=inertia,rho=rho,parent=scenario))
    return dict(rows=rows,buses=BUSES,pairs=list(combinations(BUSES,2)),contexts=CONTEXTS,
                case=p.case_hash,native=p.runtime_hashes,versions={k:version(k) for k in ("andes","numpy","scipy","cvxpy","clarabel")},
                sources=sources(list(dict.fromkeys(previous.SOURCES+["cli/minimax_plant.py"]))),
                design="Six sites fixed before scoring. All 15 unordered pairs, both histories; pair identity used only after per-site calibration. "
                "Conditional on a single shunt, named rivals and known prehistory (BUS8 load starts 150 reports earlier). "
                "Eight matched held-out blocks with six truths and two contexts, hence 96 records and 480 binary readings. "
                "Retain failures, coverage, single accuracy, ambiguous fraction, forced decisions and both baselines.",
                estimator="AC and swing midpoint Jacobians, physical arrival, clearance, inertia, load dose and shunt sensitivities. "
                "Three 32-channel mean differences against 12 prefault samples: active 15, first 15 recovered, next 30. "
                "Common physical feature projection: four dominant active and four recovery left singular vectors across six sites and two contexts. "
                "Whiten using independent quiet noise features. Use the maximum of 19 clean ANDES ellipsoid scores per site/context "
                "for a 95% marginal order-statistic radius under exchangeability. No learned shift of nominal centers. "
                "Predict separability before opening test data at 2*Phi^-1(.95). For separated pairs classify by supporting hyperplane, otherwise return both. "
                "Compare physical nearest center and nearest calibration centroid. Verify clean test membership only after sealing noisy predictions.")


def generate_record(args):
    row, folder = args
    from cli import forensic_stress as plant
    from cli.forensic_topology import simulator
    import andes_paired_torque_dec01 as reporter
    original = reporter.clean_measurements
    clean_views = []
    def capture(*args, **kw):
        value = original(*args, **kw)
        clean_views.append(value.copy())
        return value
    try:
        with patch.object(reporter,"clean_measurements",capture):
            raw,audit = plant.generate_native(row["parent"],row["inertia"])
        if len(clean_views)!=1:
            raise RuntimeError("ANDES must provide exactly one clean native trajectory")
        clean = clean_views[0].astype(np.float32)
        clean[...,2] = np.maximum(clean[...,2],0.)
        clean[...,3] = (clean[...,3]+180)%360-180
        spec = base.read(simulator.runtime/"data/andes_reference/stochastic_model.json")
        centers = np.array(spec["families"]["current_magnitude"]["normalization_center"])
        noisy, rms = plant.add_error(raw,row["rho"],row["parent"]["added_noise_seed"],centers)
        hashes = {}
        for name,array in (("pmu",noisy),("clean",clean)):
            array[:plant.START] = 0.
            path = folder/name/(row["id"]+".npy")
            np.save(path,array,allow_pickle=False)
            hashes[name] = base.digest(path)
        return dict(id=row["id"],hashes=hashes,audit=audit,added_rms=rms)
    except Exception as exc:
        return dict(id=row["id"],failure=repr(exc))


def verify_lock():
    lock = base.read(LOCK)
    if lock["design"] != base.digest(DESIGN) or sources(lock["sources"])!=lock["sources"]:
        raise ValueError("estimator source or study design changed")
    for name,sha in lock["files"].items():
        if base.digest(DEST/name)!=sha:
            raise ValueError("estimator coefficients or calibration inputs changed: "+name)
    return lock


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=["design","development","test"])
    p.add_argument("--workers",type=int,default=6)
    args = p.parse_args()
    doc = plan()
    if args.stage=="design":
        DEST.mkdir(parents=True,exist_ok=True)
        base.write(DESIGN,doc)
        return
    if base.read(DESIGN)!=json.loads(json.dumps(doc)):
        raise ValueError("plant differs from preregistration")
    if args.stage=="test":
        verify_lock()
    folder = RUN/args.stage
    for name in ("pmu","clean"):
        (folder/name).mkdir(parents=True,exist_ok=False)
    rows = [r for r in doc["rows"] if (r["split"]=="test")== (args.stage=="test")]
    from cli import forensic_stress as plant
    with ProcessPoolExecutor(args.workers,initializer=plant.init_worker,initargs=(base.RUNTIME,)) as pool:
        records = list(pool.map(generate_record,[(r,folder) for r in rows]))
    base.write(folder/"manifest.json",dict(design=base.digest(DESIGN),records=records,
               lock=base.digest(LOCK) if args.stage=="test" else None))
    for name in ("pmu","clean"):
        previous.archive(DEST/(args.stage+"_"+name+".zip"),folder,[folder/"manifest.json",*(folder/name).glob("*.npy")])


if __name__=="__main__":
    main()
