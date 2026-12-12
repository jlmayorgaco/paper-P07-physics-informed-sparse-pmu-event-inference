"""Post-hoc test of prefix-only score centering. No threshold or singleton refit."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from cli import modal_holdout as trial
from models import modal_torque as modal
import numpy as np
import zipfile
import io
from threadpoolctl import threadpool_limits


def features(report, cov):
    # One second before the search. A common rotation at any time is removed.
    y, mask = modal.bank.coordinates(report)
    prefix = slice(modal.bank.START-modal.PRE,modal.bank.START)
    valid = mask[prefix].all(axis=0)
    centered = y[prefix]-y[prefix].mean(axis=0)
    W = modal.precision(cov, valid)
    s, U = np.linalg.eigh(W)
    x = (centered @ (U*np.sqrt(np.maximum(s,0))) @ U.T).ravel()
    return x/max(np.linalg.norm(x),1e-12)


def center_probe():
    trial.replay.archive.base.block_plant()
    reader, _ = trial.check()
    cov = reader.model["cov"]
    with np.load(trial.BANK,allow_pickle=False) as data:
        residuals = data["residuals"]
    meta = trial.panel.metadata("cal")
    training = {}
    for rid,report in trial.panel.reports("cal"):
        t = meta[rid]
        if not t["bus"] or t["view"]=="gap":
            continue
        key = t["view"],t["block"]
        score = modal.read(report,reader,{},residuals)["learned_mixture"]["score"]
        training.setdefault(key,{})[t["bus"]] = (features(report,cov),score)
    sealed = trial.plant.read(trial.PRED)
    assert trial.plant.digest(trial.ARC)==trial.plant.read(trial.LEDGER)["archive"]
    scores = {r["id"]:r["arms"]["learned_mixture"]["score"] for r in sealed["rows"]}
    design = trial.plant.read(trial.LOCK)["rows"]
    summary = {}
    for view,field in (("full","id"),("absent","absent")):
        pairs = [training[view,i] for i in range(39)]
        X = np.stack([(p[35][0]+p[36][0])/2 for p in pairs])
        target = np.array([(p[35][1]+p[36][1])/2 for p in pairs])
        # Dual form of ridge regression, free intercept and unit penalty.
        mean = X.mean(axis=0)
        X = X-mean
        weights = X.T@np.linalg.solve(X@X.T+np.eye(len(pairs)),target-target.mean())
        graded = []
        with zipfile.ZipFile(trial.ARC) as z:
            for row in design:
                rid = row[field]
                if not row["bus"]:
                    continue
                obs = np.load(io.BytesIO(z.read(rid+".npy")),allow_pickle=False)
                estimate = float(target.mean()+(features(obs,cov)-mean)@weights)
                graded.append((row["bus"],scores[rid],estimate))
        def hits(offset):
            locations = [35 if score>=offset(est) else 36 for bus,score,est in graded]
            return {str(b):sum(loc==bus==b for loc,(bus,_,_) in zip(locations,graded,strict=True))
                    for b in (35,36)}
        summary[view] = dict(training_blocks=len(pairs),mean_center=float(target.mean()),
            uncorrected=hits(lambda _:0.),constant=hits(lambda _:target.mean()),prefix=hits(lambda x:x))
    return dict(predictions=trial.plant.digest(trial.PRED),scope="Exploratory after opening test labels. "
        "Fitted on previous calibration, hence not valid for calibrated publication. Rank only.",results=summary)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        out = center_probe()
    path = trial.DEST/"center_probe.json"
    if path.exists():
        assert trial.plant.read(path)==out
    else:
        trial.plant.write(path,out)
    print(out["results"])
