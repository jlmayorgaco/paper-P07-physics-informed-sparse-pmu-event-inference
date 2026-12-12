"""Post-hoc stress diagnostics, without changing the frozen reader or primary cohort."""
import sys
from cli.seven_compare import DEST, LOCK, PLAN, PRED, NoPlant, base, check, reports, sw
from cli.seven_locate import load_bank, locate
from cli.seven_score import metrics

import numpy as np
from threadpoolctl import threadpool_limits


def noisy(a,rng,rms):
    # Additional errors in each of the two phasors are independent; AR(1) in time.
    z = (rng.normal(size=a.shape[:2]+(2,))+1j*rng.normal(size=a.shape[:2]+(2,)))*rms/np.sqrt(2.)
    for k in range(1,len(z)):
        z[k] = .65*z[k-1]+np.sqrt(1-.65**2)*z[k]
    u = a.copy()
    v,i = 1+z[...,0], 1+.5*z[...,1]
    u[...,0] += np.log(np.abs(v))
    u[...,1] += np.angle(v)
    u[...,2] *= np.abs(i)
    u[...,3] += np.rad2deg(np.angle(i))
    u[a[:,:,4]==0] = 0.
    return u


def diagnostics():
    check()
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant imported")
    sys.meta_path.insert(0,NoPlant())
    bank,t = load_bank(DEST)
    pred = base.read(PRED)
    meta = {r["id"]:r for r in base.read(PLAN)["rows"] if r["split"]=="test"}
    data = dict(reports("test"))
    if set(data)!=set(meta) or any(a is None for a in data.values()):
        raise ValueError("requires complete cohort")
    if any(locate(a,bank,t)!=pred["primary"][rid]["p07"] for rid,a in data.items()):
        raise ValueError("standalone predictions differ from the seal")
    stress = {}
    for index,bus in enumerate(sw.PMUS):
        scored = []
        for rid,report in data.items():
            row = meta[rid]
            if row["family"] in ("mixed","gap_bias"):
                continue
            a = report.copy()
            a[:,index,:] = 0.
            calls = locate(a,bank,t)
            if bus==29 and calls!=pred["missing"][rid]["p07"]:
                raise ValueError("PMU29 replay differs")
            events,extras = base.score(row["parent"]["truth"],calls)
            scored.append(dict(family=row["family"],events=events,extras=extras,failed=False))
        stress[str(bus)] = metrics(scored)
    seed = 54384201
    rng = np.random.default_rng(seed)
    quiet = {rid:a for rid,a in data.items() if meta[rid]["family"]=="quiet"}
    noise = {}
    for rms in (.001,.003):
        by_record = {}
        for rid,a in quiet.items():
            counts = [len(locate(noisy(a,rng,rms),bank,t)) for _ in range(50)]
            by_record[rid] = dict(alarms=sum(counts),triggered=sum(n>0 for n in counts))
        noise[str(rms)] = dict(views=len(quiet)*50,by_record=by_record,
                               alarms=sum(c["alarms"] for c in by_record.values()))
    out = dict(status="post-hoc, same test blocks, no new independent trajectories or refitting",
               predictions=base.digest(PRED),freeze=base.digest(LOCK),standalone_equal=len(data),
               removed=stress,noise_seed=seed,additional_voltage_rms=noise)
    path = DEST/"audit.json"
    if path.exists():
        if base.read(path)!=out:
            raise ValueError("audit mismatch")
    else:
        base.write(path,out)
    for k,v in stress.items():
        print(k,v["hit"],v["correct_class"],v["exact"],v["extras"],v["sets"])
    for k,v in noise.items():
        print(k,v["views"],v["alarms"])


if __name__=="__main__":
    with threadpool_limits(limits=1):
        diagnostics()
