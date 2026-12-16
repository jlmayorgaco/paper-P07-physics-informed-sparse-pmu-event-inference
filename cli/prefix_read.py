"""Run the frozen prefix estimator on one eight-stream array, or replay the blind predictions."""
import argparse
import io
import json
from pathlib import Path
import sys
import zipfile
from cli.iekf_read import NoPlant

if NoPlant.forbidden.intersection(sys.modules):
    raise RuntimeError("simulator already loaded")
if __name__=="__main__":
    sys.meta_path.insert(0,NoPlant())

from cli.transfer_read import digest,Reader,ROOT,np,threadpool_limits
from models.prefix_recovery import Forecaster

OUT = ROOT/"reproducibility/prefix_shift"


def read(name):
    return json.loads((OUT/name).read_text(encoding="utf8"))


def load():
    for name,v in read("protocol.json")["source"].items():
        if name.startswith("models/") or name in ("cli/transfer_read.py","cli/paired_read.py",
            "reproducibility/prefix_shift/recovery.npz","reproducibility/transfer_scale/protocol.json"):
            if digest(ROOT/name)!=v:
                raise ValueError("modified "+name)
    cov = np.load(OUT/"recovery.npz",allow_pickle=False)["active"]
    return Forecaster(Reader(),cov)


def predict(engine,a):
    if a.shape!=(720,8,5) or not np.isin(a[:,:,4],[0,1]).all():
        raise ValueError("provide 720 x 8 x 5 reports with binary availability")
    if not np.isfinite(a[:,:,:4][a[:,:,4]==1]).all() or not (a[:45,:,4]==1).all(0).any():
        raise ValueError("nonfinite live samples or no continuously available startup channel")
    return engine.read(a)


def replay(engine):
    from hashlib import sha256
    seal,pred = read("seal.json"),read("calls.json")
    assert pred["lock"]==seal["lock"]==digest(OUT/"protocol.json")
    assert pred["seal"]==digest(OUT/"seal.json")
    data = seal["arms"]["joint"]
    assert digest(OUT/"joint.zip")==data["archive"]
    with zipfile.ZipFile(OUT/"joint.zip") as z:
        raw = z.read("pmu.npy")
    assert sha256(raw).hexdigest()==data["files"]["pmu.npy"]
    x = np.load(io.BytesIO(raw),allow_pickle=False)
    for i,(a,row) in enumerate(zip(x,pred["calls"],strict=True)):
        if predict(engine,a)!=row["prefix"]:
            raise ValueError(f"forecast mismatch {i}")
    print(len(x),"record-level decisions matched")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("array",nargs="?",type=Path)
    args = parser.parse_args()
    with threadpool_limits(1):
        estimator = load()
        if args.array:
            print(json.dumps(predict(estimator,np.load(args.array,allow_pickle=False)),indent=2))
        else:
            replay(estimator)
