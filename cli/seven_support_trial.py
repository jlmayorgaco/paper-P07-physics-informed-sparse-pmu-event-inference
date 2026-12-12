"""Independent LINE21-22 replication of the amplitude-support diagnostic."""
from concurrent.futures import ProcessPoolExecutor
import io
import sys
import zipfile

import numpy as np
from threadpoolctl import threadpool_limits

from cli.seven_compare import DEST, LOCK, PLAN, base, check, code_hash, reports, sw, NoPlant
from cli.seven_compare_data import seven, TEMP, generate_one, config
from cli.seven_locate import load_bank, locate
from cli.seven_score import metrics
from models.seven_support import locate_supported

SPEC = DEST/"support_plan.json"
ZIP = DEST/"support_test.zip"
GEN = DEST/"support_manifest.json"
PRED = DEST/"support_predictions.json"
RESULT = DEST/"support_results.json"


def seal():
    check()
    return dict(parent=base.digest(LOCK),bank=base.digest(DEST/"contrast.npz"),
                code=code_hash(["models/seven_support.py","cli/seven_support_trial.py","cli/seven_locate.py"]))


def freeze():
    from cli import forensic_stress as native
    sim = native.base.Plant(base.RUNTIME)
    seed = 428131605
    rng = np.random.default_rng(seed)
    rows = []
    used = {r["parent"]["native_seed"] for r in base.read(PLAN)["rows"]}
    for b in range(12):
        start = int(rng.integers(138,255))
        t = start+int(rng.integers(106,222))
        prior = rng.uniform(-.006,.006,2).tolist()
        s = int(rng.integers(1,2**30))
        if s in used:
            raise ValueError("seed overlap")
        used.add(s)
        dose = float(rng.uniform(.075,.125))
        duration = int(rng.choice([24,30,36]))
        inertia = float(rng.uniform(.95,1.22))
        noise = float(rng.uniform(.0005,.0015))
        for bus in (0,35,36):
            rid = rng.bytes(12).hex()
            events = [(start,2,"LINE21-22",1.)]
            if bus:
                events.append((t,3,f"BUS{bus}",dose))
            parent = native.nominal_parent(sim,(rid,prior,events,[]),s)
            if bus:
                for items in (parent["truth"],parent["physical"]):
                    items[-1].update(end=t+duration,duration=duration)
            rows.append(dict(id=rid,block=b,family=f"line{bus}" if bus else "line_only",
                             parent=parent,inertia=inertia,noise_rms=noise))
    base.write(SPEC,dict(**seal(),plant=config(sim),rows=rows,seed=seed,
        scope="Independent mechanism replication, distinct from the primary seven-class trial. "
        "12 triplets of LINE21-22 and either no torque or torque on 35 or 36, with 8 sensors and without 39.",
        rule="Frozen P07 versus P07 with posterior mass on the existing [.45,1.65] interval above .5 "
        "and restricted source evidence. Unchanged coarse threshold. Measure extras and full hits on all "
        "60 events per view, retain failures. Only claim fewer extras if strictly fewer without losing hits. "
        "Earlier 108 records and all one-sensor deletions are exploratory replays only."))


def verify():
    doc = base.read(SPEC)
    if any(doc[k]!=v for k,v in seal().items()):
        raise ValueError("support protocol changed")
    return doc


def generate():
    from cli import forensic_stress as native
    doc = verify()
    if doc["plant"]!=config(native.base.Plant(base.RUNTIME)):
        raise ValueError("generator changed")
    TEMP.mkdir(exist_ok=True,parents=True)
    with ProcessPoolExecutor(8,initializer=native.init_worker,initargs=(base.RUNTIME,)) as pool:
        rows = list(pool.map(generate_one,sorted(doc["rows"],key=lambda r:r["id"])))
    with zipfile.ZipFile(ZIP,"x") as archive:
        for row in rows:
            if "failure" not in row:
                p = TEMP/(row["id"]+".npy")
                if base.digest(p)!=row["sha256"]:
                    raise ValueError("changed trajectory")
                seven.add_entry(archive,p.name,p.read_bytes())
    base.write(GEN,dict(spec=base.digest(SPEC),archive=base.digest(ZIP),records=rows))


def predict():
    verify()
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant imported")
    sys.meta_path.insert(0,NoPlant())
    bank,t = load_bank(DEST)
    manifest = base.read(GEN)
    if manifest["spec"]!=base.digest(SPEC) or manifest["archive"]!=base.digest(ZIP):
        raise ValueError("changed manifest")
    out = {}
    with zipfile.ZipFile(ZIP) as z:
        for row in manifest["records"]:
            rid = row["id"]
            out[rid] = {}
            if "failure" not in row:
                a = np.load(io.BytesIO(z.read(rid+".npy")),allow_pickle=False)
                for view in ("full","without39"):
                    if view=="without39":
                        a[:,sw.PMUS.index(39),:] = 0.
                    out[rid][view] = dict(original=locate(a,bank,t),support=locate_supported(a,bank,t))
    base.write(PRED,dict(manifest=base.digest(GEN),rows=out))


def scored(r,calls,failed):
    events,extras = base.score(r["parent"]["truth"],calls)
    return dict(events=events,extras=extras,failed=failed,family=r["family"],id=r["id"])


def grade():
    doc = verify()
    pred = base.read(PRED)
    if pred["manifest"]!=base.digest(GEN) or sorted(pred["rows"])!=sorted(r["id"] for r in doc["rows"]):
        raise ValueError("seal mismatch")
    result = dict(predictions=base.digest(PRED),replication={},exploratory={},errors=[])
    for view in ("full","without39"):
        for arm in ("original","support"):
            key = view+"_"+arm
            rows = []
            for r in doc["rows"]:
                got = pred["rows"][r["id"]]
                row = scored(r,got[view][arm] if got else [],not got)
                rows.append(row)
                if row["extras"] or not all(e["exact"] for e in row["events"]):
                    result["errors"].append(dict(row,key=key))
            result["replication"][key] = metrics(rows)
    bank,t = load_bank(DEST)
    meta = {r["id"]:r for r in base.read(PLAN)["rows"] if r["split"]=="test"}
    data = dict(reports("test"))
    for bus in (0,*sw.PMUS):
        rows = []
        for rid,a in data.items():
            r = meta[rid]
            if bus and r["family"] in ("mixed","gap_bias"):
                continue
            copy = a.copy()
            if bus:
                copy[:,sw.PMUS.index(bus),:] = 0.
            rows.append(scored(r,locate_supported(copy,bank,t),False))
        result["exploratory"][str(bus)] = metrics(rows)
    if RESULT.exists():
        if base.read(RESULT)!=result:
            raise ValueError("regrade mismatch")
    else:
        base.write(RESULT,result)
    for section in ("replication","exploratory"):
        for name,row in result[section].items():
            print(section,name,row["exact"],row["scheduled"],row["extras"],row["failed"])


if __name__=="__main__":
    with threadpool_limits(limits=1):
        {"freeze":freeze,"generate":generate,"predict":predict,"grade":grade}[sys.argv[1]]()
