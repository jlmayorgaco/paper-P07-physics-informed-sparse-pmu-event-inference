"""Secondary transfer of the sealed spectral primary to the first panel and the historical cohort."""
import io
from pathlib import Path
import sys
import zipfile

DEST=Path(__file__).resolve().parent
ROOT=DEST.parents[1]
sys.path.insert(0,str(ROOT))
from cli import spectral_torque_trial as experiment
import numpy as np


def run():
    experiment.checked()
    t=experiment.first
    t.forbid_plant()
    lock=experiment.read(experiment.FIT)
    primary=lock["primary"]
    with np.load(experiment.MODEL,allow_pickle=False) as f:
        weight=f[primary]; bias=float(f[primary+"_offset"])
    def predict(curve):
        x=experiment.spectral.representations(curve)[primary]
        odds=float(weight@x+bias)
        return dict(odds=odds,top1=35 if odds>=0 else 36,sites=t.location_set(odds,lock["thresholds"][primary]))
    v2_calls={r["id"]:r.get("v2",[]) for r in t.read(t.PRED)["records"]}
    predictions=[]
    for rid,report in t.records("test"):
        loc=predict(experiment.pair.window(report,experiment.pair.START)) if report is not None else None
        guarded=[]
        for c in v2_calls[rid]:
            eligible=c["code"]==3 and c["i"] in experiment.pair.BUSES and 300<=c["onset"]<=405
            guarded.append(dict(code=c["code"],onset=c["onset"],original=c["i"],
                                top1=loc["top1"] if eligible and loc else c["i"],
                                sites=loc["sites"] if eligible and loc else [c["i"]]))
        predictions.append(dict(id=rid,localizer=loc,guarded=guarded))
    truth={r["id"]:r for r in t.read(t.DESIGN)["records"] if r["split"]=="test"}
    scores=dict(conditional=0,conditional_single=0,conditional_wrong_single=0,v2=0,matched=0,
                guarded=0,guarded_single=0,guarded_wrong_single=0,guarded_covered=0)
    for row in predictions:
        meta=truth[row["id"]]; bus=meta["bus"]; loc=row["localizer"]
        row.update(bus=bus,block=meta["block"])
        if loc:
            scores["conditional"]+=int(loc["top1"]==bus)
            scores["conditional_single"]+=int(len(loc["sites"])==1)
            scores["conditional_wrong_single"]+=int(len(loc["sites"])==1 and bus not in loc["sites"])
        match=sorted((c for c in row["guarded"] if c["code"]==3 and abs(c["onset"]-meta["onset"])<=8),
                     key=lambda c:abs(c["onset"]-meta["onset"]))
        if match:
            c=match[0]; scores["matched"]+=1
            scores["v2"]+=int(c["original"]==bus); scores["guarded"]+=int(c["top1"]==bus)
            scores["guarded_single"]+=int(len(c["sites"])==1)
            scores["guarded_wrong_single"]+=int(len(c["sites"])==1 and bus not in c["sites"])
            scores["guarded_covered"]+=int(bus in c["sites"])
    # Reuse only IDs, V2 source and V2 clock from the documented historical transfer policy.
    history=t.read(t.DEST/"historical.json")
    archive=t.v2.DEST/"observations.zip"
    assert history["archive"]==t.digest(archive)
    with zipfile.ZipFile(archive) as f:
        historical_reports=dict(t.v2.atlas.observed(f))
    historical=[]
    for row in history["rows"]:
        bus=row["v2"]; onset=row["onset"]
        loc=dict(top1=bus,sites=[bus],status="kept V2")
        if bus in experiment.pair.BUSES:
            center=int(round((experiment.pair.CLOCKS[0]+experiment.pair.CLOCKS[-1])/2))
            start=onset+experiment.pair.START-center
            try:
                loc=predict(experiment.pair.window(historical_reports[row["id"]],start))
            except ValueError:
                loc=dict(top1=bus,sites=list(experiment.pair.BUSES),status="incomplete window")
        historical.append(dict(id=row["id"],**loc))
    for row,prior in zip(historical,history["rows"],strict=True):
        row["true_bus"]=prior["true_bus"]
    return dict(fit=t.digest(experiment.FIT),previous_predictions=t.digest(t.PRED),
                historical_source=t.digest(t.DEST/"historical.json"),scores=scores,
                rows=predictions,historical=historical)


if __name__=="__main__":
    experiment.write(DEST/"transfer.json",run())
