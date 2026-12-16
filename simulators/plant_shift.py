"""Matched ANDES draws under independently perturbed plant parameters. No reader imports."""
import os
for key in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS","NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"

from concurrent.futures import ProcessPoolExecutor
import gc
import hashlib
import json
from pathlib import Path
import secrets
import sys
from unittest.mock import patch
import zipfile
import numpy as np
from cli import transfer_panel as design
from simulators import blind_panel

base = design.base
ROOT = base.ROOT
OUT = ROOT/"reproducibility/plant_shift"
WORK = ROOT/"output/plant_shift"
LOCK,DRAW = OUT/"protocol.json",OUT/"draw.json"
SIZES = dict(nominal=24,joint=24,inertia=8,control=8,load=8)
FIELDS = {"GENROU.M":"mass","TGOV1N.R":"droop","TGOV1N.T1":"gov_time",
          "TGOV1N.T3":"gov_time","IEEEX1.TA":"avr_time","IEEEX1.TE":"avr_time",
          "IEEEX1.KA":"avr_gain","IEEEST.KS":"pss_gain"}
ZIP = ("p2p","p2i","p2z","q2q","q2i","q2z")
ALTER = ("Ppf","Qpf","Ipeq","Iqeq","Req","Xeq")


def sample(rng):
    def factors():
        return (1+rng.choice([-1.,1.],10)*rng.uniform(.10,.20,10)).tolist()
    z,i = float(rng.uniform(.2,.4)),float(rng.uniform(.1,.2))
    return dict(**{k:factors() for k in dict.fromkeys(FIELDS.values())},zip=[1-z-i,i,z])


def factors(arm,theta):
    if arm not in SIZES:
        raise ValueError(arm)
    scale = {}
    for name,k in FIELDS.items():
        include = arm in ("joint","inertia" if k=="mass" else "control")
        scale[name] = theta[k] if include else [1.]*10
    return scale,theta["zip"] if arm in ("joint","load") else [1.,0.,0.]


def parameter(s,field):
    model,key = field.split(".")
    return getattr(getattr(s,model),key)


def configure(s,arm,theta,truth,report):
    weights,zip3 = factors(arm,theta)
    before = {}
    for name,w in weights.items():
        v = parameter(s,name)
        before[name] = np.array(v.v,dtype=float)
        assert len(v.v)==10 and np.all(before[name]!=0)
        v.v[:] = (before[name]*w).tolist()
    report["input"] = {k:(x*weights[k]).tolist() for k,x in before.items()}
    real_setup = s.setup
    load = next((e for e in truth if e["code"]==4),None)
    def setup(*args,**kwargs):
        for key,value in zip(ZIP,zip3*2,strict=True):
            setattr(s.PQ.config,key,value)
        # The runtime already schedules Ppf and Qpf. Apply the identical fractional
        # intervention to constant current and admittance at the same two times.
        if load is not None and zip3[1]>0:
            for field in ALTER[2:]:
                for edge,ratio in (("onset",1+load["strength"]),("end",1/(1+load["strength"]))):
                    s.add("Alter",idx=f"ZIP_{field}_{edge}",model="PQ",dev=load["idx"],
                          src=field,attr="v",t=load[edge]/30,method="*",amount=ratio)
        return real_setup(*args,**kwargs)
    s.setup = setup
    real_run = s.TDS.run
    def run(*args,**kwargs):
        report["effective"] = {k:np.asarray(parameter(s,k).v).tolist() for k in weights}
        report["zip"] = [float(s.PQ.get_inputs()[k]) for k in ZIP]
        np.testing.assert_allclose(report["zip"],zip3*2,rtol=0,atol=1.e-12)
        np.testing.assert_allclose(s.dae.Tf[s.GENROU.omega.a],s.GENROU.M.v,rtol=1.e-10)
        snapshot = {name:getattr(s.PQ,name).v.copy() for name in ALTER}
        if load:
            j = s.PQ.idx2uid(load["idx"])
            report["at_load"] = {name:float(a[j]) for name,a in snapshot.items()}
        ok = real_run(*args,**kwargs)
        if ok:
            for k,a in snapshot.items():
                np.testing.assert_allclose(getattr(s.PQ,k).v,a,atol=1.e-9,rtol=1.e-9)
        return ok
    s.TDS.run = run


def simulate(task):
    import andes
    arm,theta,r = task
    create = andes.load
    report = {}
    def load(*args,**kwargs):
        s = create(*args,**kwargs)
        configure(s,arm,theta,r["truth"],report)
        return s
    with patch.object(andes,"load",load):
        x,audit = blind_panel._task_worker((r["truth"],r["condition"],r["seed"],r["noise"]))
    if "at_load" in report:
        e = next(e for e in r["truth"] if e["code"]==4)
        expected = ALTER if arm in ("load","joint") else ALTER[:2]
        actions = audit["load_alter_actions"]
        assert len(actions)==2*len(expected)
        for field in expected:
            events = [v for v in actions if v["source"]==field]
            np.testing.assert_allclose([v["time_s"] for v in events],[e["onset"]/30,e["end"]/30],atol=1.e-6)
            np.testing.assert_allclose([v["value"] for v in events],
                 np.array([1+e["strength"],1])*report["at_load"][field],rtol=1.e-8,atol=1.e-9)
    assert report["effective"] and abs(audit["tds_end_s"]-24)<1.e-7
    return x,dict(audit=audit,plant=report)


def catalog():
    os.environ["P07_BLIND_RUNTIME"] = str(base.RUNTIME)
    plants = blind_panel._activate(base.RUNTIME)
    import andes
    case = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    assert base.digest(case)==base.read(ROOT/"reproducibility/transfer_36/export.json")["sha256"]["case"]
    return plants.andes_catalog(case)


def tasks(seed):
    schedules,parameters = [np.random.default_rng(k) for k in np.random.SeedSequence(seed).spawn(2)]
    case = catalog()
    for b in range(max(SIZES.values())):
        rows,views = design.plan(case,schedules,b)
        theta = sample(parameters)
        yield b,rows,views,theta


def execute(job):
    dest,arm,theta,r = job
    name = f'{r["block"]}_{r["family"]}'
    ident = hashlib.sha256(json.dumps([base.digest(LOCK),base.digest(DRAW),arm,theta,r],
                                      sort_keys=True).encode()).hexdigest()
    seal = dest/(name+".json")
    data = dest/(name+".npy")
    if seal.exists():
        saved = base.read(seal)
        if saved["id"]!=ident or saved["data"]!=base.digest(data):
            raise ValueError("bad checkpoint")
        return
    x,audit = simulate((arm,theta,r))
    np.save(data,x,allow_pickle=False)
    blind_panel._atomic_json(seal,dict(id=ident,data=base.digest(data),**audit))
    gc.collect()


def assemble(arm,plans):
    dest = WORK/arm
    n = SIZES[arm]
    rows,values = [],{}
    for b,records,views,theta in plans[:n]:
        for r in records:
            stem = dest/f'{b}_{r["family"]}'
            stats = base.read(stem.with_suffix(".json"))
            assert base.digest(stem.with_suffix(".npy"))==stats["data"]
            x = np.load(stem.with_suffix(".npy"),allow_pickle=False)
            values[b,r["family"]] = x
            rows.append(dict(r,**stats))
        for r in views:
            x = values[b,r["parent"]].copy()
            e = r["truth"][0]
            part = x[e["onset"]:e["end"],r["channel"]]
            if e["code"]==7:
                part[:,0] += .015*e["strength"]
                part[:,2] += 25*e["strength"]
            else:
                part[:] = 0.
            values[b,r["family"]] = x
            rows.append(r)
    rng = np.random.default_rng(np.random.SeedSequence([base.read(DRAW)["seed"],list(SIZES).index(arm)+1,3]))
    rng.shuffle(rows)
    x = np.stack([values[r["block"],r["family"]] for r in rows])
    assert x.shape==(13*n,720,8,5) and np.isfinite(x).all()
    np.save(dest/"pmu.npy",x,allow_pickle=False)
    blind_panel._atomic_json(dest/"labels.json",dict(rows=rows,parameters=[p[-1] for p in plans[:n]]))
    path = OUT/(arm+".zip")
    if not path.exists():
        with zipfile.ZipFile(path,"x",compression=zipfile.ZIP_DEFLATED) as z:
            for k in ("labels.json","pmu.npy"):
                z.write(dest/k,k)
    hashes = {k:base.digest(dest/k) for k in ("labels.json","pmu.npy")}
    with zipfile.ZipFile(path) as z:
        assert all(hashlib.sha256(z.read(k)).hexdigest()==v for k,v in hashes.items())
    return dict(rows=len(rows),tds=n*9,archive=base.digest(path),files=hashes)


def draw(workers):
    if (OUT/"seal.json").exists():
        raise ValueError("panel already complete")
    lock = base.read(LOCK)
    for name,value in lock["source"].items():
        if base.digest(ROOT/name)!=value:
            raise ValueError(name)
    if not DRAW.exists():
        base.write(DRAW,dict(lock=base.digest(LOCK),seed=secrets.randbits(62)))
    d = base.read(DRAW)
    assert d["lock"]==base.digest(LOCK)
    plans = list(tasks(d["seed"]))
    jobs = []
    for arm,n in SIZES.items():
        dest = WORK/arm
        dest.mkdir(exist_ok=True,parents=True)
        for b,records,_,theta in plans[:n]:
            jobs += [(dest,arm,theta,r) for r in records]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i,_ in enumerate(pool.map(execute,jobs),1):
            if i%18==0:
                print(i,len(jobs),flush=True)
    result = {arm:assemble(arm,plans) for arm in SIZES}
    base.write(OUT/"seal.json",dict(lock=d["lock"],draw=base.digest(DRAW),arms=result))


if __name__=="__main__":
    draw(int(sys.argv[1]))
