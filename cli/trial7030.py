"""Freeze detectors, then replay anonymous records without loading the simulator."""
import os
os.environ["MKL_THREADING_LAYER"] = "SEQUENTIAL"
import sys
from importlib.metadata import version

import numpy as np
from threadpoolctl import threadpool_limits

from cli import fit7030 as fit
from cli.panel7030 import base, ROOT, DEST, PLAN, data, old, code_hash
from cli.iekf_read import NoPlant
from cli.seven_locate import locate, load_bank
from models import transfer7030 as transfer
from models.seven_support import locate_supported
from models import seven_windows as sw

SGS = ROOT.parent/"sgsma_pmu_feature_detector"
RAW = SGS/"data/raw0001"
LABELS = SGS/"outputs/event_catalog/event_catalog.csv"
PANEL = ROOT/"output/andes7_comparison/blind"
ATLAS = old.seven.predecessor.DEST/"forcing_bank.npz"
FREEZE = DEST/"freeze.json"
PRED = DEST/"predictions.json"
ARMS = ("p07","previous","atlas",*fit.LEARNED)
VIEWS = ("test","without29","without39","andes555","raw")
CODE = ["cli/fit7030.py","cli/trial7030.py","cli/panel7030.py","cli/seven_locate.py",
        "models/transfer7030.py","models/seven_support.py",*base.read(old.DEST/"freeze.json")["code"]]


def assets():
    paths = [PLAN,old.PLAN,ATLAS,old.DEST/"contrast.npz",old.DEST/"freeze.json",
             *(DEST/f"{s}.{ext}" for s in ("train","cal") for ext in ("zip","json")),
             *(old.DEST/f"{s}.{ext}" for s in old.SIZES for ext in ("zip","json")),
             *(DEST/f"{s}.json" for s in ("p07",*fit.LEARNED)),DEST/"p07.npz",
             *(DEST/f"{a}_{seed}.npz" for a in fit.NEURAL for seed in fit.SEEDS)]
    if base.read(PANEL/"data_seal.json")["sha256"]["pmu.npy"]!=base.digest(PANEL/"pmu.npy"):
        raise ValueError("archived PMUs changed")
    return dict(code=code_hash(CODE),inputs={p.relative_to(ROOT).as_posix():base.digest(p) for p in paths},
                raw={p.name:base.digest(p) for p in [LABELS,*(RAW/f"Bus{b}_Competition_Data_nanmask.csv" for b in sw.PMUS)]},
                andes555={p:base.digest(PANEL/p) for p in ["design.json","pmu.npy","data_seal.json"]},
                versions={p:version(p) for p in ("numpy","scipy","torch","scikit-learn","pandas","andes")})


def freeze():
    base.write(FREEZE,dict(**assets(),arms=ARMS,views=VIEWS,primary="p07",
        thresholds={a:base.read(DEST/f"{a}.json")["threshold"] for a in ("p07",*fit.LEARNED)},
        protocol=[
          "80 independent design blocks of nine schedules. 38 earlier blocks move to development only. "
          "46 training, 10 calibration, 24 new test. Primary denominator includes all planned events. "
          "Show valid records separately and identify all simulator failures. No replacement.",
          "Anonymous whole-record time assignment within 8 frames before class and asset. Grade first source "
          "even for sets. Exact requires both terminals and both mixed assets. Count all unmatched calls.",
          "Primary: joint hits versus previous contrast, trees, GNN and temporal Transformer. Require more hits "
          "and no more extra calls. Secondary: per-class metrics, timing, exact F1, counts and quiet alarms. "
          "10000 resamples of whole paired blocks, two-sided exact block sign tests with Holm adjustment.",
          "Stress: remove terminal 29 or 39 throughout all files. Score physical and quiet families only. "
          "Atlas adds 39/46/19 pre-existing nominal references for steps. This is a secondary method.",
          "Archived ANDES 555 and SGSMA RAW0001 are retrospective transfer checks, never pooled. "
          "For RAW0001 use synchronized positive sequences, subtract common angle increment, 480-frame "
          "interiors. Also report the ABC sequence check separately for atlas. Keep all 12 guide labels. "
          "A generation prediction while a PMU is lost also implies a mixed call, and vice versa. "
          "Order coincident calls and labels by code. No use of Event in prediction. "
          "Per-file alarms and excess per minute are distinct. No tuning after this freeze."]))


def check():
    doc = base.read(FREEZE)
    if any(doc[k]!=v for k,v in assets().items()):
        raise ValueError("changed reader, software or inputs")
    return doc


class Readers:
    def __init__(self,doc):
        self.thresholds = doc["thresholds"]
        self.prior = load_bank(old.DEST)
        with np.load(DEST/"p07.npz",allow_pickle=False) as z:
            self.bank = {k:z[k] for k in z.files}
        self.atlas = transfer.broad_templates(ATLAS)
        self.models = {arm:fit.restore(arm) for arm in fit.LEARNED}

    def run(self,stream):
        out = {}
        samples = []
        def process():
            if not samples:
                return
            for arm,nets in self.models.items():
                decoded = fit.score_windows(arm,nets,samples)
                for (rid,_,_),calls in zip(samples,decoded,strict=True):
                    out[rid][arm] = [c for c in calls if c["score"]>=self.thresholds[arm]]
            samples.clear()
        for rid,a in stream:
            out[rid] = {}
            if a is None:
                continue
            y,m = sw.phasors(a)
            calls = locate_supported(a,self.bank,self.thresholds["p07"])
            out[rid] = dict(p07=calls,previous=locate(a,*self.prior),atlas=transfer.broaden(calls,y,m,self.atlas))
            samples.append((rid,y,m))
            if len(samples)==32:
                process()
        process()
        return out


def simultaneous(calls,x):
    result = []
    for c in calls:
        result.append(c)
        lost = np.flatnonzero(x[c["onset"],:,4]==0)
        if c["code"]==3 and len(lost)==1:
            result.append(dict(c,code=6,pmu=sw.PMUS[lost[0]]))
        if c["code"]==6:
            result.append(dict(c,code=3))
    return sorted(result,key=lambda e:(e["onset"],e["code"]))


def predict(which):
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator present")
    sys.meta_path.insert(0,NoPlant())
    readers = Readers(check())
    for view in which:
        if view=="raw":
            t,x,stat = transfer.read_competition(RAW)
            chunks = readers.run(transfer.chunks(x))
            calls = {a:transfer.stitch({k:j[a] for k,j in chunks.items()},len(x)) for a in ARMS}
            calls["abc"] = transfer.with_parity(calls["atlas"],x,stat)
            rows = {"raw":{a:simultaneous(c,x) for a,c in calls.items()}}
        elif view=="andes555":
            arr = np.load(PANEL/"pmu.npy",mmap_mode="r",allow_pickle=False)
            rows = readers.run((str(i),a) for i,a in enumerate(arr))
        elif view in VIEWS:
            def stream():
                for rid,a in data("test"):
                    if a is not None and view!="test":
                        a[:,sw.PMUS.index(int(view[-2:])),:] = 0.
                    yield rid,a
            rows = readers.run(stream())
        else:
            raise ValueError(view)
        manifest = None if view in ("raw","andes555") else base.digest(DEST/"test.json")
        base.write(DEST/f"calls_{view}.json",dict(freeze=base.digest(FREEZE),generation=manifest,rows=rows))
        print(view,len(rows),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        if sys.argv[1]=="freeze":
            freeze()
        elif sys.argv[1]=="check":
            check()
        elif sys.argv[1]=="predict":
            predict(sys.argv[2:] or VIEWS)
        else:
            raise ValueError(sys.argv[1])
