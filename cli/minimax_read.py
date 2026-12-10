"""Read one anonymous eight-PMU record with the frozen minimax estimator."""
import argparse
import itertools
import os
from pathlib import Path
import sys

for key in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS"):
    os.environ[key] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli.iekf_read import NoPlant
from cli.minimax_plant import BUSES, CONTEXTS, verify_lock
from models.minimax_sites import decision, observed
import numpy as np
import json


def blind(lock, report, context, pairs):
    try:
        onset,raw = observed(report)
        feature = np.array(lock["transform"]) @ raw
    except ValueError as exc:
        return dict(onset=None,reason=str(exc),calls=[decision(lock["contexts"][context],p,None) for p in pairs])
    return dict(onset=onset,calls=[decision(lock["contexts"][context],p,feature) for p in pairs])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path)
    p.add_argument("context",choices=CONTEXTS)
    p.add_argument("--pair",type=int,nargs=2,metavar=("I","J"),required=True)
    args = p.parse_args()
    pair = tuple(sorted(args.pair))
    if pair not in itertools.combinations(BUSES,2):
        p.error("unknown candidate pair")
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("reader already imported the simulator")
    sys.meta_path.insert(0,NoPlant())
    result = blind(verify_lock(),np.load(args.input,allow_pickle=False),args.context,[pair])
    print(json.dumps(result,allow_nan=False,indent=2))


if __name__=="__main__":
    main()
