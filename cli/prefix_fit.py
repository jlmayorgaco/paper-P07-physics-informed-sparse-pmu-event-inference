"""Use archived recovery records only. No new plant data needed to fit either reader."""
from itertools import chain
import json
import sys
import joblib
from sklearn.ensemble import ExtraTreesClassifier
from cli import plant_shift as old
from cli import paired_controls as pc
from cli.transfer_read import Reader
from models import prefix_recovery as model

base,np,ROOT = old.base,old.np,old.ROOT
OUT = ROOT/"reproducibility/prefix_shift"
ACTIVE,EXTRA,FIT = (OUT/n for n in ("recovery.npz","trees_plus.joblib","fit.json"))


def additions():
    raw = old.member("joint","pmu.npy")
    x = np.load(old.io.BytesIO(raw),allow_pickle=False)
    rows = json.loads(old.member("joint","labels.json"))["rows"]
    chosen = sorted((r["block"],r["family"],i) for i,r in enumerate(rows)
                    if r["block"]<16 and r["family"] in ("switch","load","fault"))
    assert len(chosen)==48
    for b,f,i in chosen:
        truth = rows[i]["truth"]
        assert len(truth)==1 and truth[0]["code"] in (1,2,4)
        yield x[i],truth


def forest(examples):
    # Reproduce the same sampling, features and random state as paired_controls.train.
    rng = np.random.default_rng(161206)
    samples,labels = [],[]
    for a,truth in chain(pc.development(False),examples):
        x = pc.windows(a)
        y = np.zeros(len(x),dtype=int)
        for e in truth:
            assert e.get("bus")!=36 and e.get("source")!="BUS36"
            y[abs(pc.CLOCK-e["onset"])<=5] = e["code"]
        neg = np.flatnonzero(y==0)
        hard = neg[np.argsort(abs(x[neg,5:9,:,4:]).max(axis=(1,2,3)))[-6:]]
        idx = np.unique(np.r_[hard,rng.choice(neg,18,replace=False),np.flatnonzero(y)])
        samples.append(x[idx])
        labels.append(y[idx])
    x,y = np.concatenate(samples),np.concatenate(labels)
    tree = ExtraTreesClassifier(n_estimators=500,random_state=151,n_jobs=5,
                                class_weight="balanced",max_features="sqrt")
    features = np.concatenate([pc.sw.features(part,pc.W) for part in np.array_split(x,24)])
    tree.fit(features,y)
    return tree,np.bincount(y).tolist()


def fit():
    old.check()
    if FIT.exists() or (OUT/"protocol.json").exists() or (OUT/"draw.json").exists():
        raise RuntimeError("locked study")
    OUT.mkdir(parents=True,exist_ok=True)
    examples = list(additions())
    cov,n = model.fit((a for a,_ in examples),Reader().old["cov"])
    tree,counts = forest(examples)
    np.savez_compressed(ACTIVE,active=cov)
    joblib.dump(tree,EXTRA,compress=2)
    base.write(FIT,dict(windows=n,added=len(examples),training_counts=counts,
        prior_panel=base.digest(old.OUT/"joint.zip"),cov=base.digest(ACTIVE),forest=base.digest(EXTRA),
        archives={p.parent.name:base.digest(p/"data_seal.json") for p in pc.ARCHIVES}))
    print(base.read(FIT))


if __name__=="__main__":
    with pc.threadpool_limits(limits=1,user_api="blas"):
        fit()
