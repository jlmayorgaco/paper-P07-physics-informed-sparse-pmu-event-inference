"""Train without LINE6-7, freeze, predict anonymous masked records, and grade paired transfer."""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import heldout_line_plant as plant
from cli.iekf_read import NoPlant
from models import heldout_line_torque as method
from models.research_corotating_grid import CorotatingGrid
import numpy as np
from scipy.stats import binomtest
from threadpoolctl import threadpool_limits

DEST=plant.DEST
GRID=ROOT/"reproducibility/iekf/grid.json"
BANK=DEST/"bank.npz"
LOCK=DEST/"method.json"
CAL=DEST/"calibration.json"
ARMS=method.ARMS
FILES=("cli/heldout_line_trial.py","cli/heldout_line_plant.py","models/heldout_line_torque.py",
       "models/research_corotating_grid.py","models/iekf_grid.py","models/iekf_reader.py",
       "models/physical_profile.py","cli/iekf_read.py","cli/iekf_trial.py","cli/paired_torque_plant.py")


def block_plant():
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator loaded during inference")
    sys.meta_path.insert(0,NoPlant())


def truth(split):
    rows=[r for r in plant.read(plant.PLAN)["rows"] if r["split"]==split]
    if split!="test" and any(r["context"] not in ("quiet",*plant.TRAIN_LINES)
            or any(e.get("source")==plant.TARGET for e in r["parent"]["physical"]) for r in rows):
        raise ValueError("held-out line in fitting data")
    return {r[k]:dict(r,view=view) for r in rows for k,view in (("id","full"),("masked","gap"))}


def fit():
    block_plant()
    labels=truth("train")
    reports=dict(plant.reports("train"))
    groups={}
    for rid,r in labels.items():
        if r["view"]=="full":
            groups.setdefault((r["block"],r["context"]),{})[r["bus"]]=(r,reports[rid])
    training=[]
    for g in groups.values():
        if all(g[b][1] is not None for b in (0,35,36)):
            training.append((g[0][0],g[0][1],(g[35][1],g[36][1])))
    if len(training)<24:
        raise ValueError("fewer than 24 complete training triplets")
    model=method.fit(CorotatingGrid(GRID),training)
    with BANK.open("xb") as f:
        np.savez_compressed(f,**model)
    plant.write(LOCK,dict(design=plant.digest(plant.PLAN),bank=plant.digest(BANK),grid=plant.digest(GRID),
        source=plant.old.code_hash(FILES),train=plant.digest(DEST/"train_generation.json"),
        training_triplets=len(training),train_lines=list(plant.TRAIN_LINES),excluded=plant.TARGET,
        comparison="Empirical PMU recovery basis and source-duration-inertia regressions vs same models "
                   "with topology-specific recovery directions, mechanical inertia prior, or both. "
                   "Identical measured masks, search grid, nuisance parameters and calibration protocol. "
                   "Source clock and duration integrated; no switch log, known location, or event clock "
                   "given to reader. Tests restricted to BUS35/36 torque or no torque in coarse window.",
        calibration="By actual full/gapped view use rank 18 of 19 worst block deficits across both sources "
                    "and both backgrounds. Same rank on maximum two no-torque controls for detection. "
                    "Always report rank separately. Publish source set only if detection threshold exceeded. "
                    "Missing observations count as failure and extend thresholds to infinity when needed.",
        primary="On 24 independent test blocks compare hybrid vs references by forced rank across four "
                "target records per block: LINE6-7 with complete PMUs and isolated torque with PMU29 loss. "
                "Report also LINE6-7 with loss and isolated complete (same blocks), per-source hits, "
                "detection, correct class/onset/asset, false alarms and singleton errors. Block-level "
                "two-sided sign test and percentile bootstrap of paired mean with fixed seed. Evidence "
                "of improvement requires positive net rank gain and two-sided p<.05. No selection after test. "
                "Post-seal diagnostics: background error relative to matched torque and oracle subtraction."))


def check():
    doc=plant.read(LOCK)
    if (doc["design"]!=plant.digest(plant.PLAN) or doc["bank"]!=plant.digest(BANK)
            or doc["grid"]!=plant.digest(GRID) or doc["source"]!=plant.old.code_hash(FILES)
            or doc["train"]!=plant.digest(DEST/"train_generation.json")):
        raise ValueError("model seal mismatch")
    with np.load(BANK,allow_pickle=False) as z:
        return method.Reader(dict(z))


def view(report):
    return "full" if (report[method.START:method.STOP,:,4]==1).all() else "gap"


def publish(r,limits):
    threshold=limits["source"]
    accepted=([b for b,d in zip(method.BUSES,(-r["score"],r["score"]),strict=True) if d<=threshold]
              if threshold is not None else [])
    detected=limits["detect"] is not None and r["detection"]>limits["detect"]
    return dict(r,detected=detected,sites=(accepted or list(method.BUSES)) if detected else [],
                code=(6 if r["gap_pmu"] is not None else 3) if detected else 0)


def thresholds():
    cal=plant.read(CAL)
    if cal["method"]!=plant.digest(LOCK) or cal["cal_predictions"]!=plant.digest(DEST/"cal_predictions.json"):
        raise ValueError("changed calibration")
    return cal["thresholds"]


def predict(split):
    block_plant()
    reader=check()
    limits=thresholds() if split=="test" else None
    rows=[]
    for rid,report in plant.reports(split):
        row=dict(id=rid)
        if report is None:
            row["failure"]="generation"
        else:
            try:
                row.update(reader.read(report),view=view(report))
                if limits is not None:
                    row["arms"]={a:publish(r,limits[a][row["view"]]) for a,r in row["arms"].items()}
            except (ValueError,ArithmeticError,np.linalg.LinAlgError) as e:
                row["failure"]=repr(e)
        rows.append(row)
    plant.write(DEST/(split+"_predictions.json"),dict(method=plant.digest(LOCK),
        thresholds=plant.digest(CAL) if limits is not None else None,
        generation=plant.digest(DEST/(split+"_generation.json")),rows=rows))


def joined(split):
    d=plant.read(DEST/(split+"_predictions.json"))
    labels=truth(split)
    if (d["method"]!=plant.digest(LOCK) or d["generation"]!=plant.digest(DEST/(split+"_generation.json"))
            or d["thresholds"]!=(plant.digest(CAL) if split=="test" else None)
            or sorted(r["id"] for r in d["rows"])!=sorted(labels)):
        raise ValueError("prediction seal mismatch")
    for r in d["rows"]:
        t=labels[r["id"]]
        if "failure" not in r and r["view"]!=t["view"]:
            raise ValueError("observed view disagrees with instrument ledger")
        yield t,r


def calibrate():
    check()
    rows=list(joined("cal"))
    limits={}
    for a in ARMS:
        limits[a]={}
        for v in ("full","gap"):
            scores={}
            for t,r in rows:
                if t["view"]!=v:
                    continue
                b=t["bus"]
                key="source" if b else "detect"
                x=np.inf
                if "failure" not in r:
                    pred=r["arms"][a]
                    x=pred["score"]*(-1 if b==35 else 1) if b else pred["detection"]
                k=(t["block"],key)
                scores[k]=max(x,scores.get(k,-np.inf))
            out={}
            for key in ("source","detect"):
                values=sorted(x for (block,name),x in scores.items() if name==key)
                assert len(values)==19
                out[key]=values[17] if np.isfinite(values[17]) else None
            limits[a][v]=out
    plant.write(CAL,dict(method=plant.digest(LOCK),cal_predictions=plant.digest(DEST/"cal_predictions.json"),
                        block_rank=[18,19],thresholds=limits))


def summary(records,arm):
    hit={35:0,36:0}
    n=det=complete=single=wrong=covered=false_alarm=controls=fail=0
    for t,r in records:
        bus=t["bus"]
        n+=int(bool(bus))
        controls+=int(not bus)
        if "failure" in r:
            fail+=1
            continue
        v=r["arms"][arm]
        if not bus:
            false_alarm+=int(v["detected"])
            continue
        hit[bus]+=int(v["bus"]==bus)
        det+=int(v["detected"])
        complete+=int(abs(v["onset"]-t["onset"])<=8 and v["bus"]==bus
                     and v["code"]==(3 if t["view"]=="full" else 6)
                     and (t["view"]=="full" or v["gap_pmu"]==29))
        covered+=int(bus in v["sites"])
        if len(v["sites"])==1:
            single+=1
            wrong+=int(bus not in v["sites"])
    return dict(n=n,rank=sum(hit.values()),by_bus=hit,detected=det,joint=complete,single=single,
                wrong_single=wrong,covered=covered,controls=controls,false_alarms=false_alarm,failures=fail)


def paired(records):
    difference=[]
    for b in range(plant.SIZES["test"]):
        block=[x for x in records if x[0]["block"]==b]
        difference.append(summary(block,"hybrid")["rank"]-summary(block,"references")["rank"])
    diff=np.array(difference)
    wins,losses=int(sum(diff>0)),int(sum(diff<0))
    opportunities=sum(bool(t["bus"]) for t,r in records)/len(diff)
    boot=np.random.default_rng(1358).choice(diff,(20000,len(diff))).mean(axis=1)/opportunities
    p=float(binomtest(wins,wins+losses).pvalue) if wins+losses else 1.
    return dict(net=int(diff.sum()),wins=wins,ties=len(diff)-wins-losses,losses=losses,
                differences=difference,p=p,delta=float(diff.mean()/opportunities),
                interval=np.quantile(boot,[.025,.975]).tolist(),improvement=bool(diff.sum()>0 and p<.05))


def grade():
    reader=check()
    records=list(joined("test"))
    arrays=dict(plant.reports("test"))
    control={(t["block"],t["context"],t["view"]):arrays[r["id"]] for t,r in records if not t["bus"]}
    groups={}
    for t,r in records:
        groups.setdefault(t["context"]+"_"+t["view"],[]).append((t,r))
    outcome={}
    for name,group in groups.items():
        errors={0:[],1:[]}
        oracle={0:0,1:0}
        recognized=0
        weights=[]
        for t,r in group:
            if "failure" in r or not t["bus"]:
                continue
            twin=control[t["block"],t["context"],t["view"]]
            if twin is None:
                continue
            sy,m=method.coordinates(arrays[r["id"]])
            cy,cm=method.coordinates(twin)
            assert np.array_equal(m,cm)
            pre=slice(method.START-18,method.START)
            sl=slice(method.START-1,method.STOP)
            s=method.centered(sy,m,pre)[sl]
            c=method.centered(cy,cm,pre)[sl]
            f,state=method.backgrounds(reader.model,sy,m)
            valid=m[sl]
            incremental=s-c
            den=np.linalg.norm(incremental[valid])
            for k in range(2):
                errors[k].append(float(np.linalg.norm((c-f[k])[valid])/max(den,1e-12)))
                v=reader.scores(incremental[1:]-method.AR*incremental[:-1],valid[1:]&valid[:-1],k)
                oracle[k]+=int(v["bus"]==t["bus"])
            recognized+=int(state["line"]==([6,7] if t["context"]==plant.TARGET else None))
            weights.append(state["weight"])
        outcome[name]=dict(arms={a:summary(group,a) for a in ARMS},paired=paired(group),
            diagnostics=dict(n=len(weights),recognized=recognized,median_weight=float(np.median(weights)),
                error_over_torque=[float(np.median(errors[k])) for k in range(2)],
                oracle_rank=[oracle[k] for k in range(2)]))
    primary=groups[plant.TARGET+"_full"]+groups["quiet_gap"]
    return dict(test_predictions=plant.digest(DEST/"test_predictions.json"),groups=outcome,
                primary=dict(paired=paired(primary),arms={a:summary(primary,a) for a in ARMS}))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("fit","cal-predict","calibrate","test-predict","grade","verify","read"))
    p.add_argument("file",type=Path,nargs="?")
    args=p.parse_args()
    with threadpool_limits(limits=1):
        if args.action=="fit":
            fit()
        elif args.action=="calibrate":
            calibrate()
        elif args.action=="grade":
            plant.write(DEST/"results.json",grade())
        elif args.action=="verify":
            import json
            assert json.loads(json.dumps(grade()))==plant.read(DEST/"results.json")
            print("Reproduced held-out scoring, controls, paired comparison and diagnostics.")
        elif args.action=="read":
            import json
            block_plant()
            reader=check()
            report=np.load(args.file,allow_pickle=False)
            result=reader.read(report)
            limits=thresholds()
            result["arms"]={a:publish(v,limits[a][view(report)]) for a,v in result["arms"].items()}
            print(json.dumps(result,indent=2,allow_nan=False))
        else:
            predict(args.action.split("-")[0])
