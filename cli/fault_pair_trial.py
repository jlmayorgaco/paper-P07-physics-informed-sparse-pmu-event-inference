"""Fresh held-out confirmation of the phase agreement rule after the BUS8 control."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import fault_site_trial as trial
from cli import iekf_trial as base
from cli.fault_pair_read import pair_read
from models.fault_site_certificate import PAIR
import numpy as np

DEST = trial.DEST
FREEZE = DEST/"pair_freeze.json"
FOLDER = trial.RUN/"pair"


def sources():
    return {name:base.digest(ROOT/name) for name in (
        "cli/fault_pair_read.py","cli/fault_pair_trial.py","tests/test_fault_pair_rule.py")}


def plan():
    from cli import forensic_stress as plant
    trial.verify()
    p = plant.base.Plant(base.RUNTIME)
    rng = np.random.default_rng(978429711)
    rows = []
    for pair in range(8):
        clock = int(rng.integers(326,435))
        load_clock = int(rng.integers(151,205))
        nuisance = rng.uniform(-.006,.006,2).tolist()
        seed = int(rng.integers(91000000,190000000))
        inertia = (1.,1.2)[pair%2]
        rho = (0.,.001)[(pair//2)%2]
        for context in (False, True):
            for bus in PAIR:
                record = rng.bytes(8).hex()
                load = ((load_clock,4,"BUS8",.10),) if context else ()
                events = load + ((clock,1,f"BUS{bus}",1.),)
                parent = plant.nominal_parent(p,(record,nuisance,events,()),seed)
                rows.append(dict(id=record,bus=bus,pair=pair,context=context,time=clock,
                                 prior_start=load_clock+1 if context else None,
                                 parent=parent,inertia=inertia,rho=rho))
    return dict(sources=sources(), base=base.digest(trial.FREEZE), lock=base.digest(trial.LOCK),
                development=base.digest(DEST/"context_results.json"), native=p.runtime_hashes,
                case=p.case_hash, records=rows,
                scope="Known pair and shunt class. Two exact equal-prior IEKF histories. Common earlier BUS8 "
                "load and first affected report provided when present. New fault clock estimated from PMUs.",
                decision="Return one bus iff its active and full posterior both >=0.9 and independent "
                "reference-centroid calls in both phases name it; else both buses. Zero omitted mass within pair.",
                primary="Zero erroneous singletons, truth coverage and counts of singleton/doubleton out of 8 per "
                "source and context; report solve/reader failures. No guarantee of field coverage.")


def blind(args):
    path, sha, prior_start, centers = args
    if base.digest(path)!=sha:
        raise ValueError("input changed")
    try:
        return pair_read(trial.model,np.load(path,allow_pickle=False),centers,prior_start)
    except Exception as exc:
        return dict(failure=repr(exc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=["freeze","generate","score"])
    parser.add_argument("--workers",type=int,default=6)
    args = parser.parse_args()
    if args.stage=="freeze":
        base.write(FREEZE,plan())
        return
    doc = base.read(FREEZE)
    trial.verify()
    if doc["sources"]!=sources() or doc["base"]!=base.digest(trial.FREEZE) or doc["lock"]!=base.digest(trial.LOCK):
        raise ValueError("pair method differs from freeze")
    if args.stage=="generate":
        from cli import forensic_stress as plant
        if doc!=json.loads(json.dumps(plan())):
            raise ValueError("pair plant differs from freeze")
        FOLDER.mkdir(parents=True,exist_ok=False)
        with ProcessPoolExecutor(args.workers,initializer=plant.init_worker,initargs=(base.RUNTIME,)) as pool:
            rows = list(pool.map(trial.generate_one,[(r,FOLDER) for r in doc["records"]]))
        base.write(FOLDER/"manifest.json",dict(freeze=base.digest(FREEZE),records=rows))
        trial.archive(DEST/"pair_pmu.zip",FOLDER,FOLDER.iterdir())
        return
    m = base.read(FOLDER/"manifest.json")
    planned = {r["id"]:r for r in doc["records"]}
    files = {r["id"]:r for r in m["records"]}
    if m["freeze"]!=base.digest(FREEZE) or set(files)!=set(planned) or len(files)!=len(m["records"]):
        raise ValueError("unbound or incomplete inputs")
    ids = sorted(i for i in planned if "failure" not in files[i])
    centers = base.read(trial.LOCK)["centroids"]
    tasks = [(FOLDER/(i+".npy"),files[i]["sha"],planned[i]["prior_start"],centers) for i in ids]
    with ProcessPoolExecutor(args.workers,initializer=trial.init_reader) as pool:
        scores = dict(zip(ids,pool.map(blind,tasks),strict=True))
    scores.update({i:r for i,r in files.items() if "failure" in r})
    base.write(DEST/"pair_scores.json",scores)
    rows = []
    for i,r in planned.items():
        s = scores[i]
        meta = {k:r[k] for k in ("id","pair","bus","context","inertia","rho")}
        if "failure" in s:
            rows.append(dict(meta,failure=s["failure"]))
        else:
            rows.append(dict(meta,sites=s["sites"],covered=r["bus"] in s["sites"],
                             onset_error=None if s["onset"] is None else s["onset"]-r["time"]))
    base.write(DEST/"pair_results.json",dict(freeze=base.digest(FREEZE),rows=rows,
               predictions=base.digest(DEST/"pair_scores.json"),observations=base.digest(DEST/"pair_pmu.zip")))


if __name__=="__main__":
    main()
