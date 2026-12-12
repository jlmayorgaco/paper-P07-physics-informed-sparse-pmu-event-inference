"""Train a paired, support-constrained P07 and stronger independently trained baselines."""
import os
os.environ["MKL_THREADING_LAYER"] = "SEQUENTIAL"
import sys
import numpy as np
from threadpoolctl import threadpool_limits

from cli.panel7030 import DEST, PLAN, data, base
from cli import seven_compare_ml as ml
from models import seven_contrast as contrast, seven_windows as sw
from models.seven_support import locate_supported

SEEDS = (78299,65147)
N_EPOCHS = 24
NEURAL = ("gnn","tnn")
LEARNED = ("trees",*NEURAL)


def cohort(split):
    if split not in ("train","cal"):
        raise ValueError("no fitting on test")
    rows = {r["id"]:r for r in base.read(PLAN)["rows"] if r["split"]==split}
    return [(rows[rid],a) for rid,a in data(split) if a is not None]


def training():
    # Every positive. Reserve one hard and two arbitrary negatives per positive.
    rng = np.random.default_rng(8700)
    xs,ys = [],[]
    for row,report in cohort("train"):
        ev = row["parent"]["truth"]
        y,m = sw.phasors(report)
        x = sw.windows(y,m)
        label = sw.labels(ev)
        pos = np.where(label!=0)[0]
        neg = np.where(label==0)[0]
        hard = np.where((label==0)&(np.max(np.abs(x[:,5:8,:]),axis=(1,2,3))>2.0))[0]
        n = max(4,len(pos))
        take = np.unique(np.r_[pos,rng.permutation(hard)[:n],rng.permutation(neg)[:2*n]])
        xs.append(x[take])
        ys.append(label[take])
        # A second view of physical-only / quiet records with one terminal unavailable.
        if not any(e["code"]>=5 for e in ev):
            missing = int(rng.integers(8))
            aug = x[take].copy()
            aug[:,:,missing,:8] = 0.
            aug[:,:,missing,8] = 3.
            xs.append(aug)
            ys.append(label[take])
    return np.concatenate(xs), np.concatenate(ys)


def neural(arm,seed,x,y):
    from models.seven_neural import Graph,Temporal,torch,F
    torch.set_num_threads(3)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)
    net = Graph(ml.W) if arm=="gnn" else Temporal()
    opt = torch.optim.AdamW(net.parameters(),lr=.002)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt,N_EPOCHS)
    group = torch.tensor(sw.CLASSES,dtype=torch.long)
    membership = F.one_hot(group,8).float()
    X,Y = torch.from_numpy(x),torch.tensor(y,dtype=torch.long)
    pos,neg = torch.where(Y!=0)[0],torch.where(Y==0)[0]
    # Draw 2200 events and 4400 background windows per epoch, resampling across blocks.
    for epoch in range(N_EPOCHS):
        ix = torch.cat([v[torch.randperm(len(v))[:n]] for v,n in ((pos,2200),(neg,4400))])
        for b in ix[torch.randperm(len(ix))].split(192):
            z = net(X[b]*(.9+.2*torch.rand(len(b),1,1,1)))
            prob = (z.softmax(1)@membership).clamp_min(1e-9)
            loss = F.cross_entropy(z,Y[b]) + F.nll_loss(prob.log(),group[Y[b]])
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(),2.)
            opt.step()
        scheduler.step()
        if epoch%8==7:
            print(arm,seed,epoch+1,flush=True)
    with (DEST/f"{arm}_{seed}.npz").open("xb") as f:
        np.savez_compressed(f,**{k:v.detach().numpy() for k,v in net.state_dict().items()})
    return net


def forest():
    from sklearn.ensemble import ExtraTreesClassifier
    x,y = training()
    net = ExtraTreesClassifier(n_estimators=600, max_features="sqrt",class_weight="balanced",
                               random_state=4357,n_jobs=5)
    net.fit(sw.features(x,ml.W),y)
    if not np.array_equal(net.classes_,np.arange(len(sw.ASSETS))):
        raise ValueError("empty training class")
    return net


def restore(arm):
    if arm=="trees":
        net = forest()
        if ml.tree_digest(net)!=base.read(DEST/"trees.json")["digest"]:
            raise ValueError("changed forest")
        return [net]
    from models.seven_neural import Graph,Temporal,torch
    nets = []
    for seed in SEEDS:
        net = Graph(ml.W) if arm=="gnn" else Temporal()
        with np.load(DEST/f"{arm}_{seed}.npz",allow_pickle=False) as z:
            net.load_state_dict({k:torch.from_numpy(z[k]) for k in z.files})
        nets.append(net)
    return nets


def score_windows(arm,nets,samples):
    x = ml.batch(samples)
    prob = np.mean([ml.probabilities(arm,net,x) for net in nets],axis=0)
    return ml.decoded(samples,prob)


def fit_ml(arm,*,calibration_only=False):
    if arm in NEURAL:
        x,y = training()
        nets = restore(arm) if calibration_only else [neural(arm,seed,x,y) for seed in SEEDS]
        info = dict(seeds=SEEDS,epochs=N_EPOCHS,examples=len(x))
    elif arm=="trees":
        nets = [forest()]
        info = dict(digest=ml.tree_digest(nets[0]),features=nets[0].n_features_in_)
    else:
        raise ValueError(arm)
    cal = cohort("cal")
    samples = [(r["id"],*sw.phasors(a)) for r,a in cal]
    calls = score_windows(arm,nets,samples)
    pairs = [(r["parent"]["truth"],c) for (r,_),c in zip(cal,calls,strict=True)]
    doc = ml.calibrate(pairs,np.arange(.02,1.,.02))
    base.write(DEST/f"{arm}.json",dict(**doc,**info))
    print(arm,doc,flush=True)


def fit_p07():
    train = cohort("train")
    controls = {r["block"] for r,_ in train if r["family"]=="line_only"}
    rows = [(r["block"],r["family"],*sw.phasors(a),r["parent"]["truth"]) for r,a in train
            if r["family"] not in ("line35","line36") or r["block"] in controls]
    bank = contrast.fit(rows,ml.W)
    with (DEST/"p07.npz").open("xb") as f:
        np.savez_compressed(f,**bank)
    cal = cohort("cal")
    # Threshold the coarse torque evidence, recomposing mixed calls at each cut.
    choices = []
    for h in [25.,50.,75.,100.,125.,150.]:
        pairs = []
        for r,a in cal:
            chosen = [dict(c,score=h) for c in locate_supported(a,bank,h)]
            pairs.append((r["parent"]["truth"],chosen))
        choices.append(ml.calibrate(pairs,[h]))
    best = max(choices,key=lambda r:r["rank"])
    base.write(DEST/"p07.json",dict(**best,training=len(rows),grid=choices))
    print("p07",best,flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        for key in sys.argv[1:]:
            if key=="p07":
                fit_p07()
            else:
                fit_ml(key.removeprefix("cal-"),calibration_only=key.startswith("cal-"))
