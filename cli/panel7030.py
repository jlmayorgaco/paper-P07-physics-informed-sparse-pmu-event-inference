"""Build the enlarged block-level 70/30 panel without reusing a test trajectory."""
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
import sys
import zipfile

import numpy as np

from cli import seven_compare_data as old
from cli.seven_compare_data import base, ROOT, PMUS, code_hash

DEST = ROOT/"reproducibility/seven_7030"
PLAN = DEST/"design.json"
WORK = ROOT/"output/seven_7030"


def plant_seal(plant):
    return dict(**old.config(plant),panel=code_hash(["cli/panel7030.py"]))


def design():
    from cli import forensic_stress as native
    sim = native.base.Plant(base.RUNTIME)
    seed = 1258715904
    rng = np.random.default_rng(seed)
    rows = []
    blocks = {}
    for r in base.read(old.PLAN)["rows"]:
        b = blocks.setdefault((r["split"],r["block"]),len(blocks))
        rows.append(dict(r,block=b,origin=r["split"],split="train"))
    if len(blocks)!=38:
        raise ValueError("unexpected development bank")
    for b in range(38,80):
        split = "train" if b<46 else "cal" if b<56 else "test"
        seed_i = int(rng.integers(1,2**30))
        prior = rng.uniform(-.006,.006,2).tolist()
        inertia = float(rng.uniform(.95,1.22))
        noise = float(rng.uniform(.0005,.0015))
        t = int(rng.integers(125,263))
        u = t+int(rng.integers(125,245))
        v = int(rng.integers(125,507))
        line = ("16-17","6-7","21-22","28-29")[b%4]
        switch = (t,2,"LINE"+line,1.)
        fault,solo = rng.choice([12,20,23,35],size=2,replace=False)
        load,other = rng.choice([8,21,27],size=2,replace=False)
        torque = float(rng.uniform(.065,.135))
        demand = float(rng.uniform(.08,.125))
        pulse = int(rng.choice([24,30,36]))
        p,q = map(int,rng.choice(PMUS,size=2,replace=False))
        g,h = rng.choice([35,36],size=2)
        shift = int(rng.integers(0,5))
        cases = [
            ("line35",[switch,(u,3,"BUS35",torque)],[]),
            ("line36",[switch,(u,3,"BUS36",torque)],[]),
            ("line_only",[switch],[]),
            ("load_fault",[(t,4,f"BUS{load}",demand),(u,1,f"BUS{fault}",1.)],[]),
            ("isolated_fault",[(v,1,f"BUS{solo}",1.)],[]),
            ("mechanical_load",[(t,3,f"BUS{g}",torque),(u,4,f"BUS{other}",demand)],[]),
            ("gap_bias",[],[(t,5,p,35,1.),(u,7,q,36,float(rng.uniform(.85,1.15)))]),
            ("mixed",[(v,3,f"BUS{h}",torque)],[(v+shift,5,p,35,1.)]),
            ("quiet",[],[])]
        for family,phys,loss in cases:
            rid = rng.bytes(12).hex()
            parent = native.nominal_parent(sim,(rid,prior,phys,loss),seed_i)
            for e in parent["physical"]+parent["truth"]:
                if e["code"] in (3,6):
                    e.update(duration=pulse,end=e["onset"]+pulse)
                    if e["code"]==6:
                        e["end"] = max(e["end"],v+shift+35)
            rows.append(dict(id=rid,block=b,split=split,origin="new",parent=parent,
                             family=family,inertia=inertia,noise_rms=noise))
    seeds = {r["parent"][k] for r in rows for k in ("native_seed","added_noise_seed")}
    if len(seeds)!=160 or len({r["id"] for r in rows})!=720:
        raise ValueError("non-independent blocks")
    DEST.mkdir(exist_ok=True)
    base.write(PLAN,dict(seed=seed,split=[46,10,24],rows=rows,old=base.digest(old.PLAN),
                         plant=plant_seal(sim)))


def worker(row):
    old.seven.old.RUN = WORK
    return old.seven.old.generate_one(row)


def generate(split):
    from cli import forensic_stress as native
    plan = base.read(PLAN)
    if plan["plant"]!=plant_seal(native.base.Plant(base.RUNTIME)):
        raise ValueError("plant or code changed")
    rows = [r for r in plan["rows"] if r["origin"]=="new" and r["split"]==split]
    if split=="test" and not (DEST/"freeze.json").exists():
        raise ValueError("freeze readers first")
    WORK.mkdir(parents=True,exist_ok=True)
    path = DEST/f"{split}.zip"
    with ProcessPoolExecutor(9,initializer=native.init_worker,initargs=(base.RUNTIME,)) as pool:
        ledger = list(pool.map(worker,sorted(rows,key=lambda r:r["id"])))
    with zipfile.ZipFile(path,"x") as z:
        for record in ledger:
            if "failure" in record:
                continue
            p = WORK/(record["id"]+".npy")
            if base.digest(p)!=record["sha256"]:
                raise ValueError("mismatched measurement")
            old.seven.add_entry(z,p.name,p.read_bytes())
    base.write(DEST/f"{split}.json",dict(plan=base.digest(PLAN),archive=base.digest(path),records=ledger))
    print(split,len(ledger),"failures",sum("failure" in x for x in ledger),flush=True)


def data(split):
    if split=="train":
        if base.digest(old.PLAN)!=base.read(PLAN)["old"]:
            raise ValueError("old archive changed")
        for key in old.SIZES:
            yield from old.reports(key)
    path = DEST/f"{split}.zip"
    doc = base.read(DEST/f"{split}.json")
    if doc["plan"]!=base.digest(PLAN) or base.digest(path)!=doc["archive"]:
        raise ValueError("design or archive changed")
    with zipfile.ZipFile(path) as z:
        for r in doc["records"]:
            if "failure" in r:
                yield r["id"],None
            else:
                raw = z.read(r["id"]+".npy")
                if hashlib.sha256(raw).hexdigest()!=r["sha256"]:
                    raise ValueError("bad measurement")
                yield r["id"],np.load(io.BytesIO(raw),allow_pickle=False)


if __name__=="__main__":
    for task in sys.argv[1:]:
        if task=="design":
            design()
        elif task in ("train","cal","test"):
            generate(task)
        else:
            raise ValueError(task)
