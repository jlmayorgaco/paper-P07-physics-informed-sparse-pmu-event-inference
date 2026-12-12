"""Paired ANDES records for line transfer, with synchronized PMU29 availability views."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import paired_torque_plant as old
from cli.iekf_trial import RUNTIME, digest, read, write
from cli.spectral_torque_trial import version
import numpy as np

DEST = ROOT/"reproducibility/torque_line_holdout_20261211"
WORK = ROOT/"output/torque_line_holdout_20261211"
PLAN = DEST/"design.json"
TRAIN_LINES = ("LINE16-17", "LINE21-22", "LINE28-29")
TARGET = "LINE6-7"
SIZES = dict(train=18, cal=19, test=24)


def design():
    from cli import forensic_stress as native
    plant = native.base.Plant(RUNTIME)
    seed = 917630821
    rng = np.random.default_rng(seed)
    rows = []
    for split, count in SIZES.items():
        for block in range(count):
            onset = int(rng.integers(326,385))
            opening = onset-int(rng.integers(145,186))
            duration = (24,30,36)[block%3] if split=="train" else int(rng.choice([24,30,36]))
            line = TARGET if split=="test" else TRAIN_LINES[(block+block//3)%3]
            mass = float(rng.uniform(.95,1.22))
            noise = float(rng.uniform(.0005,.0015))
            dose = float(rng.uniform(.075,.125))
            nuisance = rng.uniform(-.006,.006,2).tolist()
            sim_seed = int(rng.integers(1,2**29))
            gap = onset+int(rng.integers(-5,6))
            width = int(rng.integers(24,43))
            for context in ("quiet",line):
                for bus in (0,35,36):
                    rid, masked = (rng.bytes(12).hex() for _ in range(2))
                    events = [] if context=="quiet" else [(opening,2,context,1.)]
                    if bus:
                        events.append((onset,3,f"BUS{bus}",dose))
                    parent = native.nominal_parent(plant,(rid,nuisance,events,[]),sim_seed)
                    for ledger in (parent["physical"],parent["truth"]):
                        for e in ledger:
                            if e["code"]==3:
                                e.update(duration=duration,end=onset+duration)
                    rows.append(dict(id=rid, masked=masked, split=split, block=block, context=context,
                                     bus=bus, onset=onset, opening=opening, duration=duration, dose=dose,
                                     gap=gap, width=width, inertia=mass, noise_rms=noise, parent=parent))
    seeds = {r["parent"]["native_seed"] for r in rows}
    old_files = ("torque_pairs_20261211/design.json","torque_forecast_blend_20261211/freeze.json",
                 "seven_reclosure_20261211/protocol.json","torque_separation_20261211/design.json",
                 "torque_reliability_20261211/freeze.json","torque_spectrum_20261211/protocol.json")
    for name in old_files:
        d=read(ROOT/"reproducibility"/name)
        if seeds & {r["parent"]["native_seed"] for r in d.get("rows",d.get("records",[]))}:
            raise ValueError("seed reused")
    assert len(seeds)==sum(SIZES.values()) and len({r[k] for r in rows for k in ("id","masked")})==2*len(rows)
    DEST.mkdir(exist_ok=True)
    write(PLAN,dict(seed=seed,rows=rows,source=old.code_hash(["cli/heldout_line_plant.py",*old.generator.SOURCES]),
        case=plant.case_hash,runtime=plant.runtime_hashes,versions={k:version(k) for k in ("andes","numpy","scipy")},
        design="Training/calibration on isolated events and three other lines only. Matched BUS35, BUS36 "
               "and no-torque controls for each background. Same noise and gap clock in a block. Full and "
               "native-overlay PMU29 views are paired measurements of one simulation, not independent draws. "
               "Test has four strata (isolated/LINE6-7 times full/gap), 24 independent seed blocks. No "
               "test-line labeled records or historical cases can be used for fitting or calibration."))


def worker(item):
    from cli.forensic_stress import overlay
    folder, row = item
    old.generator.RUN = folder
    receipt = old.generator.generate_one(row)
    if "failure" in receipt:
        return [receipt,dict(id=row["masked"],failure=receipt["failure"])]
    raw = np.load(folder/(row["id"]+".npy"),allow_pickle=False)
    masked = overlay(raw,[(row["gap"],5,29,row["width"],1.)])
    target = folder/(row["masked"]+".npy")
    np.save(target,masked,allow_pickle=False)
    return [receipt,dict(id=row["masked"],sha256=digest(target))]


def generate(split,workers):
    from cli import forensic_stress as native
    doc = read(PLAN)
    plant = native.base.Plant(RUNTIME)
    if (doc["source"]!=old.code_hash(doc["source"]) or doc["case"]!=plant.case_hash
            or doc["runtime"]!=plant.runtime_hashes or doc["versions"]!={k:version(k) for k in doc["versions"]}):
        raise ValueError("generation settings differ from design")
    lock = {"train":PLAN,"cal":DEST/"method.json","test":DEST/"calibration.json"}[split]
    seal = digest(lock)
    folder=WORK/split
    folder.mkdir(parents=True,exist_ok=True)
    selected=[r for r in doc["rows"] if r["split"]==split]
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(RUNTIME,)) as pool:
        groups=list(pool.map(worker,((folder,r) for r in selected)))
    rows=sorted((r for group in groups for r in group),key=lambda r:r["id"])
    archive=DEST/(split+".zip")
    with zipfile.ZipFile(archive,"x") as z:
        for r in rows:
            if "failure" not in r:
                data=(folder/(r["id"]+".npy")).read_bytes()
                if hashlib.sha256(data).hexdigest()!=r["sha256"]:
                    raise ValueError("PMU receipt mismatch")
                old.add_entry(z,r["id"]+".npy",data)
    write(DEST/(split+"_generation.json"),dict(design=digest(PLAN),seal=seal,archive=digest(archive),rows=rows))


def reports(split):
    doc=read(DEST/(split+"_generation.json"))
    archive=DEST/(split+".zip")
    lock={"train":PLAN,"cal":DEST/"method.json","test":DEST/"calibration.json"}[split]
    if doc["archive"]!=digest(archive) or doc["design"]!=digest(PLAN) or doc["seal"]!=digest(lock):
        raise ValueError("invalid archive seal")
    with zipfile.ZipFile(archive) as z:
        for r in doc["rows"]:
            if "failure" in r:
                yield r["id"],None
            else:
                data=z.read(r["id"]+".npy")
                if hashlib.sha256(data).hexdigest()!=r["sha256"]:
                    raise ValueError("invalid observation")
                yield r["id"],np.load(io.BytesIO(data),allow_pickle=False)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("design",*SIZES))
    p.add_argument("--workers",type=int,default=8)
    args=p.parse_args()
    if args.action=="design":
        design()
    else:
        generate(args.action,args.workers)
