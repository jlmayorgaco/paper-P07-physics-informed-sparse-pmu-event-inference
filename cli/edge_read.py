"""Infer from a single PMU array without ANDES. Without arguments replay both sealed panels."""
import argparse
import io
import json
from pathlib import Path
import sys
import zipfile
from hashlib import sha256

from cli.iekf_read import NoPlant

if __name__=="__main__":
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant module loaded")
    sys.meta_path.insert(0,NoPlant())

from cli import split_read as parent
from cli import motion_read as before
from models.torque_endpoints import Reader

OUT = parent.ROOT/"reproducibility/edge_shift"
np = parent.np


def doc(name):
    return json.loads((OUT/name).read_text(encoding="utf8"))


def model():
    lock = doc("protocol.json")
    for path in ("models/torque_endpoints.py","reproducibility/iekf/grid.json",
                 "models/iekf_grid.py","models/duration_average.py","cli/motion_read.py",
                 "reproducibility/joint_motion/protocol.json"):
        if parent.digest(parent.ROOT/path)!=lock["source"][path]:
            raise ValueError("changed input "+path)
    return Reader(before.model(),OUT.parent/'iekf/grid.json')


def replay(reader):
    seal,calls = doc("seal.json"),doc("calls.json")
    assert seal["lock"]==calls["lock"]==parent.digest(OUT/"protocol.json")
    assert seal["draw"]==parent.digest(OUT/"draw.json")
    assert calls["seal"]==parent.digest(OUT/"seal.json")
    for name,meta in seal["arms"].items():
        file = OUT/(name+".zip")
        assert parent.digest(file)==meta["archive"]
        with zipfile.ZipFile(file) as archive:
            raw = archive.read("pmu.npy")
        assert sha256(raw).hexdigest()==meta["files"]["pmu.npy"]
        x = np.load(io.BytesIO(raw),allow_pickle=False)
        assert len(x)==meta["rows"]
        for i,(a,row) in enumerate(zip(x,calls["calls"][name],strict=True)):
            if (reader.read(a,True)!=row or reader.read(a)!=row["endpoints"] or
                    reader.joint.read(a)!=row["joint"]):
                raise AssertionError(f"mismatch in {name} at row {i}")
        print(name,len(x),"identical decisions with and without controls",flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file",type=Path,nargs="?")
    p.add_argument("--controls",action="store_true")
    args = p.parse_args()
    with parent.threadpool_limits(1):
        engine = model()
        if args.file is None:
            replay(engine)
        else:
            print(json.dumps(engine.read(np.load(args.file,allow_pickle=False),args.controls),indent=2))
