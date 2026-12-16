"""Strict PMU-only replay of the scaled P07 reader. No simulator, classifiers or truth files."""
import io
import json
import sys
import zipfile
from hashlib import sha256
from cli.transfer_read import ROOT, Reader, digest, np, threadpool_limits
from cli.iekf_read import NoPlant

OUT = ROOT/"reproducibility/plant_shift"


def read(file):
    return json.loads(file.read_text(encoding="utf8"))


def check():
    lock = read(OUT/"protocol.json")
    seal = read(OUT/"seal.json")
    calls = read(OUT/"calls.json")
    assert seal["lock"]==calls["lock"]==digest(OUT/"protocol.json")
    assert seal["draw"]==digest(OUT/"draw.json") and calls["seal"]==digest(OUT/"seal.json")
    assert digest(OUT/"calls.json")==read(OUT/"results.json")["prediction_hash"]
    original = read(ROOT/"reproducibility/boundary_20261216/protocol.json")
    for sources in (lock["source"],original["inputs"]["code_data"]):
        for name,value in sources.items():
            if name.startswith(("models/","cli/","reproducibility/")) and digest(ROOT/name)!=value:
                raise ValueError(name)
    reader = Reader()
    total = 0
    for condition,n in lock["sizes"].items():
        path = OUT/(condition+".zip")
        meta = seal["arms"][condition]
        if digest(path)!=meta["archive"]:
            raise ValueError(path)
        with zipfile.ZipFile(path) as z:
            raw = z.read("pmu.npy")
        if sha256(raw).hexdigest()!=meta["files"]["pmu.npy"]:
            raise ValueError("changed PMUs")
        x = np.load(io.BytesIO(raw),allow_pickle=False)
        assert x.shape==(13*n,720,8,5)
        for i,(a,row) in enumerate(zip(x,calls["calls"][condition],strict=True)):
            if reader.read(a)!=row["scaled"]:
                raise ValueError((condition,i))
            total += 1
        print(condition,len(x),"verified",flush=True)
    print(total,"records reproduced from PMUs")


if __name__=="__main__":
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant loaded")
    sys.meta_path.insert(0,NoPlant())
    with threadpool_limits(limits=1):
        check()
