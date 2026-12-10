"""Audit normalized marginal evidences, OU covariance shards and prospective decisions."""
from pathlib import Path
import sys
import zipfile

import numpy as np
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import research_stochastic_tensor as study
from cli import research_site_atlas as atlas
from cli.iekf_trial import digest,read
from models.physical_profile import PhysicalProfile
from models.research_corotating_grid import CorotatingGrid
from models.stochastic_evidence import (conditional_model,generator_basis,location_set,
    tensor_posterior,DIMENSION,observation,log_likelihood)


def verify():
    doc=study.checked()
    dest=study.DEST
    fit=read(dest/"fit.json")
    assert fit["protocol"]==digest(dest/"protocol.json")
    atlas.blind_switch()
    grid=CorotatingGrid(atlas.CASE)
    packed=np.tril_indices(DIMENSION)
    priors=[]
    cells=[]
    with np.load(study.bank_source.DEST/"models.npz",allow_pickle=False) as source:
        profile=PhysicalProfile(grid,source)
        basis=generator_basis(grid)
        for shard in fit["shards"]:
            file=dest/shard["file"]
            assert digest(file)==shard["sha"]
            with np.load(file,allow_pickle=False) as bank:
                assert bank["means"].shape==(351,DIMENSION)
                assert np.isfinite(bank["means"]).all()
                priors.extend(bank["log_prior"])
                cells.extend(bank["cells"].tolist())
                cell=bank["cells"][45]
                mean,a,b=conditional_model(grid,profile,basis,int(cell[0]),cell[1],cell[2],int(cell[3]))
                np.testing.assert_allclose(mean,bank["means"][45],atol=1e-10)
                np.testing.assert_array_equal(a[packed].astype(np.float32),bank["gaussian"][45])
                np.testing.assert_array_equal(b[packed].astype(np.float32),bank["stochastic"][45])
                assert np.linalg.eigvalsh(b@b.T-a@a.T).min()>-1e-8
    np.testing.assert_allclose(np.exp(priors).sum(),1.,atol=1e-12)
    priors=np.array(priors)
    cells=np.array(cells)
    predictions={}
    for stage in ("calibration","test"):
        receipt=read(dest/(stage+"_generation.json"))
        assert receipt["protocol"]==digest(dest/"protocol.json")
        assert receipt["observations"]==digest(dest/(stage+".zip"))
        truth={r["id"]:r for r in doc["rows"] if r["stage"]==stage}
        assert set(truth)=={r["id"] for r in receipt["rows"]}
        for row in receipt["rows"]:
            if "failure" in row:
                continue
            meta=truth[row["id"]]
            assert len(row["realized"])==int(meta["bus"]>0)
            for event in row["realized"]:
                np.testing.assert_allclose([event["rf"],event["xf"],event["tc"]-event["tf"],event["bus"]],
                    [.01*meta["rscale"],.1*meta["xscale"],meta["duration"]/30,meta["bus"]],rtol=1e-10)
        pred=read(dest/(stage+"_predictions.json"))
        assert pred["fit"]==digest(dest/"fit.json") and pred["protocol"]==digest(dest/"protocol.json")
        assert pred["observations"]==receipt["observations"]
        np.testing.assert_array_equal(pred["cells"],cells)
        np.testing.assert_allclose(pred["log_prior"],priors)
        index={r["id"]:r for r in pred["rows"]}
        assert set(index)==set(truth) and len(index)==len(pred["rows"])
        predictions[stage]=index
        with zipfile.ZipFile(dest/(stage+".zip")) as archive:
            archived=dict(atlas.observed(archive))
            assert set(archived)==set(truth)
        for row in pred["rows"]:
            for method in ("gaussian","stochastic"):
                if method not in row:
                    continue
                posterior,evidence=tensor_posterior(np.array(row[method+"_log_likelihood"]),priors)
                np.testing.assert_allclose(posterior,row[method+"_tensor"],atol=1e-13)
                np.testing.assert_allclose(evidence,row[method+"_log_evidence"],atol=1e-10)
                marginal=np.array([posterior[cells[:,0]==b].sum() for b in range(1,40)])
                np.testing.assert_allclose(marginal,row[method],atol=1e-12)
                np.testing.assert_allclose(marginal.sum(),1.,atol=1e-10)
        # Replay one real observation against all cells of one covariance shard.
        rid=next(r["id"] for r in pred["rows"] if "stochastic" in r)
        z=observation(archived[rid],index[rid]["start"])
        with np.load(dest/fit["shards"][0]["file"],allow_pickle=False) as bank:
            factor=np.zeros((351,DIMENSION,DIMENSION))
            factor[:,packed[0],packed[1]]=bank["stochastic"]
            actual=log_likelihood(bank["means"],factor,z)
            np.testing.assert_allclose(actual,index[rid]["stochastic_log_likelihood"][:351],atol=1e-9)
    cal=read(dest/"calibration.json")
    assert cal["fit"]==digest(dest/"fit.json")
    assert cal["predictions"]==digest(dest/"calibration_predictions.json")
    for method in ("profile","gaussian","stochastic"):
        scores=np.zeros(19)
        for meta in doc["rows"]:
            if meta["stage"]!="calibration" or not meta["bus"]:
                continue
            row=predictions["calibration"][meta["id"]]
            score=np.inf
            if method in row:
                value=row[method][meta["bus"]-1]
                score=value-min(row[method]) if method=="profile" else -np.log(max(value,1e-300))
            scores[meta["block"]]=max(scores[meta["block"]],score)
        actual=cal["thresholds"][method]
        np.testing.assert_allclose(scores,[np.inf if s is None else s for s in actual["scores"]])
        assert sorted(scores)[17]==(np.inf if actual["q"] is None else actual["q"])
    results=read(dest/"results.json")
    assert results["predictions"]==digest(dest/"test_predictions.json")
    assert results["calibration"]==digest(dest/"calibration.json")
    for saved in results["records"]:
        row=predictions["test"][saved["id"]]
        method="stochastic" if saved["method"]=="stochastic_groups" else saved["method"]
        sites=[]
        if method in row:
            q=cal["thresholds"][method]["q"]
            if method=="profile":
                values=np.array(row[method])
                sites=(np.flatnonzero(values-values.min()<=(np.inf if q is None else q))+1).tolist()
                if row["numerical_failure"]:
                    sites=list(range(1,40))
            else:
                sites=location_set(np.array(row[method]),q)
                if saved["method"]=="stochastic_groups":
                    sites=sorted({b for i in sites for b in row["groups"][i-1]})
        elif row.get(method+"_failure"):
            sites=list(range(1,40))
        assert sites==saved["sites"]
    print("Verified physical OU factors, native interventions, all tensors/evidences, calibration thresholds and location decisions.")


if __name__=="__main__":
    with threadpool_limits(limits=1):
        verify()
