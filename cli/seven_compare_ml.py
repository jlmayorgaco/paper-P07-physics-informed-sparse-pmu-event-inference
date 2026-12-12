"""Train and calibrate baselines on complete records. Never fit on the test split."""
import os
os.environ["MKL_THREADING_LAYER"] = "SEQUENTIAL"
import sys
import hashlib
import numpy as np

from cli.seven_compare_data import DEST, PLAN, base, reports, seven
from models import seven_windows as sw

W = sw.graph(base.read(seven.old.GRID))
ARMS = ("trees", "gnn", "tnn")


def cohort(split):
    if split not in ("train", "cal"):
        raise ValueError("training and calibration only")
    expected = {r["id"]: r["parent"]["truth"] for r in base.read(PLAN)["rows"] if r["split"]==split}
    return [(rid, *sw.phasors(report), expected[rid]) for rid,report in reports(split) if report is not None]


def batch(data):
    return np.concatenate([sw.windows(y,m) for _,y,m in data])


def training(data):
    x = batch([row[:3] for row in data])
    y = np.concatenate([sw.labels(row[3]) for row in data])
    return x, y


def calibrate(records, grid):
    best = None
    for threshold in grid:
        n = hit = correct = exact = extra = 0
        for truth, calls in records:
            ev, fp = base.score(truth,[c for c in calls if c["score"]>=threshold])
            n += len(ev)
            hit += sum(bool(e["call"]) for e in ev)
            correct += sum(e["code"]==e["call"].get("code") for e in ev)
            exact += sum(e["exact"] for e in ev)
            extra += len(fp)
        rank = [exact+correct+hit-4*extra, -extra, exact, float(threshold)]
        if best is None or rank>best["rank"]:
            best = dict(rank=rank, threshold=float(threshold), scheduled=n, hit=hit,
                        correct=correct, exact=exact, extra=extra)
    return best


def fit_trees(x,y):
    from sklearn.ensemble import ExtraTreesClassifier
    idx = np.where(y!=0)[0]
    neg = np.random.default_rng(929).permutation(np.where(y==0)[0])[:6*len(idx)]
    keep = np.r_[idx,neg]
    forest = ExtraTreesClassifier(n_estimators=400, max_features="sqrt", class_weight="balanced",
                                  n_jobs=5, random_state=423)
    forest.fit(sw.features(x[keep], W), y[keep])
    if not np.array_equal(forest.classes_, np.arange(len(sw.ASSETS))):
        raise ValueError("missing training labels")
    return forest


def tree_digest(forest):
    h = hashlib.sha256()
    for estimator in forest.estimators_:
        tree = estimator.tree_
        for arr in (tree.feature,tree.threshold,tree.children_left,tree.children_right,tree.value):
            h.update(arr.tobytes())
    return h.hexdigest()


def probabilities(arm, net, x):
    if arm=="trees":
        return net.predict_proba(sw.features(x, W))
    from models.seven_neural import predict
    return predict(net, x)


def decoded(data, probs):
    return [sw.decode(p,y,m) for (_,y,m),p in
            zip(data,np.split(probs,len(data)),strict=True)]


def fit(arm, train, cal):
    x,y = train
    data = [r[:3] for r in cal]
    xval = batch(data)

    def validate(net):
        raw = decoded(data,probabilities(arm,net,xval))
        return calibrate([(row[3],c) for row,c in zip(cal,raw,strict=True)],
                         np.arange(.02,1.,.02))

    if arm=="trees":
        net = fit_trees(x,y)
        result = dict(validate(net), tree_sha256=tree_digest(net), features=net.n_features_in_)
    else:
        from models.seven_neural import fit as nn_fit
        net,result = nn_fit(arm,W,x,y,17923,validate)
        with (DEST/f"{arm}.npz").open("xb") as stream:
            np.savez_compressed(stream,**{k:v.numpy() for k,v in net.state_dict().items()})
    print(arm,result,flush=True)
    base.write(DEST/f"{arm}.json",result)


def restore(arm):
    if arm=="trees":
        forest = fit_trees(*training(cohort("train")))
        if tree_digest(forest)!=base.read(DEST/"trees.json")["tree_sha256"]:
            raise ValueError("forest differs from freeze")
        return forest
    from models.seven_neural import Graph, Temporal, torch
    net = Graph(W) if arm=="gnn" else Temporal()
    with np.load(DEST/f"{arm}.npz",allow_pickle=False) as weights:
        net.load_state_dict({k:torch.from_numpy(weights[k]) for k in weights.files})
    return net


if __name__ == "__main__":
    train, cal = training(cohort("train")), cohort("cal")
    for arm in sys.argv[1:]:
        if arm not in ARMS:
            raise ValueError(arm)
        fit(arm,train,cal)
