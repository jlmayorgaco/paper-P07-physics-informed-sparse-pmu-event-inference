"""Offline transfer pilot. Register, predict and grade in separate processes."""
import os
os.environ["MKL_THREADING_LAYER"] = "SEQUENTIAL"
import sys
import numpy as np
from threadpoolctl import threadpool_limits

from cli import trial7030 as trial
from cli.shared_location_audit import OUT, library, source, increments
from cli.panel7030 import ROOT, code_hash, base
from cli.score7030 import summarize
from models.seven_windows import phasors,PMUS

VALID = ROOT/"output/torque_recovery/blind"
LOCK = OUT/"protocol.json"
PRED = OUT/"calls.json"
GRADE = OUT/"replication.json"
SYSTEMS = ("atlas","trees","gnn","tnn","p07")
VOTERS = ("trees","gnn","tnn")


def assets():
    doc = trial.check()
    seal = base.read(ROOT/"reproducibility/torque_recovery/data_seal.json")["sha256"]
    for name in ("pmu.npy","design.json"):
        if base.digest(VALID/name)!=seal[name]:
            raise ValueError(name)
    return dict(parent=base.digest(trial.FREEZE),data=seal,
                code=code_hash(["cli/shared_location_audit.py","cli/shared_fusion.py","cli/score7030.py",
                                "cli/seven_compare_ml.py"]),
                original_bank=doc["inputs"][trial.ATLAS.relative_to(ROOT).as_posix()])


def freeze():
    base.write(LOCK,dict(**assets(),status="Exploratory repeat on an existing ANDES archive, not an untouched trial.",
        origin="Rules selected after reviewing andes7_comparison and the earlier seven-class results. "
               "Use different archived torque_recovery trajectories; the same simulator and site families.",
        method="Compare the frozen 70/30 readers with and without the same point source ranker. "
               "Fusion uses tree alarms for shunt, demand and bias, atlas for line with reversal, "
               "observed gaps for loss, any mixed vote at a gap, two votes for a standalone torque. "
               "Ablation replaces only tree line declarations. No threshold search.",
        endpoints="One-to-one absolute onset <=8, then full class and all assets. Primary pilot win "
                  "requires strictly more exact diagnoses and no more extras than both shared-ranker "
                  "ExtraTrees and GNN. Also report precision, F1, per-class counts, original endpoints, "
                  "paired block gains and the contribution of the extra voters. No online claim."))


def check():
    if any(base.read(LOCK)[k]!=v for k,v in assets().items()):
        raise ValueError("changed protocol")


def reversal(dy,t):
    # The signature can move within an analysis frame. Use the strongest edge.
    z = dy.reshape(len(dy),-1)
    front = z[max(0,t-2):t+4]
    if len(front)==0:
        return False
    x = front[np.linalg.norm(front,axis=1).argmax()]
    tail = z[t+8:t+91]
    return bool(np.any(tail@x < -.25*(x@x)))


def pick(events,classes):
    return [e for e in events if e["code"] in classes]


def proposals(raw,m,dy,only_lines=False):
    # Complement the forest with a physical line detector, independently of voltage labels.
    out = pick(raw["trees"],(1,4,7))
    for e in pick(raw["atlas"],(2,)):
        t = e["onset"]
        if reversal(dy,t) and not any(abs(t-a["onset"])<=75 for a in out):
            out.append(e)
    if only_lines:
        return sorted(out+pick(raw["trees"],(3,5,6)),key=lambda z:z["onset"])
    # Loss of a report is observed, but a concurrent mechanical intervention needs a vote.
    for t,p in np.argwhere(m[:-1]&~m[1:])+[1,0]:
        votes = [e for arm in VOTERS for e in pick(raw[arm],(6,)) if abs(e["onset"]-t)<=8]
        pmu = PMUS[p]
        if votes:
            out.append(dict(votes[0],onset=int(t),pmu=pmu))
        else:
            out.append(dict(code=5,i=pmu,j=pmu,onset=int(t)))
    for arm in VOTERS:
        for e in pick(raw[arm],(3,)):
            t = e["onset"]
            agree = [q for name in VOTERS if name!=arm for q in pick(raw[name],(3,))
                     if abs(q["onset"]-t)<=8]
            if agree and not any(abs(a["onset"]-t)<=10 for a in out):
                out.append(e)
    return sorted(out,key=lambda z:z["onset"])


def shared(raw,array,bank):
    y,m = phasors(array)
    dy = increments(y,m)
    ans = {name:raw[name] for name in SYSTEMS}
    for name in SYSTEMS:
        ans[name+"_shared"] = [source(e,y,m,dy,bank,True) for e in raw[name]]
    for name in ("line_swap","fusion"):
        calls = proposals(raw,m,dy,only_lines=name=="line_swap")
        ans[name] = [source(e,y,m,dy,bank,True) for e in calls]
    return ans


def predict():
    if trial.NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant in prediction process")
    sys.meta_path.insert(0,trial.NoPlant())
    check()
    readers = trial.Readers(base.read(trial.FREEZE))
    bank = library(trial.ATLAS)
    x = np.load(VALID/"pmu.npy",allow_pickle=False,mmap_mode="r")
    raw = readers.run((str(i),a) for i,a in enumerate(x))
    rows = [shared(raw[str(i)],a,bank) for i,a in enumerate(x)]
    base.write(PRED,dict(protocol=base.digest(LOCK),rows=rows))


def grade():
    check()
    doc = base.read(PRED)
    meta = base.read(VALID/"design.json")
    if doc["protocol"]!=base.digest(LOCK) or len(doc["rows"])!=len(meta):
        raise ValueError("changed predictions")
    summaries = {}
    for arm in doc["rows"][0]:
        rows = []
        for r,outputs in zip(meta,doc["rows"],strict=True):
            truth = [dict(e,bus=int(e["source"][3:])) if e["code"]==6 else e for e in r["truth"]]
            ev,fp = base.score(truth,outputs[arm])
            rows.append(dict(events=ev,extra=fp,family=r["arm"],block=r["block"],failed=False))
        s = summarize(rows)
        s["block_hits"] = [sum(e["exact"] for r in rows if r["block"]==k for e in r["events"])
                           for k in sorted({r["block"] for r in rows})]
        summaries[arm] = s
        print(arm,s["matched"],s["correct_class"],s["exact"],s["extra"],round(s["f1_observed"],4))
    result = dict(seal=base.digest(PRED),metrics=summaries,comparisons={})
    f = summaries["fusion"]
    for name in ("trees_shared","gnn_shared","tnn_shared","atlas_shared","line_swap"):
        b = summaries[name]
        delta = np.subtract(f["block_hits"],b["block_hits"])
        result["comparisons"][name] = dict(gain=int(delta.sum()),extra_difference=f["extra"]-b["extra"],
            wins=int((delta>0).sum()),ties=int((delta==0).sum()),losses=int((delta<0).sum()),
            passed=bool(delta.sum()>0 and f["extra"]<=b["extra"]))
    result["passes_primary_rule"] = all(result["comparisons"][k]["passed"] for k in ("trees_shared","gnn_shared"))
    if GRADE.exists():
        if base.read(GRADE)!=result:
            raise ValueError("regrade mismatch")
    else:
        base.write(GRADE,result)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        {"freeze":freeze,"predict":predict,"grade":grade}[sys.argv[1]]()
