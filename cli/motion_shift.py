"""Freeze inputs, read PMUs in isolation, seal calls, then compare to the scheduled events."""
import hashlib
import io
import json
import sys
import zipfile
from cli.iekf_read import NoPlant

if __name__=="__main__":
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulation module loaded")
    sys.meta_path.insert(0,NoPlant())

from cli import split_shift as previous
from cli.split_read import reader
from models.trajectory_rescue import Reader
from cli import trajectory_shift as prior
from cli import motion_fit
from models import joint_motion as jm
from simulators.motion_shift import BLOCKS,OUT,WORK,LOCK,DRAW,SEAL

base,ROOT,np = previous.base,previous.ROOT,previous.np
PRED,RESULT = OUT/"calls.json",OUT/"results.json"
MAP = ROOT/"reproducibility/trajectory_map/phase39.npy"
ARMS = jm.METHODS
PANELS = {"joint":468,"challenge":108}


def source():
    new = [ROOT/p for p in ("cli/motion_shift.py","cli/motion_fit.py","cli/trajectory_read.py",
                           "models/joint_motion.py","simulators/motion_shift.py")]
    new += [prior.LOCK,prior.PRED,prior.RESULT,OUT/"recovery.npy",*motion_fit.INPUTS]
    return {**prior.source(),**{p.relative_to(ROOT).as_posix():base.digest(p) for p in new}}


def freeze():
    prior.guard()
    if WORK.exists() or DRAW.exists() or SEAL.exists():
        raise ValueError("undrawn trial required")
    base.write(LOCK,dict(source=source(),blocks=BLOCKS,arms=ARMS,panels=PANELS,
        plant=base.read(previous.LOCK)["plant"],
        development="Fit K on 84 switch-only histories from plant, prefix and split joint panels. "
         "Trajectory panel inspected to choose regularization, timing and admission. Prior issues and "
         "all calibration decisions precede this new draw. No test labels or companions in inference.",
        method="Retain trajectory calls. For an unclaimed interval after a detected line event, locate "
         "the greatest phase step 18..74 reports later, advance three reports. Common 180-report "
         "window. Joint Gaussian recovery K and mechanical pulse with correlated model error R. "
         "Profile 10 sites, 74 starts, 44 durations. Codes and cutoffs are fixed in joint_motion.py. "
         "peak omits time pooling and its concentration gate. smooth drops K with R unchanged. "
         "Only joint is primary. Neither comparator recalibrated. No generator-specific decision.",
        design="Independent draw of the same two-panel design as trajectory_shift including both "
         "previously examined lines. 36 blocks, 390 fresh ANDES runs. No redraw or discarded blocks. "
         "Score 504 events across 468 main records separately from 108 paired challenge records, "
         "including six overlapping isolated pulses. Seal all predictions before labels are scored.",
        outcomes="Require zero time-unmatched joint calls across both panels, positive lower 95% "
         "percentile bound on joint F1 gain over path in primary seven-class panel (50000 paired "
         "whole-block resamples, seed 161239, fixed fit) AND more complete BUS39 diagnoses following "
         "reclosure in the paired challenge versus path. Count nearest one-to-one +/-8 reports, "
         "class and all assets. Report all arms and cases. Secondary contrasts descriptive."))
    print(base.digest(LOCK))


def guard():
    assert source()==base.read(LOCK)["source"]
    meta = base.read(SEAL)
    assert meta["lock"]==base.read(DRAW)["lock"]==base.digest(LOCK)
    assert meta["draw"]==base.digest(DRAW)
    assert base.read(DRAW)["seed"]!=base.read(prior.DRAW)["seed"]
    for panel,n in PANELS.items():
        arm = meta["arms"][panel]
        assert arm["rows"]==n and base.digest(OUT/(panel+".zip"))==arm["archive"]


def member(panel,file):
    with zipfile.ZipFile(OUT/(panel+".zip")) as z:
        raw = z.read(file)
    assert hashlib.sha256(raw).hexdigest()==base.read(SEAL)["arms"][panel]["files"][file]
    return raw


def data(panel):
    a = np.load(io.BytesIO(member(panel,"pmu.npy")),allow_pickle=False)
    assert a.shape==(PANELS[panel],720,8,5) and np.isfinite(a).all()
    return a


def predict(replay=False):
    guard()
    phase = np.load(MAP,allow_pickle=False)
    model = jm.Reader(Reader(reader(),phase),phase,np.load(OUT/"recovery.npy",allow_pickle=False))
    calls = {}
    for panel in PANELS:
        calls[panel] = []
        for i,a in enumerate(data(panel),1):
            calls[panel].append(model.read(a,True))
            if i%36==0:
                print(panel,i,flush=True)
    doc = dict(seal=base.digest(SEAL),lock=base.digest(LOCK),calls=calls)
    if replay:
        assert base.read(PRED)==doc
    else:
        base.write(PRED,doc)


def grade():
    guard()
    doc = base.read(PRED)
    assert doc["seal"]==base.digest(SEAL) and doc["lock"]==base.digest(LOCK)
    metrics,focus = {},{}
    for panel in PANELS:
        labels = json.loads(member(panel,"labels.json"))["rows"]
        for key in ARMS:
            rows = [dict(previous.ref.score_one(r["truth"],p[key],r["block"]),
                         family=r.get("family_id",r["family"]))
                    for r,p in zip(labels,doc["calls"][panel],strict=True)]
            if panel=="joint":
                m = metrics[key] = previous.old.totals(rows,BLOCKS)
                print(key,m["matched"],m["correct_class"],m["exact"],m["extra"],m["f1_observed"])
                continue
            focus[key] = {}
            for family in ("alone","loss39","after_line"):
                paired = sorted([r for r in rows if r["family"]==family],key=lambda r:r["block"])
                assert [r["block"] for r in paired]==list(range(BLOCKS))
                target = [r["events"][-1] for r in paired]
                assert all(e["i"]==39 and e["code"] in (3,6) for e in target)
                item = dict(n=len(target),hit=sum(bool(e["call"]) for e in target),
                            correct=sum(e["code"]==e["call"].get("code") for e in target),
                            exact=sum(int(e["exact"]) for e in target),
                            extra=sum(len(r["extra"]) for r in paired))
                focus[key][family] = item
                print(key,family,item)
    contrast = previous.old.contrast(metrics["joint"],metrics["path"])
    contrast.pop("win")
    zero = metrics["joint"]["extra"]+sum(m["extra"] for m in focus["joint"].values())==0
    improved = focus["joint"]["after_line"]["exact"]>focus["path"]["after_line"]["exact"]
    result = dict(predictions=base.digest(PRED),metrics=metrics,challenge=focus,contrast=contrast,
                  zero_extras=zero,improved=improved,passed=bool(zero and improved and contrast["lo"]>0))
    print(contrast,"pass",result["passed"])
    if not RESULT.exists():
        base.write(RESULT,result)
    assert result==base.read(RESULT)


if __name__=="__main__":
    with previous.ref.threadpool_limits(1):
        {"freeze":freeze,"predict":predict,"replay":lambda:predict(True),"grade":grade}[sys.argv[1]]()
