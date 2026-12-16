"""Train full-record seven-family controls on archived development blocks only."""
import os
os.environ["MKL_THREADING_LAYER"] = "SEQUENTIAL"
import sys
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from cli.seven_compare_ml import W, sw, base
from models.seven_neural import Graph, Temporal, torch, nn

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "output/boundary_20261216"
OUT = ROOT / "reproducibility/boundary_20261216"
ARCHIVES = [ROOT / "output" / name / "blind" for name in ("andes7_comparison", "torque_recovery")]
CLOCK = np.arange(45, 697, 3)
ARMS = ("trees", "gnn", "temporal", "multiscale")


def development(cal):
    for index, path in enumerate(ARCHIVES):
        seal = base.read(path/"data_seal.json")
        for name in ("pmu.npy", "design.json"):
            if base.digest(path/name) != seal["sha256"][name]:
                raise ValueError(name)
        pmu = np.load(path/"pmu.npy", mmap_mode="r", allow_pickle=False)
        for a, row in zip(pmu, base.read(path/"design.json"), strict=True):
            if (index == 1 and row["block"] >= 15) == cal:
                yield a, row["truth"]


def windows(a):
    y, m = sw.phasors(a)
    idx = CLOCK[:, None]+np.arange(-18, 72)
    v = y[np.minimum(idx, len(m)-1)]
    live = (m[np.minimum(idx, len(m)-1)] & (idx < len(m))[:, :, None])[:, :, :, None]
    v *= live
    ref = v[:, :15].sum(1)/np.maximum(live[:, :15].sum(1), 1)
    delta = np.diff(v, axis=1, prepend=v[:, :1]) * (live & np.roll(live, 1, axis=1))
    def pool(x):
        return x.reshape(len(CLOCK), 30, 3, 8, -1).mean(2)
    return np.concatenate((np.arcsinh(pool((v-ref[:, None])*live)),
                           np.arcsinh(pool(delta/[.65, .55, .75, .06])),
                           3*pool(1.-live)), axis=-1).astype("float32")


class Multiscale(nn.Module):
    """Local comparator with two graph radii, two time scales and explicit mask."""
    def __init__(self):
        super().__init__()
        self.register_buffer("W", torch.tensor(W, dtype=torch.float32))
        self.local = nn.Sequential(nn.Linear(9, 16), nn.GELU())
        self.graph = nn.Linear(48, 16)
        self.time = nn.ModuleList(nn.Conv1d(16, 12, 3, dilation=d, padding=d) for d in (1, 4))
        self.readout = nn.Sequential(nn.GELU(), nn.AvgPool1d(3), nn.Flatten(),
                                     nn.Linear(8*24*10, 96), nn.GELU(), nn.Dropout(.1), nn.Linear(96, 8))

    def forward(self, x):
        a = self.local(x)
        h = self.graph(torch.cat((a, self.W@a, self.W@(self.W@a)), dim=-1))
        z = h.permute(0, 2, 3, 1).reshape(-1, 16, 30)
        return self.readout(torch.cat([op(z) for op in self.time], 1).reshape(len(x), 8*24, 30))


def network(arm):
    if arm == "multiscale":
        return Multiscale()
    net = Graph(W) if arm == "gnn" else Temporal()
    net.readout[-1] = nn.Linear(96, 8)
    return net


def train():
    import joblib
    from sklearn.ensemble import ExtraTreesClassifier
    WORK.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(4)
    torch.use_deterministic_algorithms(True)
    rng = np.random.default_rng(161206)
    samples, labels = [], []
    for a, truth in development(False):
        x = windows(a)
        y = np.zeros(len(x), dtype=int)
        for e in truth:
            y[abs(CLOCK-e["onset"]) <= 5] = e["code"]
        neg = np.flatnonzero(y == 0)
        hard = neg[np.argsort(abs(x[neg, 5:9, :, 4:]).max(axis=(1, 2, 3)))[-6:]]
        idx = np.unique(np.r_[hard, rng.choice(neg, 18, replace=False), np.flatnonzero(y)])
        samples.append(x[idx])
        labels.append(y[idx])
    x, y = np.concatenate(samples), np.concatenate(labels)
    print("training counts", np.bincount(y), flush=True)
    forest = ExtraTreesClassifier(n_estimators=500, random_state=151, n_jobs=5,
                                  class_weight="balanced", max_features="sqrt")
    features = np.concatenate([sw.features(part, W) for part in np.array_split(x, 24)])
    forest.fit(features, y)
    print("fitted ExtraTrees", flush=True)
    joblib.dump(forest, WORK/"trees.joblib", compress=2)
    xt, yt = torch.from_numpy(x), torch.tensor(y, dtype=torch.long)
    pos = torch.where(yt != 0)[0]
    neg = torch.where(yt == 0)[0]
    for arm in ARMS[1:]:
        torch.manual_seed(331)
        net = network(arm)
        opt = torch.optim.AdamW(net.parameters(), lr=.002)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt, 26)
        for epoch in range(26):
            idx = torch.cat([pos, pos, neg[torch.randperm(len(neg))[:5*len(pos)]]])
            for ids in idx[torch.randperm(len(idx))].split(192):
                logits = net(xt[ids]*(.92+.16*torch.rand(len(ids), 1, 1, 1)))
                loss = nn.functional.cross_entropy(logits, yt[ids])
                opt.zero_grad()
                loss.backward()
                opt.step()
            scheduler.step()
        np.savez(WORK/f"{arm}.npz", **{k:v.detach().numpy() for k,v in net.state_dict().items()})
        print("fitted", arm, flush=True)


def learned(arrays):
    import joblib
    torch.set_num_threads(4)
    forest = joblib.load(WORK/"trees.joblib")
    nets = {}
    for arm in ARMS[1:]:
        net = network(arm)
        with np.load(WORK/f"{arm}.npz", allow_pickle=False) as z:
            net.load_state_dict({k:torch.from_numpy(z[k]) for k in z.files})
        nets[arm] = net.eval()
    for begin in range(0, len(arrays), 8):
        x = np.concatenate([windows(a) for a in arrays[begin:begin+8]])
        prob = {"trees": forest.predict_proba(sw.features(x, W))}
        with torch.no_grad():
            for arm, net in nets.items():
                prob[arm] = torch.cat([net(part).softmax(1) for part in torch.from_numpy(x).split(256)]).numpy()
        for j in range(len(x)//len(CLOCK)):
            yield {arm:p.reshape(-1, len(CLOCK), 8)[j] for arm,p in prob.items()}


if __name__ == "__main__":
    with threadpool_limits(limits=1, user_api="blas"):
        if sys.argv[1] == "train":
            train()
