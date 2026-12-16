"""Read one anonymous NPY or replay all four covariance combinations from PMUs alone."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import zipfile

from cli.iekf_read import NoPlant

if __name__=="__main__":
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator already loaded")
    sys.meta_path.insert(0,NoPlant())

from cli.prefix_read import ROOT,digest,load,np,threadpool_limits
from models.split_recovery import CELLS,read

OUT = ROOT/"reproducibility/split_shift"


def document(name):
    return json.loads((OUT/name).read_text(encoding="utf8"))


def reader():
    for name,value in document("protocol.json")["source"].items():
        if name.startswith("models/") or name in ("cli/prefix_read.py","cli/transfer_read.py",
                "cli/paired_read.py","reproducibility/prefix_shift/protocol.json",
                "reproducibility/prefix_shift/recovery.npz"):
            if digest(ROOT/name)!=value:
                raise ValueError(name)
    return load()


def replay(engine):
    seal,forecasts = document("seal.json"),document("calls.json")
    assert seal["lock"]==forecasts["lock"]==digest(OUT/"protocol.json")
    assert seal["draw"]==digest(OUT/"draw.json") and forecasts["seal"]==digest(OUT/"seal.json")
    meta = seal["arms"]["joint"]
    assert digest(OUT/"joint.zip")==meta["archive"]
    with zipfile.ZipFile(OUT/"joint.zip") as z:
        raw = z.read("pmu.npy")
    assert sha256(raw).hexdigest()==meta["files"]["pmu.npy"]
    x = np.load(io.BytesIO(raw),allow_pickle=False)
    assert len(x)==meta["rows"]
    for i,(a,row) in enumerate(zip(x,forecasts["calls"],strict=True)):
        projected = read(a,engine,True)
        if projected!={k:row[k] for k in CELLS}:
            raise ValueError(f"replay discrepancy at record {i}")
        if read(a,engine)!=row["AF"]:
            raise ValueError(f"standalone discrepancy at record {i}")
    print("Reproduced",len(x),"records across all four combinations and in standalone mode.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("array",type=Path,nargs="?")
    parser.add_argument("--all",action="store_true",help="include the three controls")
    args = parser.parse_args()
    with threadpool_limits(1):
        estimator = reader()
        if args.array is None:
            replay(estimator)
        else:
            print(json.dumps(read(np.load(args.array,allow_pickle=False),estimator,args.all),indent=2))
