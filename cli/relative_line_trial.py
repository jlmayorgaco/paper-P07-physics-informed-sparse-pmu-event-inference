"""Confirm a common-angle-invariant successor on new calibration and holdout blocks."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import heldout_line_trial as base
from models.relative_line_torque import RelativeReader
import numpy as np
from threadpoolctl import threadpool_limits

plant=base.plant
DEST=ROOT/"reproducibility/torque_relative_holdout_20261211"
WORK=ROOT/"output/torque_relative_holdout_20261211"
LOCK=DEST/"method.json"
CAL=DEST/"calibration.json"
ARMS=(*base.ARMS,"absolute_references","absolute_hybrid")


def freeze():
    from cli import forensic_stress as native
    simulator=native.base.Plant(plant.RUNTIME)
    old=plant.read(plant.PLAN)
    rng=np.random.default_rng(651147023)
    rows=[]
    for split,n in (("cal",19),("test",24)):
        for block in range(n):
            onset=int(rng.integers(326,385))
            opening=onset-int(rng.integers(145,186))
            duration=int(rng.choice(base.method.DURATIONS))
            line=plant.TARGET if split=="test" else plant.TRAIN_LINES[(block+block//3)%3]
            mass=float(rng.uniform(.95,1.22))
            noise=float(rng.uniform(.0005,.0015))
            dose=float(rng.uniform(.075,.125))
            nuisance=rng.uniform(-.006,.006,2).tolist()
            seed=int(rng.integers(1,2**29))
            gap=onset+int(rng.integers(-5,6))
            width=int(rng.integers(24,43))
            for context in ("quiet",line):
                for bus in (0,35,36):
                    rid,masked=(rng.bytes(12).hex() for _ in range(2))
                    events=[] if context=="quiet" else [(opening,2,context,1.)]
                    if bus:
                        events.append((onset,3,f"BUS{bus}",dose))
                    parent=native.nominal_parent(simulator,(rid,nuisance,events,[]),seed)
                    for ledger in (parent["truth"],parent["physical"]):
                        for e in ledger:
                            if e["code"]==3:
                                e.update(end=onset+duration,duration=duration)
                    rows.append(dict(id=rid,masked=masked,split=split,block=block,bus=bus,context=context,
                        onset=onset,opening=opening,duration=duration,dose=dose,gap=gap,width=width,
                        inertia=mass,noise_rms=noise,parent=parent))
    seeds={r["parent"]["native_seed"] for r in rows}
    earlier=[old["rows"]]
    for p in ("seven_reclosure_20261211/protocol.json","torque_forecast_blend_20261211/freeze.json",
              "torque_pairs_20261211/design.json","torque_separation_20261211/design.json",
              "torque_reliability_20261211/freeze.json","torque_spectrum_20261211/protocol.json"):
        d=plant.read(ROOT/"reproducibility"/p)
        earlier.append(d.get("rows",d.get("records",[])))
    assert len(seeds)==43 and not seeds.intersection(r["parent"]["native_seed"] for group in earlier for r in group)
    assert len({r[k] for r in rows for k in ("id","masked")})==2*len(rows)
    assert old["case"]==simulator.case_hash and old["runtime"]==simulator.runtime_hashes
    base.check()
    DEST.mkdir(exist_ok=True)
    plant.write(LOCK,dict(seed=651147023,rows=rows,base_method=plant.digest(base.LOCK),
        previous_calibration=plant.digest(base.CAL),runtime=old["runtime"],case=old["case"],versions=old["versions"],
        source=plant.old.code_hash(["cli/relative_line_trial.py","models/relative_line_torque.py"]),
        method="Same frozen off-line bank, matched references, four arms, real mask, search and thresholds "
               "procedure. At each report project the common physical voltage/current angular reference out "
               "of the marginal precision for ALL four source likelihoods. Add frozen absolute references "
               "and absolute hybrid controls with new independent thresholds. No held-out line in fit or cal. "
               "Reason for successor: first calibration had onset estimates at the final clock; eliminating "
               "a common angular shift restored 74/74 clocks on available complete calibration torques. "
               "Absolute per-family and magnitude-only alternatives were inspected on that development set. "
               "The new calibration uses 19 new blocks and the evaluation another 24. Decision identical "
               "to first primary protocol: improvement in forced hybrid-vs-references rank on line/full "
               "plus isolated/gap requires positive net and two-sided paired sign p<.05. All failures count."))


def check():
    doc=plant.read(LOCK)
    if doc["base_method"]!=plant.digest(base.LOCK) or doc["source"]!=plant.old.code_hash(doc["source"]):
        raise ValueError("relative model changed")
    return RelativeReader(base.check().model)


def generate(split,workers):
    from cli import forensic_stress as native
    check()
    doc=plant.read(LOCK)
    sim=native.base.Plant(plant.RUNTIME)
    if (doc["case"]!=sim.case_hash or doc["runtime"]!=sim.runtime_hashes
        or doc["versions"]!={k:plant.version(k) for k in doc["versions"]}):
        raise ValueError("plant changed")
    seal=plant.digest(LOCK if split=="cal" else CAL)
    folder=WORK/split
    folder.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(plant.RUNTIME,)) as pool:
        groups=list(pool.map(plant.worker,((folder,r) for r in doc["rows"] if r["split"]==split)))
    receipts=sorted((r for group in groups for r in group),key=lambda r:r["id"])
    arc=DEST/(split+".zip")
    with zipfile.ZipFile(arc,"x") as z:
        for r in receipts:
            if "failure" not in r:
                data=(folder/(r["id"]+".npy")).read_bytes()
                assert hashlib.sha256(data).hexdigest()==r["sha256"]
                plant.old.add_entry(z,r["id"]+".npy",data)
    plant.write(DEST/(split+"_generation.json"),dict(method=plant.digest(LOCK),seal=seal,
                                                     archive=plant.digest(arc),rows=receipts))


def reports(split):
    doc=plant.read(DEST/(split+"_generation.json"))
    arc=DEST/(split+".zip")
    if (doc["method"]!=plant.digest(LOCK) or doc["seal"]!=plant.digest(LOCK if split=="cal" else CAL)
            or doc["archive"]!=plant.digest(arc)):
        raise ValueError("invalid observation seal")
    with zipfile.ZipFile(arc) as z:
        for r in doc["rows"]:
            if "failure" in r:
                yield r["id"],None
            else:
                data=z.read(r["id"]+".npy")
                assert hashlib.sha256(data).hexdigest()==r["sha256"]
                yield r["id"],np.load(io.BytesIO(data),allow_pickle=False)


def limits():
    doc=plant.read(CAL)
    if doc["method"]!=plant.digest(LOCK) or doc["cal_predictions"]!=plant.digest(DEST/"cal_predictions.json"):
        raise ValueError("invalid thresholds")
    return doc["thresholds"]


def read_one(reader,absolute,report,settings):
    result=reader.read(report)
    ctrl=absolute.read(report)
    for a in ("references","hybrid"):
        result["arms"]["absolute_"+a]=ctrl["arms"][a]
    result["view"]=base.view(report)
    if settings is not None:
        result["arms"]={a:base.publish(v,settings[a][result["view"]]) for a,v in result["arms"].items()}
    return result


def predict(split):
    base.block_plant()
    reader=check()
    absolute=base.method.Reader(reader.model)
    settings=limits() if split=="test" else None
    rows=[]
    for rid,report in reports(split):
        row=dict(id=rid)
        if report is None:
            row["failure"]="generation"
        else:
            try:
                row.update(read_one(reader,absolute,report,settings))
            except (ValueError,ArithmeticError,np.linalg.LinAlgError) as e:
                row["failure"]=repr(e)
        rows.append(row)
    plant.write(DEST/(split+"_predictions.json"),dict(method=plant.digest(LOCK),
        generation=plant.digest(DEST/(split+"_generation.json")),cal=plant.digest(CAL) if settings else None,rows=rows))


def joined(split):
    rows=[t for t in plant.read(LOCK)["rows"] if t["split"]==split]
    refs={t[k]:dict(t,view=v) for t in rows for k,v in (("id","full"),("masked","gap"))}
    pred=plant.read(DEST/(split+"_predictions.json"))
    assert (pred["method"]==plant.digest(LOCK) and pred["generation"]==plant.digest(DEST/(split+"_generation.json"))
            and pred["cal"]==(plant.digest(CAL) if split=="test" else None)
            and sorted(r["id"] for r in pred["rows"])==sorted(refs))
    for r in pred["rows"]:
        t=refs[r["id"]]
        assert split=="test" or t["context"] in ("quiet",*plant.TRAIN_LINES)
        assert "failure" in r or t["view"]==r["view"]
        yield t,r


def calibrate():
    check()
    rows=list(joined("cal"))
    settings={}
    for a in ARMS:
        settings[a]={}
        for v in ("full","gap"):
            pair=[]
            controls=[]
            for b in range(19):
                deficit=[]
                false=[]
                for t,r in rows:
                    if t["view"]!=v or t["block"]!=b:
                        continue
                    if t["bus"]:
                        deficit.append(np.inf if "failure" in r else r["arms"][a]["score"]*(-1 if t["bus"]==35 else 1))
                    else:
                        false.append(np.inf if "failure" in r else r["arms"][a]["detection"])
                assert len(deficit)==4 and len(false)==2
                pair.append(max(deficit))
                controls.append(max(false))
            q,d=sorted(pair)[17],sorted(controls)[17]
            settings[a][v]=dict(source=q if np.isfinite(q) else None,detect=d if np.isfinite(d) else None)
    plant.write(CAL,dict(method=plant.digest(LOCK),cal_predictions=plant.digest(DEST/"cal_predictions.json"),
                        thresholds=settings,order=[18,19]))


def grade():
    reader=check()
    data=dict(reports("test"))
    rec=list(joined("test"))
    control={(t["block"],t["context"],t["view"]):data[r["id"]] for t,r in rec if not t["bus"]}
    groups={}
    for t,r in rec:
        groups.setdefault(t["context"]+"_"+t["view"],[]).append((t,r))
    outcome={}
    for name,group in groups.items():
        errs=[]
        oracle=np.zeros(2,dtype=int)
        for t,r in group:
            twin=control[t["block"],t["context"],t["view"]]
            if "failure" in r or not t["bus"] or twin is None:
                continue
            m=base.method
            y,mask=m.coordinates(data[r["id"]])
            zero,zm=m.coordinates(twin)
            np.testing.assert_array_equal(zm,mask)
            sl=slice(m.START-1,m.STOP)
            pre=slice(m.START-18,m.START)
            bg=m.centered(zero,zm,pre)[sl]
            torque=m.centered(y,mask,pre)[sl]-bg
            forecasts,state=m.backgrounds(reader.model,y,mask)
            valid=mask[sl]
            errs.append([np.linalg.norm((bg-p)[valid])/max(np.linalg.norm(torque[valid]),1e-12)
                         for p in forecasts]+[state["weight"],float(state["line"]==([6,7] if t["context"]==plant.TARGET else None))])
            for k in range(2):
                obs=torque[1:]-m.AR*torque[:-1]
                oracle[k]+=reader.scores(obs,valid[1:]&valid[:-1],k)["bus"]==t["bus"]
        diag=np.asarray(errs)
        outcome[name]=dict(arms={a:base.summary(group,a) for a in ARMS},paired=base.paired(group),
            diagnostics=dict(n=len(errs),error_over_torque=np.median(diag[:,:2],axis=0).tolist(),
                             median_weight=float(np.median(diag[:,2])),recognized=int(diag[:,3].sum()),
                             oracle_rank=oracle.tolist()))
    primary=groups[plant.TARGET+"_full"]+groups["quiet_gap"]
    return dict(test_predictions=plant.digest(DEST/"test_predictions.json"),groups=outcome,
                primary=dict(arms={a:base.summary(primary,a) for a in ARMS},paired=base.paired(primary)))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("freeze","cal-generate","cal-predict","calibrate","test-generate",
                                     "test-predict","grade","verify","read"))
    p.add_argument("file",type=Path,nargs="?")
    p.add_argument("--workers",type=int,default=8)
    args=p.parse_args()
    with threadpool_limits(limits=1):
        if args.action=="freeze": freeze()
        elif args.action.endswith("-generate"): generate(args.action.split("-")[0],args.workers)
        elif args.action.endswith("-predict"): predict(args.action.split("-")[0])
        elif args.action=="calibrate": calibrate()
        elif args.action=="grade": plant.write(DEST/"results.json",grade())
        elif args.action=="verify":
            assert json.loads(json.dumps(grade()))==plant.read(DEST/"results.json")
            print("Relative predictions, controls and paired comparison verified.")
        else:
            base.block_plant()
            reader=check()
            result=read_one(reader,base.method.Reader(reader.model),np.load(args.file,allow_pickle=False),limits())
            print(json.dumps(result,indent=2,allow_nan=False))
