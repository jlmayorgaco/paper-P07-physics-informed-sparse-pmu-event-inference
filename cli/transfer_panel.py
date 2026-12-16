"""Sealed paired trajectories. Generation only. No tuning or predictions."""
from concurrent.futures import ProcessPoolExecutor
import os
import secrets
from pathlib import Path
import numpy as np
from cli import iekf_trial as base
from simulators import blind_panel

OUT = base.ROOT/"reproducibility/transfer_36"
WORK = base.ROOT/"output/transfer_36"
LOCK = OUT/"protocol.json"
DRAW = OUT/"draw.json"
SEAL = OUT/"seal.json"
BLOCKS = 24
PMUS = (2,5,6,10,19,22,29,39)


def plan(catalog,rng,b):
    condition = dict(load_scale=float(rng.uniform(.94,1.06)))
    noise = int(rng.integers(2**31))
    def event(code,t,d,strength,**site):
        return dict(code=code,onset=t,end=t+d,duration=d,strength=strength,**site)
    def randint(lo,hi):
        return int(rng.integers(lo,hi+1))
    t = randint(250,505)
    d = randint(25,64)
    gain = float(rng.uniform(.08,.12))
    gap = randint(28,69)
    switch = ("LINE7-8","LINE21-22")[b%2]
    key = next(x for x in catalog["lines"] if x["source"]==switch)
    duration = randint(25,64)
    line = event(2,t-gap-duration,duration,1.,source=switch,a=key["a"],b=key["b"],line=key["idx"])
    load = (16,21,24,27)[b%4]
    idx = next(x["idx"] for x in catalog["loads"] if x["bus"]==load)
    fault = (6,14,21,27)[(b//2)%4]
    def pulse(i):
        return event(3,t,d,gain,source=f"BUS{i}",bus=i)
    other = (30,31,33,34,37,39)[(b%6+b//6)%6]
    records = dict(quiet=[],switch=[line],isolated35=[pulse(35)],isolated36=[pulse(36)],
                   line35=[line,pulse(35)],line36=[line,pulse(36)],other=[pulse(other)],
                   load=[event(4,randint(90,520),randint(25,64),float(rng.uniform(.06,.18)),
                               source=f"BUS{load}",bus=load,idx=idx)],
                   fault=[event(1,randint(90,520),randint(8,54),1.,source=f"BUS{fault}",bus=fault)])
    rows = [dict(block=b,family=f,truth=truth,condition=condition,noise=noise,
                 seed=randint(1,2**31-1)) for f,truth in records.items()]
    views = []
    for code,source,ch in [(5,"quiet",b%8),(7,"quiet",(b+3)%8),
                            (6,"isolated35",(b+1)%8),(6,"isolated36",(b+1)%8)]:
        start = t if code==6 else randint(90,520)
        length = d if code==6 else randint(20,60)
        pmu = f"PMU{PMUS[ch]}"
        e = event(code,start,length,float(rng.uniform(.7,1.3)) if code==7 else 1.,pmu=pmu,source=pmu)
        if code==6:
            e = dict(records[source][0],code=6,pmu=pmu)
        views.append(dict(block=b,family="mixed"+source[-2:] if code==6 else ("loss" if code==5 else "bias"),
                          truth=[e],parent=source,channel=ch))
    return rows,views


def draw():
    import andes
    if SEAL.exists():
        raise ValueError("already complete")
    os.environ["P07_BLIND_RUNTIME"] = str(base.RUNTIME)
    plants = blind_panel._activate(base.RUNTIME)
    case = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    if base.digest(case)!=base.read(OUT/"export.json")["sha256"]["case"]:
        raise ValueError("case mismatch")
    catalog = plants.andes_catalog(case)
    if not DRAW.exists():
        base.write(DRAW,dict(lock=base.digest(LOCK),seed=secrets.randbits(62)))
    meta = base.read(DRAW)
    if meta["lock"]!=base.digest(LOCK):
        raise ValueError("invalid draw")
    rng = np.random.default_rng(meta["seed"])
    plans = [plan(catalog,rng,b) for b in range(BLOCKS)]
    rows = [r for group,_ in plans for r in group]
    tasks = [(r["truth"],r["condition"],r["seed"],r["noise"]) for r in rows]
    WORK.mkdir(exist_ok=True,parents=True)
    pmu = {}
    with ProcessPoolExecutor(max_workers=8) as pool:
        for n,(row,(x,audit)) in enumerate(zip(rows,pool.map(blind_panel._task_worker,tasks),strict=True),1):
            pmu[row["block"],row["family"]] = x
            row["audit"] = audit
            if n%18==0:
                print(n,"/",len(tasks),flush=True)
    for _,views in plans:
        for row in views:
            x = pmu[row["block"],row["parent"]].copy()
            e = row["truth"][0]
            segment = x[e["onset"]:e["end"],row["channel"]]
            if e["code"]==7:
                segment[:,0] += .015*e["strength"]
                segment[:,2] += 25*e["strength"]
            else:
                segment[:] = 0.
            pmu[row["block"],row["family"]] = x
            rows.append(row)
    rng.shuffle(rows)
    values = np.stack([pmu[r["block"],r["family"]] for r in rows])
    assert values.shape==(13*BLOCKS,720,8,5) and np.isfinite(values).all()
    np.save(WORK/"pmu.npy",values,allow_pickle=False)
    base.write(WORK/"labels.json",rows)
    base.write(SEAL,dict(lock=base.digest(LOCK),draw=base.digest(DRAW),count=len(rows),simulations=len(tasks),
                         data=base.digest(WORK/"pmu.npy"),labels=base.digest(WORK/"labels.json")))
