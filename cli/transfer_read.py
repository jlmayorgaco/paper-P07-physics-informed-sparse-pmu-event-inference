"""Read a single PMU record with the frozen transfer estimator. No neural or simulator imports."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits
from cli.paired_read import load
from models import transfer_36 as model
from models.student_transfer import student

pb = model.pb
ROOT = Path(__file__).resolve().parents[1]
FIRST = ROOT/"reproducibility/transfer_36"
SECOND = ROOT/"reproducibility/transfer_scale"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class Reader:
    def __init__(self):
        protocols = [json.loads((p/"protocol.json").read_text()) for p in (FIRST,SECOND)]
        for spec in protocols:
            for key,value in spec["files"].items():
                # Only inference dependencies and the first study's lock are needed.
                if key.startswith("cli/") and key!="cli/paired_read.py":
                    continue
                if key.endswith(("results.json","failure.json","diagnostics.json","joint.npz")):
                    continue
                if digest(ROOT/key)!=value:
                    raise ValueError("reader hash mismatch for "+key)
        self.cuts = {int(k):v for k,v in protocols[1]["cuts"].items()}
        self.old,_ = load()
        self.eq = dict(np.load(FIRST/"equilibria.npz",allow_pickle=False))
        self.obs = model.dictionary(self.eq)
        self.fixed = model.physical(self.old,self.obs,(2,0.))

    def read(self,a):
        if a.shape!=(720,8,5) or not np.isin(a[:,:,4],[0,1]).all():
            raise ValueError("Expected 720 reports from eight PMUs with four channels and a flag")
        if not np.isfinite(a[:,:,:4][a[:,:,4]==1]).all():
            raise ValueError("non-finite live measurement")
        if not (a[:45,:,4]==1).all(0).any():
            raise ValueError("The trial requires live startup current magnitudes")
        point = model.operating_point(a,self.eq)
        bank = model.physical(self.old,self.obs,point)
        raw = pb.propose(student(a,self.fixed,pb.scores(a,self.fixed)))
        pack = pb.scores(a,bank)
        calls = pb.output(pack,raw,self.cuts)
        return model.profile(a,bank,pack,calls)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file",type=Path,help="One 720 x 8 x 5 NPY measurement array")
    args = parser.parse_args()
    with threadpool_limits(1):
        print(json.dumps(Reader().read(np.load(args.file,allow_pickle=False)),indent=2))
