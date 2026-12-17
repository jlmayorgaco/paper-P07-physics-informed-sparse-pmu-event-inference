"""One independent follow-up after observing a timing error. No further selection."""
import sys
import io
import json
import zipfile
from hashlib import sha256
from cli.iekf_read import NoPlant
if __name__=="__main__":
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulation module loaded")
    sys.meta_path.insert(0,NoPlant())

from cli import motion_shift as first
from cli import motion_read
from models import duration_average as avg
from simulators.timing_shift import OUT,WORK,LOCK,DRAW,SEAL,BLOCKS,PAIRS
base,ROOT,np = first.base,first.ROOT,first.np
PRED,RESULT = OUT/"calls.json",OUT/"results.json"
ARMS = avg.METHODS
PANELS = dict(joint=156,challenge=72)


def source():
    files = [ROOT/p for p in ("cli/timing_shift.py","simulators/timing_shift.py",
                              "models/duration_average.py","cli/motion_read.py")]
    return {**first.source(),**{f.relative_to(ROOT).as_posix():base.digest(f)
             for f in files+[first.LOCK,first.PRED,first.RESULT]}}


def freeze():
    first.guard()
    if OUT.exists() or WORK.exists():
        raise ValueError("requires undrawn experiment")
    OUT.mkdir()
    base.write(LOCK,dict(source=source(),arms=ARMS,panels=PANELS,blocks=BLOCKS,pairs=PAIRS,
        rationale="Earlier joint reader scored 32/36 reclosures but failed its zero-extra target "
        "with one late call. Those records including the late case informed the follow-up. "
        "Keep previous failure on record. Single new draw, no repeated attempts.",
        change="Use all onset and duration scores conditional on the selected generator for new "
        "joint calls only. Exp((z/site_max-1)/0.04), normalize, round mean onset. Require 65% "
        "within eight reports of that mean and a shift of at most eight from the original joint "
        "time. No new sites, calls, fitted matrices, cut changes or baseline recalibration.",
        design="Repeat 12 full 7-class blocks as a regression check, plus the same 36-block "
        "challenge for post-reclosure BUS39 with switch-only controls. Two lines balanced. Twelve "
        "switch controls overlap. 168 new ANDES trajectories with prior joint perturbations. "
        "Isolated and masked BUS39 not separate targets of this timing test. No resampling.",
        criterion="Require zero unmatched calls on both panels, at least 30/36 exact post-line "
        "BUS39 cases, more than the previous stable-prefix path on this draw, and no fewer main "
        "exact diagnoses than path. Report cost versus joint, even if worse. Descriptive replication "
        "with unchanged one-to-one +/-8 match rule. No replacement of original primary comparison."))
    print(base.digest(LOCK))


def guard():
    assert base.read(LOCK)["source"]==source()
    seal = base.read(SEAL)
    assert seal["lock"]==base.digest(LOCK)==base.read(DRAW)["lock"]
    assert seal["draw"]==base.digest(DRAW)
    assert base.read(DRAW)["seed"]!=base.read(first.DRAW)["seed"]
    for k,v in PANELS.items():
        assert base.digest(OUT/(k+".zip"))==seal["arms"][k]["archive"]
        assert seal["arms"][k]["rows"]==v


def member(panel,name):
    with zipfile.ZipFile(OUT/(panel+".zip")) as z:
        value = z.read(name)
    assert sha256(value).hexdigest()==base.read(SEAL)["arms"][panel]["files"][name]
    return value


def data(panel):
    x = np.load(io.BytesIO(member(panel,"pmu.npy")),allow_pickle=False)
    assert x.shape==(PANELS[panel],720,8,5) and np.isfinite(x).all()
    return x


def predict(replay=False):
    guard()
    model = avg.Reader(motion_read.model())
    calls = {}
    for k in PANELS:
        calls[k] = [model.read(a,True) for a in data(k)]
        print(k,len(calls[k]),flush=True)
    doc = dict(lock=base.digest(LOCK),seal=base.digest(SEAL),calls=calls)
    if replay:
        assert base.read(PRED)==doc
    else:
        base.write(PRED,doc)


def grade():
    guard()
    doc = base.read(PRED)
    assert doc["lock"]==base.digest(LOCK) and doc["seal"]==base.digest(SEAL)
    metrics,challenge = {},{}
    for panel in PANELS:
        labels = json.loads(member(panel,"labels.json"))["rows"]
        for key in ARMS:
            rows = [dict(first.previous.ref.score_one(r["truth"],p[key],r["block"]),family=r["family"])
                    for r,p in zip(labels,doc["calls"][panel],strict=True)]
            if panel=="joint":
                m = metrics[key] = first.previous.old.totals(rows,BLOCKS)
                print(key,m["matched"],m["correct_class"],m["exact"],m["extra"],m["f1_observed"])
            else:
                target = [r["events"][-1] for r in rows if r["family"]=="line39"]
                assert len(target)==PAIRS and all(e["i"]==39 and e["code"]==3 for e in target)
                challenge[key] = dict(n=PAIRS,exact=sum(int(e["exact"]) for e in target),
                    hit=sum(bool(e["call"]) for e in target),extra=sum(len(r["extra"]) for r in rows),
                    switch_extra=sum(len(r["extra"]) for r in rows if r["family"]=="switch"),
                    lines=sum(int(r["events"][0]["exact"]) for r in rows))
                print(key,challenge[key])
    a = challenge["average"]
    passed = (a["extra"]==metrics["average"]["extra"]==0 and a["exact"]>=30 and
              a["exact"]>challenge["path"]["exact"] and metrics["average"]["exact"]>=metrics["path"]["exact"])
    result = dict(predictions=base.digest(PRED),metrics=metrics,challenge=challenge,passed=bool(passed))
    if not RESULT.exists():
        base.write(RESULT,result)
    assert base.read(RESULT)==result
    print("passed",passed)


if __name__=="__main__":
    with motion_read.parent.threadpool_limits(1):
        {"freeze":freeze,"predict":predict,"replay":lambda:predict(True),"grade":grade}[sys.argv[1]]()
