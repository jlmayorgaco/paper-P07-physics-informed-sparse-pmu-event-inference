"""Independently check paired availability, held-out provenance and the two historical errors."""
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from cli import heldout_line_trial as trial
from threadpoolctl import threadpool_limits
import numpy as np


def verify_masks():
    plan=trial.plant.read(trial.plant.PLAN)
    split_seeds={}
    counts={}
    for split in trial.plant.SIZES:
        data=dict(trial.plant.reports(split))
        rows=[r for r in plan["rows"] if r["split"]==split]
        split_seeds[split]={r["parent"]["native_seed"] for r in rows}
        assert len(split_seeds[split])==trial.plant.SIZES[split]
        lines={r["context"] for r in rows if r["context"]!="quiet"}
        assert lines==({trial.plant.TARGET} if split=="test" else set(trial.plant.TRAIN_LINES))
        assert len(data)==2*len(rows)
        n=0
        for r in rows:
            full,masked=data[r["id"]],data[r["masked"]]
            if full is None:
                assert masked is None
                continue
            assert masked is not None
            lost=np.zeros(full.shape[:2],dtype=bool)
            lost[r["gap"]:r["gap"]+r["width"],trial.method.PMUS.index(29)]=True
            assert (full[lost,4]==1).all() and (masked[lost,4]==0).all()
            np.testing.assert_array_equal(masked[~lost],full[~lost])
            n+=1
        counts[split]=dict(generated=n,scheduled=len(rows),views=2*n)
    assert len(set.union(*split_seeds.values()))==sum(trial.plant.SIZES.values())
    return counts


def historical(reader,limits):
    folder=ROOT/"reproducibility/seven_reclosure_20261211"
    index=trial.plant.read(folder/"generation.json")
    zip_path=folder/"observations.zip"
    assert index["archive"]==trial.plant.digest(zip_path)
    inferred={}
    with zipfile.ZipFile(zip_path) as z:
        for row in index["records"]:
            data=z.read(row["id"]+".npy")
            assert hashlib.sha256(data).hexdigest()==row["sha256"]
            y=np.load(io.BytesIO(data),allow_pickle=False)
            pred=reader.read(y)
            inferred[row["id"]]={a:trial.publish(v,limits[a][trial.view(y)]) for a,v in pred["arms"].items()}
    old=trial.plant.read(folder/"results.json")
    rows=[]
    for row in old["records"]:
        if row["arm"]!="forecast_blend":
            continue
        for event in row["events"]:
            if event["code"] in (3,6) and not event["exact"]:
                rows.append(dict(id=row["id"],family=row["family"],true_bus=event["i"],true_onset=event["onset"],
                    previous=event["call"],new=inferred[row["id"]]))
    assert len(rows)==2
    return rows


def run():
    trial.block_plant()
    reader=trial.check()
    limits=trial.thresholds()
    counts=verify_masks()
    assert trial.plant.read(trial.DEST/"results.json")==json.loads(json.dumps(trial.grade()))
    preserved=0
    ids={r["id"]:r for r in trial.plant.read(trial.DEST/"test_predictions.json")["rows"]}
    for rid,report in trial.plant.reports("test"):
        if report is None or trial.view(report)!="gap":
            continue
        copy=report.copy()
        fields=copy[:,:,:4]
        fields[copy[:,:,4]==0]=np.nan
        result=reader.read(copy)
        assert result["state"]==ids[rid]["state"]
        for a in trial.ARMS:
            assert trial.publish(result["arms"][a],limits[a]["gap"])==ids[rid]["arms"][a]
        preserved+=1
    return dict(results=trial.plant.digest(trial.DEST/"results.json"),cohorts=counts,
                masked_predictions_reproduced_with_nan=preserved,historical_errors=historical(reader,limits))


if __name__=="__main__":
    with threadpool_limits(limits=1):
        result=run()
        target=trial.DEST/"audit.json"
        if target.exists():
            assert result==trial.plant.read(target)
        else:
            trial.plant.write(target,result)
        print("Verified paired masks, independent cohorts, sealed predictions and historical replay.")
