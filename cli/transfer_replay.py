"""Archive fitted proposal models or replay every decision from the published PMUs."""
import tempfile
import zipfile
import hashlib
import sys
from pathlib import Path
from cli.transfer_masks import data,t,base,OUT
from cli import paired_controls as controls

ARCHIVE = OUT/"controls.zip"


def archive():
    weights = base.read(t.ref.LOCK)["inputs"]["weights"]
    with zipfile.ZipFile(ARCHIVE,"x",compression=zipfile.ZIP_DEFLATED) as z:
        for name,digest in weights.items():
            if name=="bank.npz":
                continue
            path = controls.WORK/name
            assert base.digest(path)==digest
            z.write(path,name)


def replay(learned):
    # This path can check the five physical methods without loading a pickle.
    lock = base.read(t.LOCK)
    if lock["files"]!=t.files():
        raise RuntimeError("protocol file mismatch")
    _,x = data()
    doc = base.read(t.PRED)
    if doc["seal"]!=base.digest(t.SEAL) or doc["lock"]!=base.digest(t.LOCK):
        raise RuntimeError("predictions differ from seal")
    cuts,readers = t.cutmap(lock),t.banks()
    with tempfile.TemporaryDirectory() as folder:
        if learned:
            weights = base.read(t.ref.LOCK)["inputs"]["weights"]
            controls.WORK = Path(folder)
            with zipfile.ZipFile(ARCHIVE) as z:
                for name in ("trees.joblib","temporal.npz","multiscale.npz","gnn.npz"):
                    blob = z.read(name)
                    if hashlib.sha256(blob).hexdigest()!=weights[name]:
                        raise ValueError("wrong classifier")
                    (controls.WORK/name).write_bytes(blob)
            net = t.graph.network()
        else:
            net = None
        for view in ("full","without29"):
            if view=="without29":
                x[:,:,t.pb.SITES.index(29)] = 0.
            seq = t.ref.learned(x) if learned else [None]*len(x)
            for n,(a,p,saved) in enumerate(zip(x,seq,doc[view],strict=True)):
                calls,level = t.decide(a,readers,cuts,net,p)
                if learned and set(calls)!=set(t.METHODS):
                    raise ValueError("incomplete coverage")
                for k,v in calls.items():
                    if v!=saved["calls"][k]:
                        raise ValueError((view,n,k,v,saved["calls"][k]))
                if abs(level-saved["level"])>1.e-8:
                    raise ValueError("load projection mismatch")
            print(view,len(x),len(calls),"methods verified",flush=True)


if __name__=="__main__":
    if sys.argv[1:]==["pack"]:
        archive()
    elif sys.argv[1:] in ([],["--trusted-controls"]):
        if t.ref.NoPlant.forbidden.intersection(sys.modules):
            raise RuntimeError("plant imported")
        sys.meta_path.insert(0,t.ref.NoPlant())
        t.torch.set_num_threads(4)
        with t.ref.threadpool_limits(limits=1,user_api="blas"):
            replay(bool(sys.argv[1:]))
    else:
        raise ValueError("expected pack, --trusted-controls, or no arguments")
