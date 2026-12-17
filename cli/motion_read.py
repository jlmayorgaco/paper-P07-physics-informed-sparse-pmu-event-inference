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
from cli import trajectory_read as before
from models.joint_motion import Reader

OUT = parent.ROOT/"reproducibility/joint_motion"
MAP = OUT.parent/"trajectory_map/phase39.npy"
np = parent.np


def doc(name):
    return json.loads((OUT/name).read_text(encoding="utf8"))


def model():
    lock = doc("protocol.json")
    for path,value in lock["source"].items():
        if path.startswith("models/") or path in ("cli/trajectory_read.py","cli/iekf_read.py",
                "reproducibility/joint_motion/recovery.npy","reproducibility/trajectory_shift/protocol.json",
                "reproducibility/trajectory_map/phase39.npy","reproducibility/split_shift/protocol.json"):
            if parent.digest(parent.ROOT/path)!=value:
                raise ValueError("changed input "+path)
    return Reader(before.model(),np.load(MAP,allow_pickle=False),
                  np.load(OUT/"recovery.npy",allow_pickle=False))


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
            if reader.read(a,True)!=row or reader.read(a)!=row["joint"]:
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
