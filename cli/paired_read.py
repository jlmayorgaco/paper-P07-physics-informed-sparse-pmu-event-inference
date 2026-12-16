"""Run the released paired forensic estimator on one anonymous 720 x 8 x 5 array."""
import io
import json
import sys
import zipfile
from hashlib import sha256
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits
from models import paired_boundaries as pb

OUT = Path(__file__).resolve().parents[1]/"reproducibility/boundary_20261216"


def load():
    doc = json.loads((OUT/"protocol.json").read_text(encoding="utf8"))
    with zipfile.ZipFile(OUT/"test.zip") as z:
        blob = z.read("bank.npz")
    if sha256(blob).hexdigest() != doc["inputs"]["weights"]["bank.npz"]:
        raise ValueError("changed response bank")
    return dict(np.load(io.BytesIO(blob), allow_pickle=False)), {int(k):v for k,v in doc["cuts"]["paired"].items()}


def noise_adjustment(a, start, bank):
    """Exploratory adaptation to excess current angle noise. Assume a quiet startup."""
    _,live,_,_ = pb.observations(a)
    d = np.diff(a[start:start+31,:7,3],axis=0)
    keep = live[start:start+31,:7].all(0)
    if not keep.any() or not len(d):
        return bank
    # Ratio in scaled increment units, pooling the surviving angle channels.
    sd = np.median(abs((d[:,keep]+180.)%360.-180.)) / (.67448975*.021)
    if sd <= .2:
        return bank
    ar = .65
    lag = abs(np.subtract.outer(pb.TAU,pb.TAU))
    # Correlation of first differences of a stationary AR(1) process.
    kernel = np.where(lag == 0, 1., -.5*(1-ar)*ar**(lag-1))
    cov = bank["cov"] + (sd**2-.1**2)*np.kron(kernel,np.eye(7))
    weights = bank["weights"].copy()
    absent = np.flatnonzero(~live[:, :7].all(0))
    if len(absent) <= 1:
        use = np.tile(live[:, :7].all(0),len(pb.TAU))
        w = weights[absent[0] if len(absent) else 7]
        w[:,use] = np.linalg.solve(cov[np.ix_(use,use)], bank["signals"][:,use].T).T
    return dict(bank, cov=cov, weights=weights)


def read(a, bank, cuts, handle_prefix=True, adapt_noise=False):
    if a.shape != (720,8,5) or not np.isin(a[:,:,4], (0.,1.)).all():
        raise ValueError("expected 720 reports, 8 streams, 4 channels and one binary availability flag")
    active = (a[:,:,4] == 1).any(1)
    if not active.any():
        return []
    start = int(active.argmax()) if handle_prefix else 0
    if start:
        # Post-hoc input adapter for a common empty prefix. In the centered coordinates
        # both levels and increments of this extension are exactly zero. It permits the
        # record-wide support selector to consider channels live after first service.
        # Never bridge an internal outage or admit proposals with incomplete left context.
        a = a.copy()
        a[:start] = a[start]
    if adapt_noise:
        bank = noise_adjustment(a,start,bank)
    pack = pb.scores(a, bank)
    raw = pb.propose(pack)
    if start:
        raw = {c:[(t,s) for t,s in peaks if t >= start+22] for c,peaks in raw.items()}
    return pb.output(pack, raw, cuts)


if __name__ == "__main__":
    with threadpool_limits(1):
        print(json.dumps(read(np.load(sys.argv[1], allow_pickle=False), *load(),
                              handle_prefix="--frozen" not in sys.argv,
                              adapt_noise="--noise" in sys.argv), indent=2))
