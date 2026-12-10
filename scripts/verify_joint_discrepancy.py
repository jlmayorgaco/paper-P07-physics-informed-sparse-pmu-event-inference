"""Independently audit receipts, harmonic equations, tensor scores and calibration rank."""
import json
from pathlib import Path
import sys
import zipfile

import numpy as np
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import research_joint_discrepancy as study
from cli import research_site_atlas as atlas
from cli.iekf_trial import digest, read
from models.research_corotating_grid import CorotatingGrid


def verify():
    doc = study.checked()
    path = study.DEST
    fit = read(path/"fit.json")
    calibration = read(path/"calibration.json")
    assert fit["protocol"] == digest(path/"protocol.json")
    assert doc["supersedes"]["protocol"] == digest(path/"protocol_v1.json")
    assert doc["training_receipt"] == digest(path/"train_generation.json")
    assert fit["model"] == calibration["model"] == digest(path/"models.npz")
    for stage in ("train","calibration","test"):
        receipt = read(path/(stage+"_generation.json"))
        assert receipt["archive"] == digest(path/(stage+".zip"))
        truth = {r["id"]:r for r in doc["records"] if r["stage"]==stage}
        assert set(truth)=={r["id"] for r in receipt["records"]}
        for row in receipt["records"]:
            if "failure" in row:
                continue
            meta = truth[row["id"]]
            assert len(row["realized"])==int(meta["bus"]>0)
            for r in row["realized"]:
                np.testing.assert_allclose([r["rf"],r["xf"],r["tc"]-r["tf"],r["bus"]],
                    [.01*meta["scale"],.1*meta["scale"],meta["duration"]/30,meta["bus"]],rtol=1e-10)
    switch = atlas.blind_switch()
    grid = CorotatingGrid(atlas.CASE)
    with np.load(path/"models.npz",allow_pickle=False) as bank:
        correction = (bank["joint"]-bank["physics"]).reshape(351,-1)
        w = .5*(abs(grid.y)+abs(grid.y.T))
        np.fill_diagonal(w,0.)
        le = np.diag(w.sum(axis=1))-w
        le /= np.diag(le).mean()
        p = np.array([[1.,-1.,0.],[-1.,2.,-1.],[0.,-1.,1.]])
        lap = np.kron(le,np.eye(9))+np.kron(np.eye(39),np.kron(p,np.eye(3))+np.kron(np.eye(3),p))
        unknown = np.setdiff1d(np.arange(351),fit["anchors"])
        np.testing.assert_allclose((lap@correction)[unknown],0.,atol=1e-9)
        training = {r["id"]:r for r in doc["records"] if r["stage"]=="train"}
        with zipfile.ZipFile(path/"train.zip") as archive:
            count = 0
            for rid, report in atlas.observed(archive):
                if report is None:
                    assert rid in fit["missing_training_ids"]
                    continue
                meta = training[rid]
                call = switch.read(report)
                condition = list(map(tuple,bank["conditions"])).index((meta["scale"],meta["duration"]))
                index = (meta["bus"]-1)*9+condition
                z = study.features(report,call["start"],call["end"])
                np.testing.assert_allclose(bank["joint"][meta["bus"]-1,condition],z,atol=1e-9)
                assert index in fit["anchors"]
                count += 1
            assert count==len(fit["anchors"])==69
        for stage in ("calibration","test"):
            pred = read(path/(stage+"_predictions.json"))
            assert pred["model"]==fit["model"]
            assert pred["observations"]==digest(path/(stage+".zip"))
            index = {r["id"]:r for r in pred["rows"]}
            with zipfile.ZipFile(path/(stage+".zip")) as archive:
                for rid, report in atlas.observed(archive):
                    row = index[rid]
                    if report is None:
                        assert "failure" in row
                        continue
                    call = switch.read(report)
                    assert call["detected"]==row["detected"]
                    if not call["detected"]:
                        continue
                    z = study.features(report,call["start"],call["end"])
                    for method in ("joint","physics"):
                        delta = bank[method]-z
                        loss = (delta[:,:,:96]**2).mean(axis=2)+(delta[:,:,96:]**2).mean(axis=2)
                        loss += .01*(bank["conditions"][:,1]-(call["end"]-call["start"]))**2
                        np.testing.assert_allclose(loss,row[method+"_tensor"],rtol=1e-12,atol=1e-12)
                        np.testing.assert_allclose(loss.min(axis=1),row[method],rtol=1e-12,atol=1e-12)
        cal = {r["id"]:r for r in read(path/"calibration_predictions.json")["rows"]}
        for method in ("joint","physics"):
            scores = np.zeros(19)
            for r in doc["records"]:
                if r["stage"]=="calibration" and r["bus"]:
                    loss = np.array(cal[r["id"]][method])
                    scores[r["block"]] = max(scores[r["block"]],loss[r["bus"]-1]-loss.min())
            np.testing.assert_allclose(scores,calibration["methods"][method]["block_scores"])
            assert sorted(scores)[17]==calibration["methods"][method]["q"]
    print("Verified all native interventions, archived arrays, harmonic equations, test/calibration tensors and frozen quantiles.")


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        verify()
