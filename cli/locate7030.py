"""Run the sealed P07 or atlas reader on a P07 24-second NPY, without plant software."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from cli.iekf_read import NoPlant


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT/"reproducibility/seven_7030"
ATLAS = ROOT/"reproducibility/seven_unified_20261210/forcing_bank.npz"


def read_inputs(wide):
    import numpy as np
    from models.transfer7030 import broad_templates
    doc = json.loads((DEST/"freeze.json").read_text(encoding="utf-8"))
    bank = DEST/"p07.npz"
    for path in ([bank,ATLAS] if wide else [bank]):
        if hashlib.sha256(path.read_bytes()).hexdigest()!=doc["inputs"][path.relative_to(ROOT).as_posix()]:
            raise ValueError("bank checksum error")
    with np.load(bank,allow_pickle=False) as f:
        return {k:f[k] for k in f.files},doc["thresholds"]["p07"],broad_templates(ATLAS) if wide else None


def locate(report,bank,threshold,atlas):
    from models.seven_support import locate_supported
    from models.transfer7030 import broaden
    from models.seven_windows import phasors
    calls = locate_supported(report,bank,threshold)
    return calls if atlas is None else broaden(calls,*phasors(report),atlas)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas",action="store_true",help="include 104 nominal step references")
    parser.add_argument("records",type=Path,nargs="+")
    args = parser.parse_args()
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator imported")
    sys.meta_path.insert(0,NoPlant())
    import numpy as np
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=1):
        weights = read_inputs(args.atlas)
        for path in args.records:
            calls = locate(np.load(path,allow_pickle=False),*weights)
            print(json.dumps(dict(file=str(path),arm="atlas" if args.atlas else "p07",
                                  count=len(calls),calls=calls),allow_nan=False))


if __name__=="__main__":
    main()
