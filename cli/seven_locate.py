"""Read an anonymous 24 s P07 PMU record offline using the frozen contrast bank."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from cli.iekf_read import NoPlant


def load_bank(folder):
    import numpy as np
    seal = json.loads((folder/"freeze.json").read_text(encoding="utf-8"))
    with np.load(folder/"contrast.npz",allow_pickle=False) as file:
        bank = {k:file[k] for k in file.files}
    h = hashlib.sha256()
    for name in sorted(bank):
        h.update(bank[name].tobytes())
    if h.hexdigest()!=seal["fits"]["p07"]:
        raise ValueError("unexpected P07 bank")
    return bank,seal["thresholds"]["p07"]["threshold"]


def locate(report,bank,threshold):
    from models.seven_windows import phasors
    from models.seven_contrast import decide, infer
    y,m = phasors(report)
    return decide(infer(y,m,bank),threshold)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records",nargs="+",type=Path,help="P07 array .npy, shape (720,8,5)")
    args = parser.parse_args()
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator active in reader")
    sys.meta_path.insert(0,NoPlant())
    import numpy as np
    from threadpoolctl import threadpool_limits
    bank,threshold = load_bank(Path(__file__).resolve().parents[1]/"reproducibility/seven_compare_20261212")
    with threadpool_limits(limits=1):
        for file in args.records:
            calls = locate(np.load(file,allow_pickle=False),bank,threshold)
            print(json.dumps(dict(file=str(file),count=len(calls),calls=calls),allow_nan=False))


if __name__=="__main__":
    main()
