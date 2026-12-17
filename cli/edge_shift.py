"""Single fresh seven-class study of joint endpoints with one untrained line."""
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
from cli import motion_read, edge_read, timing_shift as prior
from models import torque_endpoints as model
from simulators.edge_shift import HELD,OUT,WORK,LOCK,DRAW,SEAL,BLOCKS,PAIRS
base,ROOT,np = first.base,first.ROOT,first.np
PRED,RESULT = OUT/"calls.json",OUT/"results.json"
ARMS = model.METHODS
PANELS = dict(joint=468,challenge=72)


def source():
    files = [ROOT/p for p in ("cli/edge_shift.py","cli/edge_read.py","simulators/edge_shift.py",
             "models/torque_endpoints.py","models/iekf_grid.py","models/iekf_reader.py",
             "models/seven_contrast.py","models/seven_windows.py","models/physical_profile.py",
             "cli/iekf_read.py","reproducibility/iekf/grid.json","reproducibility/boundary_20261216/test.zip")]
    return {**prior.source(),**{f.relative_to(ROOT).as_posix():base.digest(f)
             for f in files+[prior.LOCK,prior.PRED,prior.RESULT]}}


def exclusion():
    bank = motion_read.model().previous.engine.reader.old
    lines = sorted("LINE%d-%d"%(i,j) for c,i,j in bank["step_keys"] if c==2)
    assert HELD not in lines
    checked = {}
    inputs = base.read(ROOT/"reproducibility/boundary_20261216/protocol.json")["inputs"]["code_data"]
    for name in ("andes7_comparison","torque_recovery"):
        key = "output/"+name+"/blind/design.json"
        assert base.digest(ROOT/key)==inputs[key]
        checked[key] = base.read(ROOT/key)
    for archive in [*first.motion_fit.INPUTS,first.prior.OUT/"joint.zip",
                    first.OUT/"joint.zip",first.OUT/"challenge.zip",
                    prior.OUT/"joint.zip",prior.OUT/"challenge.zip"]:
        with zipfile.ZipFile(archive) as z:
            checked[archive.relative_to(ROOT).as_posix()] = json.loads(z.read("labels.json"))["rows"]
    audit = {}
    for key,rows in checked.items():
        observed = sorted(set("LINE%d-%d"%tuple(sorted((e["a"],e["b"])))
                       for r in rows for e in r["truth"] if e["code"]==2))
        assert observed and HELD not in observed
        audit[key] = dict(sha256=base.digest(ROOT/key),lines=observed)
    return dict(held=HELD,learned=lines,archives=audit)


def freeze():
    prior.guard()
    if OUT.exists() or WORK.exists():
        raise ValueError("requires unused study directory")
    sources,checked = source(),exclusion()
    OUT.mkdir()
    base.write(LOCK,dict(source=sources,arms=ARMS,panels=PANELS,blocks=BLOCKS,pairs=PAIRS,
        exclusion=checked,
        design="36 new operating conditions. Full 7 classes, 468 records, 504 events. All 108 "
        "line openings on LINE8-9, excluded from fitting, development and calibration. Additional "
        "36 line + BUS39 pulses paired with the 36 switch-only controls. 360 new ANDES runs. "
        "No replacements. Previous plant shifts, control and load distributions, masks and noise. "
        "No test records or labels available to set rules. Independent random seed after freeze.",
        method="All readers get the same analytical AC switch signatures for the absent branches. "
        "No supplied line, times or sites. Previous frozen detectors and 84-control moment. "
        "Pool joint profiles at K and 0.1K equally, temperature .04 and amplitude scale .025 "
        "around .10 pu. Maximize mass for same site and both endpoints within +/-8. Keep peak "
        ">=10.5, timing mass >=.65 and amplitude [.055,.15]. Refit existing single post-line "
        "torque only within 8 reports. Unrefined earlier calls get no end credit. 22..95 start, "
        "25..68 duration, 10 machines. Tune on earlier control and pulse panels only. The controls "
        "are path, joint and average with identical expanded line catalogues.",
        criterion="Primary endpoints only. Require zero unmatched calls on each panel, at least "
        "30/36 exact BUS39 with BOTH endpoints, and main exact count >= path. Report all seven "
        "classes, same one-to-one +/-8 report match as before and independent end score for "
        "every scheduled post-line torque including misses. No timing tolerance adjustment or "
        "selection between methods. Descriptive counts, no pooling overlapping controls."))
    print(base.digest(LOCK),checked["learned"])


def guard():
    assert base.read(LOCK)["source"]==source()
    seal = base.read(SEAL)
    assert seal["lock"]==base.digest(LOCK)==base.read(DRAW)["lock"]
    assert seal["draw"]==base.digest(DRAW)
    assert base.read(DRAW)["seed"] not in {base.read(p.DRAW)["seed"] for p in (prior,first)}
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
    reader = edge_read.model()
    calls = {}
    for k in PANELS:
        calls[k] = [reader.read(a,True) for a in data(k)]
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
    metrics,challenge,edges = {},{},{}
    for panel in PANELS:
        labels = json.loads(member(panel,"labels.json"))["rows"]
        edge_rows = []
        for r,p in zip(labels,doc["calls"][panel],strict=True):
            if r["family"] not in ("line35","line36","line39"):
                continue
            target = r["truth"][-1]
            event = first.previous.ref.score_one(r["truth"],p["endpoints"],r["block"])["events"][-1]
            call = event["call"] or {}
            edge_rows.append(dict(block=r["block"],family=r["family"],exact=bool(event["exact"]),
                both=bool(event["exact"] and "end" in call and abs(call["end"]-target["end"])<=8)))
        edges[panel] = {k:sum(int(r[k]) for r in edge_rows) for k in ("exact","both")}
        edges[panel]["n"] = len(edge_rows)
        print(panel,edges[panel])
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
    a = challenge["endpoints"]
    assert edges["challenge"]["exact"]==a["exact"]
    passed = (a["extra"]==metrics["endpoints"]["extra"]==0 and edges["challenge"]["both"]>=30
              and metrics["endpoints"]["exact"]>=metrics["path"]["exact"])
    result = dict(predictions=base.digest(PRED),metrics=metrics,challenge=challenge,edges=edges,
                  passed=bool(passed))
    if not RESULT.exists():
        base.write(RESULT,result)
    assert base.read(RESULT)==result
    print("passed",passed)


if __name__=="__main__":
    with motion_read.parent.threadpool_limits(1):
        {"freeze":freeze,"predict":predict,"replay":lambda:predict(True),"grade":grade}[sys.argv[1]]()
