"""Verify second-draw decisions. Default needs no serialized scikit-learn objects."""
import sys
import zipfile
import tempfile
from pathlib import Path
from cli import student_trial as s, transfer_replay as archive
from cli.transfer_read import Reader


def replay(learned=False):
    doc = s.base.read(s.PRED)
    assert doc["lock"]==s.base.digest(s.LOCK) and doc["seal"]==s.base.digest(s.SEAL)
    assert s.files()==s.base.read(s.LOCK)["files"] and s.t.files()==s.base.read(s.t.LOCK)["files"]
    if learned:
        weights = s.base.read(s.ref.LOCK)["inputs"]["weights"]
        with tempfile.TemporaryDirectory() as folder:
            archive.controls.WORK = Path(folder)
            with zipfile.ZipFile(archive.ARCHIVE) as z:
                for name in ("trees.joblib","temporal.npz","multiscale.npz","gnn.npz"):
                    blob = z.read(name)
                    if archive.hashlib.sha256(blob).hexdigest()!=weights[name]:
                        raise ValueError("classifier hash")
                    (archive.controls.WORK/name).write_bytes(blob)
            assert s.infer()==doc
        print("All decisions reproduced.")
    else:
        reader = Reader()
        for view,p in s.VIEWS.items():
            x = s.array()
            if p:
                x[:,:,s.t.pb.SITES.index(p),:] = 0.
            for i,(a,row) in enumerate(zip(x,doc[view],strict=True)):
                assert reader.read(a)==row["calls"]["scaled"],(view,i)
            print(view,len(x),"single-record reader decisions reproduced",flush=True)


if __name__=="__main__":
    if s.ref.NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant imported")
    sys.meta_path.insert(0,s.ref.NoPlant())
    s.t.torch.set_num_threads(4)
    with s.ref.threadpool_limits(limits=1,user_api="blas"):
        replay(sys.argv[1:]==["--trusted-controls"])
