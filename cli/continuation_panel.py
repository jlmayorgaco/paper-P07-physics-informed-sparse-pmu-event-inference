"""Prospective LINE26-29 transfer, paired generator sources and three PMU29 views."""
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import relative_line_trial as previous
import numpy as np

plant = previous.plant
DEST = ROOT / "reproducibility/torque_continuation_holdout_20261211"
WORK = ROOT / "output/torque_continuation_holdout_20261211"
PLAN = DEST / "design.json"
METHOD = DEST / "method.json"
CAL = DEST / "calibration.json"
TARGET = "LINE26-29"
SOURCE_LINES = (*plant.TRAIN_LINES, "LINE6-7")
SIZES = {"cal":39, "test":48}
VIEWS = ("full","absent","gap")


def design():
    from cli import forensic_stress as native
    sim = native.base.Plant(plant.RUNTIME)
    rng = np.random.default_rng(809134507)
    rows = []
    for split,n in SIZES.items():
        for block in range(n):
            line = TARGET if split=="test" else SOURCE_LINES[block%len(SOURCE_LINES)]
            onset = int(rng.integers(326,385))
            opening = onset-int(rng.integers(145,186))
            duration = int(rng.choice(previous.base.method.DURATIONS))
            gap = onset+int(rng.integers(-5,6))
            width = int(rng.integers(24,43))
            dose = float(rng.uniform(.075,.125))
            inertia = float(rng.uniform(.95,1.22))
            noise = float(rng.uniform(.0005,.0015))
            prior = rng.uniform(-.006,.006,2).tolist()
            seed = int(rng.integers(1,2**29))
            for bus in (0,35,36):
                rid,masked,absent = (rng.bytes(12).hex() for _ in VIEWS)
                events = [(opening,2,line,1.)]
                if bus:
                    events.append((onset,3,f"BUS{bus}",dose))
                parent = native.nominal_parent(sim,(rid,prior,events,[]),seed)
                for ledger in (parent["physical"],parent["truth"]):
                    for event in ledger:
                        if event["code"]==3:
                            event.update(end=onset+duration,duration=duration)
                rows.append(dict(id=rid,masked=masked,absent=absent,split=split,block=block,
                    context=line,bus=bus,onset=onset,opening=opening,duration=duration,gap=gap,
                    width=width,dose=dose,inertia=inertia,noise_rms=noise,parent=parent))
    seeds = {r["parent"]["native_seed"] for r in rows}
    for source in (plant.PLAN,previous.LOCK):
        assert not seeds.intersection(r["parent"]["native_seed"] for r in plant.read(source)["rows"])
    assert len(seeds)==sum(SIZES.values())
    assert len({r[k] for r in rows for k in ("id","masked","absent")})==3*len(rows)
    DEST.mkdir(exist_ok=True)
    plant.write(PLAN,dict(seed=809134507,rows=rows,runtime=sim.runtime_hashes,case=sim.case_hash,
        versions={k:plant.version(k) for k in ("andes","numpy","scipy")},
        generator=plant.old.code_hash(["cli/continuation_panel.py","cli/heldout_line_plant.py",*plant.old.generator.SOURCES]),
        design="No LINE26-29 ANDES observations in training, model selection or calibration. "
               "48 test blocks, two torque sources and a no-torque control on the same disturbance, "
               "state, noise and duration. Main: full vs permanently absent PMU29, equally weighted. "
               "Temporary PMU29 gap is an additional paired view. Errors and failed scheduled cases "
               "remain in denominators. Independent 39-block source-line calibration."))


def metadata(split):
    rows = [r for r in plant.read(PLAN)["rows"] if r["split"]==split]
    return {r[key]:dict(r,view=view) for r in rows
            for key,view in (("id","full"),("absent","absent"),("masked","gap"))}


def remove_pmu29(report):
    masked=report.copy()
    masked[:,previous.base.method.PMUS.index(29),:]=0.
    return masked


def generate(split,workers):
    from cli import forensic_stress as native
    doc=plant.read(PLAN)
    sim=native.base.Plant(plant.RUNTIME)
    if (doc["generator"]!=plant.old.code_hash(doc["generator"]) or doc["case"]!=sim.case_hash
            or doc["runtime"]!=sim.runtime_hashes or doc["versions"]!={k:plant.version(k) for k in doc["versions"]}):
        raise ValueError("ANDES configuration or generator changed")
    freeze=plant.digest(METHOD if split=="cal" else CAL)
    rows=[r for r in doc["rows"] if r["split"]==split]
    folder=WORK/split
    folder.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(plant.RUNTIME,)) as pool:
        groups=list(pool.map(plant.worker,((folder,r) for r in rows)))
    receipts=[]
    archive=DEST/(split+".zip")
    with zipfile.ZipFile(archive,"x") as z:
        for r,group in zip(rows,groups,strict=True):
            for rec in group:
                receipts.append(rec)
                if "failure" in rec:
                    continue
                data=(folder/(rec["id"]+".npy")).read_bytes()
                assert hashlib.sha256(data).hexdigest()==rec["sha256"]
                plant.old.add_entry(z,rec["id"]+".npy",data)
            if "failure" in group[0]:
                receipts.append(dict(id=r["absent"],failure=group[0]["failure"]))
            else:
                arr=remove_pmu29(np.load(folder/(r["id"]+".npy"),allow_pickle=False))
                buf=io.BytesIO()
                np.save(buf,arr,allow_pickle=False)
                data=buf.getvalue()
                plant.old.add_entry(z,r["absent"]+".npy",data)
                receipts.append(dict(id=r["absent"],sha256=hashlib.sha256(data).hexdigest()))
    plant.write(DEST/(split+"_generation.json"),dict(freeze=freeze,plan=plant.digest(PLAN),
        archive=plant.digest(archive),rows=sorted(receipts,key=lambda r:r["id"])))


def reports(split):
    index=plant.read(DEST/(split+"_generation.json"))
    archive=DEST/(split+".zip")
    if (index["plan"]!=plant.digest(PLAN) or index["archive"]!=plant.digest(archive)
            or index["freeze"]!=plant.digest(METHOD if split=="cal" else CAL)):
        raise ValueError("observation seal mismatch")
    with zipfile.ZipFile(archive) as z:
        for r in index["rows"]:
            if "failure" in r:
                yield r["id"],None
            else:
                data=z.read(r["id"]+".npy")
                assert hashlib.sha256(data).hexdigest()==r["sha256"]
                yield r["id"],np.load(io.BytesIO(data),allow_pickle=False)
