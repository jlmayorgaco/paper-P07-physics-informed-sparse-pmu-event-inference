"""Audit the prospective physical profile, numerical descent and location sets."""
from pathlib import Path
import sys
import zipfile

import numpy as np
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import research_physical_profile as study
from cli import research_site_atlas as atlas
from cli.iekf_trial import digest,read
from models.physical_profile import PhysicalProfile,observed
from models.research_corotating_grid import CorotatingGrid


def verify():
    doc=study.checked()
    dest=study.DEST
    predictions={}
    for stage in ("calibration","test"):
        receipt=read(dest/(stage+"_generation.json"))
        assert receipt["protocol"]==digest(dest/"protocol.json")
        assert receipt["observations"]==digest(dest/(stage+".zip"))
        meta={r["id"]:r for r in doc["rows"] if r["stage"]==stage}
        assert set(meta)=={r["id"] for r in receipt["rows"]}
        for row in receipt["rows"]:
            if "failure" in row:
                continue
            truth=meta[row["id"]]
            assert len(row["realized"])==int(truth["bus"]>0)
            for event in row["realized"]:
                np.testing.assert_allclose([event["rf"],event["xf"],event["tc"]-event["tf"],event["bus"]],
                    [.01*truth["rscale"],.1*truth["xscale"],truth["duration"]/30,truth["bus"]],rtol=1e-10)
        pred=read(dest/(stage+"_predictions.json"))
        assert pred["protocol"]==digest(dest/"protocol.json")
        assert pred["model"]==doc["model"] and pred["observations"]==receipt["observations"]
        index={r["id"]:r for r in pred["rows"]}
        assert set(index)==set(meta) and len(index)==len(pred["rows"])
        predictions[stage]=index
        with zipfile.ZipFile(dest/(stage+".zip")) as archive:
            archived=list(atlas.observed(archive))
            assert len(archived)==len(meta)
        rid,report=next((rid,y) for rid,y in archived if y is not None and "fits" in index[rid])
        stored=index[rid]
        with np.load(study.previous.DEST/"models.npz",allow_pickle=False) as bank:
            reader=PhysicalProfile(CorotatingGrid(atlas.CASE),bank)
            z=observed(report,stored["start"],stored["end"])
            duration=stored["end"]-stored["start"]
            for bus in (1,6,31):
                fit=stored["fits"][bus-1]
                theta=np.array(fit["parameters"])
                value=reader.trajectory(bus,fit["duration"],theta,False)[0]
                cost=reader.objective((value-z)/reader.phase_scale,theta)+.01*(fit["duration"]-duration)**2
                np.testing.assert_allclose(cost,fit["cost"],atol=1e-9)
        for row in pred["rows"]:
            if "fits" not in row:
                continue
            assert len(row["fits"])==39
            for fit in row["fits"]:
                if "failure" in fit:
                    continue
                assert np.isfinite(fit["cost"])
                assert np.all(np.diff(fit["costs"])<=1e-9)
                assert fit["cost"]<=fit["costs"][-1]+1e-9
                assert np.all(np.array(fit["parameters"][:2])>=np.log(.4)-1e-12)
                assert np.all(np.array(fit["parameters"][:2])<=np.log(2.5)+1e-12)
            for i,group in enumerate(row["groups"]):
                assert i+1 in group
                assert all(row["groups"][j-1]==group for j in group)
    calibration=read(dest/"calibration.json")
    assert calibration["predictions"]==digest(dest/"calibration_predictions.json")
    for method in ("prior","profile"):
        scores=np.zeros(19)
        for truth in doc["rows"]:
            if truth["stage"]!="calibration" or not truth["bus"]:
                continue
            row=predictions["calibration"][truth["id"]]
            score=np.inf if method not in row else row[method][truth["bus"]-1]-min(row[method])
            scores[truth["block"]]=max(scores[truth["block"]],score)
        actual=calibration["thresholds"][method]
        saved=np.array([np.inf if v is None else v for v in actual["scores"]])
        np.testing.assert_allclose(scores,saved)
        assert sorted(scores)[17]==(np.inf if actual["q"] is None else actual["q"])
    result=read(dest/"results.json")
    assert result["predictions"]==digest(dest/"test_predictions.json")
    assert result["calibration"]==digest(dest/"calibration.json")
    for row in result["records"]:
        pred=predictions["test"][row["id"]]
        source="profile" if row["method"]=="profile_groups" else row["method"]
        sites=[]
        if source in pred:
            q=calibration["thresholds"][source]["q"]
            costs=np.array(pred[source])
            sites=(np.flatnonzero(costs-costs.min()<=(np.inf if q is None else q))+1).tolist()
            if source=="profile" and pred["numerical_failure"]:
                sites=list(range(1,40))
            if row["method"]=="profile_groups":
                sites=sorted({j for i in sites for j in pred["groups"][i-1]})
        assert sites==row["sites"]
    print("Verified native R/X/duration, all archive hashes, numerical descent, parameter bounds, calibration ranks and every location set.")


if __name__=="__main__":
    with threadpool_limits(limits=1):
        verify()
