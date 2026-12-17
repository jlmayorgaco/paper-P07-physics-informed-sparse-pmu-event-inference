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
from simulators.trajectory_shift import BLOCKS,OUT,WORK,LOCK,DRAW,SEAL

base,ROOT,np = previous.base,previous.ROOT,previous.np
PRED,RESULT = OUT/"calls.json",OUT/"results.json"
MAP = ROOT/"reproducibility/trajectory_map/phase39.npy"
ARMS = ("path","AF","seven")
PANELS = {"joint":468,"challenge":108}


def source():
    new = [ROOT/p for p in ("cli/trajectory_shift.py","cli/trajectory_export.py","cli/split_read.py",
        "models/trajectory_rescue.py","models/native_state_model.py","simulators/trajectory_shift.py")]
    new += [previous.LOCK,previous.PRED,previous.RESULT,MAP]
    return {**previous.source(),**{p.relative_to(ROOT).as_posix():base.digest(p) for p in new}}


def freeze():
    previous.guard()
    if WORK.exists() or OUT.exists():
        raise ValueError("requires an undrawn panel")
    OUT.mkdir()
    base.write(LOCK,dict(source=source(),blocks=BLOCKS,arms=ARMS,panels=PANELS,
        plant=base.read(previous.LOCK)["plant"],
        development="Previous split and prefix draws examined, including six missed isolated BUS39 "
         "pulses. Nominal equilibrium map extended with a low-weight current phase at terminal 39. "
         "Prior parameters and cuts unchanged. No refit, no use of labels or companion records at inference.",
        method="path = AF plus a stable-prefix trajectory scan across all ten generators. 18 reports, "
         "90 future samples, 25..68 report duration. Use only channels live over that window, minimum five. "
         "Per-channel scales .005 degrees (.020 for 39), prefix ranges <8 scales, early excursion >=8 "
         "scales in first 25 reports, previous jump cutoff 10. Time factor exp(-k/48). Positive fit with "
         "relative residual <=0.125 and amplitude 0.04 to 0.20 pu. "
         "Do not override accepted physical events. Merge overlapping losses per code. "
         "seven removes only phase 39 from the new scan. AF is the unmodified predecessor.",
        design="Draw 36 independent operating blocks using the same seven-class design as split_shift. "
         "First panel 324 new TDS, 468 records, 504 events. Also test BUS39 alone, during loss of PMU39, "
         "and after reclosure in each block. Six alone rows overlap the main panel. Paired supplement "
         "requires 66 additional simulated histories and 36 derived loss overlays. Never pool panels. "
         "No redrawing or dropping blocks. Save decisions before scoring.",
        outcomes="Require zero time-unmatched path calls over BOTH panels, positive lower 95% paired "
         "whole-block interval for path minus AF joint F1 in the main panel (50000 resamples, seed "
         "161239, percentile, fixed fits), and more complete isolated BUS39 diagnoses than AF in the "
         "36 paired cases. Match within eight reports one-to-one, class and all sites. Other comparisons "
         "descriptive. Report all seven classes, losses, reclosures, and phase ablation separately."))
    print(base.digest(LOCK))


def guard():
    assert source()==base.read(LOCK)["source"]
    meta = base.read(SEAL)
    assert meta["lock"]==base.read(DRAW)["lock"]==base.digest(LOCK)
    assert meta["draw"]==base.digest(DRAW)
    assert base.read(DRAW)["seed"]!=base.read(previous.DRAW)["seed"]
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
    model = Reader(reader(),np.load(MAP,allow_pickle=False))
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
    contrast = previous.old.contrast(metrics["path"],metrics["AF"])
    contrast.pop("win")
    zero = metrics["path"]["extra"]+sum(m["extra"] for m in focus["path"].values())==0
    improved = focus["path"]["alone"]["exact"]>focus["AF"]["alone"]["exact"]
    result = dict(predictions=base.digest(PRED),metrics=metrics,challenge=focus,contrast=contrast,
                  zero_extras=zero,improved=improved,passed=bool(zero and improved and contrast["lo"]>0))
    print(contrast,"pass",result["passed"])
    if not RESULT.exists():
        base.write(RESULT,result)
    assert result==base.read(RESULT)


if __name__=="__main__":
    with previous.ref.threadpool_limits(1):
        {"freeze":freeze,"predict":predict,"replay":lambda:predict(True),"grade":grade}[sys.argv[1]]()
