"""Seal a retrospective estimator, then predict on anonymous new ANDES records."""
import os
os.environ["MKL_THREADING_LAYER"] = "SEQUENTIAL"
import sys
from importlib.metadata import version
import hashlib

import numpy as np
from threadpoolctl import threadpool_limits
from cli import seven_compare_ml as ml
from cli.seven_compare_data import DEST, ROOT, PLAN, base, code_hash, reports
from cli.iekf_read import NoPlant
from models import seven_contrast as contrast
from models import seven_windows as sw

ARMS = ("p07", "unregistered_time", "quiet_cov", *ml.ARMS)
LOCK = DEST/"freeze.json"
PRED = DEST/"predictions.json"
CODE = ["cli/seven_compare_data.py", "cli/seven_compare.py", "cli/seven_compare_ml.py",
        "models/seven_windows.py", "models/seven_contrast.py", "models/seven_neural.py",
        "models/physical_profile.py", "cli/seven_score.py",
        *base.read(PLAN)["code"]]
OLD = ROOT/"reproducibility/seven_reclosure_20261211"


def digest_bank(bank):
    h = hashlib.sha256()
    for name in sorted(bank):
        h.update(bank[name].tobytes())
    return h.hexdigest()


def banks():
    meta = {r["id"]:r for r in base.read(PLAN)["rows"] if r["split"]=="train"}
    rows = [(meta[i]["block"],meta[i]["family"],y,m,events)
            for i,y,m,events in ml.cohort("train")]
    return {name:contrast.fit(rows,ml.W,recovery=name=="p07") for name in ("p07","quiet_cov")}


def assets():
    path = [PLAN, *(DEST/f"{s}.{ext}" for s in ("train","cal") for ext in ("json","zip")),
            *(DEST/f"{a}.json" for a in ml.ARMS), DEST/"gnn.npz",DEST/"tnn.npz",
            *(OLD/k for k in ("predictions.json","observations.zip","protocol.json","generation.json"))]
    return dict(inputs={p.relative_to(ROOT).as_posix():base.digest(p) for p in path},
                software={k:version(k) for k in ("numpy","scipy","scikit-learn","torch","andes")},
                code=code_hash(CODE))


def arm_calls(arm,y,m,models):
    bank = models["quiet_cov" if arm=="quiet_cov" else "p07"]
    return contrast.infer(y,m,bank,refine=arm!="unregistered_time")


def freeze():
    models = banks()
    cal = ml.cohort("cal")
    choices = {}
    for arm in ARMS[:3]:
        rows = [(truth,arm_calls(arm,y,m,models)) for _,y,m,truth in cal]
        trials = []
        for threshold in (0.,10.,25.,50.,100.):
            pairs = [(ev, [dict(c,score=threshold) for c in contrast.decide(out,threshold)])
                     for ev,out in rows]
            trials.append(ml.calibrate(pairs,[threshold]))
        choices[arm] = max(trials,key=lambda r:r["rank"])
    choices.update({a:base.read(DEST/f"{a}.json") for a in ml.ARMS})
    print(choices)
    base.write(LOCK,dict(**assets(),thresholds=choices,arms=ARMS,
        fits={k:digest_bank(bank) for k,bank in models.items()},
        protocol=[
            "Known assets, new independent blocks. No event times, types, counts or reference twins in inference.",
            "Use all 12 new test blocks and retain all failures. Common raw phasors, mask and 36-report minimum gaps.",
            "Primary: number of correct time (one-to-one within 8 reports), class AND full asset incl. mixed PMU.",
            "Secondary: time, class, extras, quiet alarms, errors by class, exact F1, matched torque sets and control calls.",
            "Only call improvement over a baseline if primary count strictly increases with no additional extras.",
            "Paired block bootstrap differences, 10000 resamples; descriptive, not an independent event analysis.",
            "ML grid .02:.02:.98; P07 torque 0/10/25/50/100. Max time+class+exact-4*extras on cal, "
            "then fewer extras, more exact, higher threshold. NN checkpoints every 8 epochs through 32.",
            "Only the P07 arm is primary. Remove timing refinement or replace recovery bank by quiet-only covariance.",
            "Sensitivity: remove PMU29 throughout each same test file. Score electrical-only and quiet families, "
            "excluding gap_bias and mixed whose instrument labels could themselves become unobservable.",
            "Torque singletons when conditional model odds >=19. Grade first choice regardless of set size.",
            "Historical comparison only: replay the 32 earlier seven_reclosure records versus archived V2 and forecast_blend. "
            "Keep distinct from fresh test. No change to previous results."]))


def check():
    doc = base.read(LOCK)
    if any(doc[k]!=v for k,v in assets().items()):
        raise ValueError("freeze mismatch")
    return doc


def run(data,models,doc,learned):
    output = {rid:{} for rid in data}
    batch = []
    for rid,report in data.items():
        if report is None:
            continue
        y,m = sw.phasors(report)
        batch.append((rid,y,m))
        for arm in (ARMS[:3] if learned else ("p07",)):
            output[rid][arm] = contrast.decide(arm_calls(arm,y,m,models),
                                               doc["thresholds"][arm]["threshold"])
    if learned:
        x = ml.batch(batch)
        for arm,net in learned.items():
            probs = ml.probabilities(arm,net,x)
            for (rid,_,_),calls in zip(batch,ml.decoded(batch,probs),strict=True):
                output[rid][arm] = [c for c in calls if c["score"]>=doc["thresholds"][arm]["threshold"]]
    return output


def predict():
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator active in inference")
    sys.meta_path.insert(0,NoPlant())
    doc = check()
    models = banks()
    if doc["fits"]!={k:digest_bank(bank) for k,bank in models.items()}:
        raise ValueError("source bank changed")
    learned = {a:ml.restore(a) for a in ml.ARMS}
    data = dict(reports("test"))
    primary = run(data,models,doc,learned)
    for report in data.values():
        if report is not None:
            report[:,sw.PMUS.index(29),:] = 0.
    missing = run(data,models,doc,learned)
    from cli import seven_reclosure_trial as old
    historical = run(dict(old.reports()),models,doc,{})
    base.write(PRED,dict(freeze=base.digest(LOCK),generation=base.digest(DEST/"test.json"),
                         primary=primary,missing=missing,historical=historical))


if __name__=="__main__":
    with threadpool_limits(limits=1):
        {"freeze":freeze,"predict":predict,"check":check}[sys.argv[1]]()
