"""Recompute the public spectral scores and compare diagnostic centroid choices."""
from hashlib import sha256
import io
from pathlib import Path
import sys
import zipfile

DEST = Path(__file__).resolve().parent
ROOT = DEST.parents[1]
sys.path.insert(0,str(ROOT))
from cli import spectral_torque_trial as trial
from scipy.linalg import solve
from scipy.stats import binomtest
import numpy as np


def main():
    doc = trial.checked()
    trial.first.forbid_plant()
    lock = trial.read(trial.FIT)
    result = trial.read(DEST/"results.json")
    assert result["predictions"] == trial.digest(DEST/"test_predictions.json")
    assert lock["calibration"] == trial.digest(DEST/"cal_predictions.json")
    assert lock["training"] == trial.digest(trial.TRAIN)
    primary = lock["primary"]
    assert primary == "relative_power"
    earlier = trial.read(trial.plant.DESIGN)["records"]
    old_seeds = {r["parent"]["native_seed"] for r in earlier}
    new_seeds = {r["parent"]["native_seed"] for r in doc["rows"]}
    assert len(new_seeds)==35 and not old_seeds.intersection(new_seeds)
    for split, count in (("cal",19), ("test",16)):
        for block in range(count):
            a,b = sorted((r for r in doc["rows"] if r["split"]==split and r["block"]==block),
                         key=lambda r:r["bus"])
            assert (a["bus"],b["bus"])==(35,36)
            assert all(a[k]==b[k] for k in ("inertia","noise_rms","prior_line"))
            assert a["parent"]["native_seed"]==b["parent"]["native_seed"]
            ta,tb=a["parent"]["physical"][-1],b["parent"]["physical"][-1]
            assert all(ta[k]==tb[k] for k in ("onset","duration","strength"))
    # Compute the fixed selected 128-vector directly from Fourier magnitudes.
    def feature(curve):
        from scipy.signal import detrend, windows
        z = np.fft.rfft(detrend(curve,axis=0)*windows.tukey(len(curve),.25)[:,None],axis=0)
        pieces=[]
        for a,b in trial.spectral.BANDS:
            power=(abs(z[a:b])**2).mean(axis=0)/len(curve)
            pieces.append(np.log(.0001 + power/(1+power.sum())))
        return np.concatenate(pieces)
    labels={r["id"]:r for r in earlier}
    features=[]; buses=[]; splits=[]
    for part in ("train","cal"):
        for rid,pmu in trial.first.records(part):
            if pmu is not None:
                features.append(feature(trial.pair.window(pmu,trial.pair.START)))
                buses.append(labels[rid]["bus"]); splits.append(part)
    with np.load(trial.first.MODEL,allow_pickle=False) as model:
        physical=np.stack([np.mean([feature(trial.pair.insert(c,t-trial.pair.START))
                           for c in model["physics"][i,:,1] for t in (330,354,378)],axis=0) for i in range(2)])
    features,buses,splits=np.array(features),np.array(buses),np.array(splits)
    ridge=trial.read(trial.TRAIN)["validation"][primary]["ridge"]
    diagnostic={}
    for which in ("train","all"):
        use=(splits=="train") if which=="train" else np.ones(len(splits),bool)
        x,y=features[use],buses[use]
        centers=np.stack([x[y==b].mean(axis=0) for b in trial.pair.BUSES])
        count=np.array([sum(y==b) for b in trial.pair.BUSES])[:,None]
        residual=x-centers[(y==36).astype(int)]
        cov=residual.T@residual/(len(y)-2)
        cov+=ridge*cov.trace()/len(y)*np.eye(len(cov))
        for name,m in (("empirical",centers),("physical",physical),
                       ("hybrid",(count*centers+physical)/(count+1))):
            w=solve(cov,m[0]-m[1],assume_a="pos")
            diagnostic[which+"_"+name]=(w,-w@m.mean(axis=0))
    with np.load(trial.MODEL,allow_pickle=False) as saved:
        assert np.allclose(saved[primary],diagnostic["all_hybrid"][0])
    for split in ("cal","test"):
        receipt=trial.read(DEST/f"{split}_generation.json")
        preds=trial.read(DEST/f"{split}_predictions.json")
        assert preds["generation"]==trial.digest(DEST/f"{split}_generation.json")
        assert receipt["archive"]==trial.digest(DEST/f"{split}.zip")
        rows={r["id"]:r for r in doc["rows"] if r["split"]==split}
        out={r["id"]:r for r in preds["rows"]}
        assert set(rows)==set(out)
        scores={k:0 for k in diagnostic}
        single=wrong=covered=0
        deficits={}
        with zipfile.ZipFile(DEST/f"{split}.zip") as archive:
            for row in receipt["records"]:
                if "failure" in row:
                    deficits[rows[row["id"]]["block"]]=np.inf
                    continue
                rid=row["id"]; buf=archive.read(rid+".npy")
                assert row["sha256"]==sha256(buf).hexdigest()
                feature_vector=feature(trial.pair.window(np.load(io.BytesIO(buf),allow_pickle=False),trial.pair.START))
                bus=rows[rid]["bus"]
                for name,(w,bias) in diagnostic.items():
                    value=float(w@feature_vector+bias)
                    scores[name]+=int((value>=0)==(bus==35))
                    if name=="all_hybrid":
                        assert np.isclose(value,out[rid]["scores"][primary],atol=1e-7)
                        k=rows[rid]["block"]
                        deficits[k]=max(deficits.get(k,-np.inf),value*(-1 if bus==35 else 1))
                        if split=="test":
                            sites=trial.first.location_set(value,lock["thresholds"][primary])
                            assert sites==out[rid]["sites"][primary]
                            covered+=int(bus in sites); single+=int(len(sites)==1)
                            wrong+=int(len(sites)==1 and bus not in sites)
        if split=="cal":
            assert np.isclose(sorted(deficits.values())[17],lock["thresholds"][primary])
        else:
            stats=result["arms"][primary]
            assert (scores["all_hybrid"],covered,single,wrong)==(
                stats["correct"],stats["covered"],stats["single"],stats["wrong_single"])
            print("Diagnostic top-1 counts on the second test",scores)
    a=result["arms"][primary]["correct_by_block"]
    b=result["arms"]["haar"]["correct_by_block"]
    wins=sum(a[k]>b[k] for k in a); losses=sum(a[k]<b[k] for k in a)
    pvalue=binomtest(wins,wins+losses,.5).pvalue if wins+losses else 1.
    print("Paired blocks with more, equal and fewer correct calls",wins,len(a)-wins-losses,losses,
          "two-sided sign-test p",pvalue)


if __name__=="__main__":
    main()
