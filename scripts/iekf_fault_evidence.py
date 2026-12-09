"""Post-hoc split of the sealed BUS23 vs BUS35 predictive evidence at clearance."""
import io
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
import zipfile

for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from models.iekf_grid import DURATION, Grid
from models.iekf_reader import Reader


def evidence(reader, report, sealed):
    scores = []
    advance = reader.advance

    def record_score(*args):
        state, loglike = advance(*args)
        scores.append(loglike)
        return state, loglike

    with patch.object(reader, "advance", record_score):
        result, _ = reader.infer(report)
    if result["windows"] != sealed["windows"]:
        raise ValueError("independent replay differs from the sealed window ledger")
    offset, cursor = 0, result["first"]
    for window in result["windows"]:
        lo, hi = window["start"], window["stop"]
        offset += lo - cursor
        size = hi - lo
        rows = window["candidates"]
        if rows[window["winner"]]["key"] == [1, 23, 23]:
            pieces = []
            for bus in (23, 35):
                idx = next(i for i, row in enumerate(rows) if row["key"] == [1, bus, bus])
                start = offset + idx*size
                pieces.append((rows[idx], np.array(scores[start:start+size])))
            (r23, v23), (r35, v35) = pieces
            assert r23["onset"] == r35["onset"]
            d = v23-v35
            np.testing.assert_allclose(d.sum(), r23["log_weight"]-r35["log_weight"], atol=1.e-7)
            k = np.arange(lo, hi)-r23["onset"]
            return dict(onset=r23["onset"], fault=float(d[(k>=0)&(k<DURATION[1])].sum()),
                        recovery=float(d[k>=DURATION[1]].sum()), total=float(d.sum()))
        offset += len(rows)*size
        cursor = hi
    raise ValueError("sealed BUS23 call absent")


if __name__ == "__main__":
    package = ROOT/"reproducibility/iekf"
    reader = Reader(Grid(package/"grid.json"))
    with zipfile.ZipFile(package/"observations.zip") as obs, zipfile.ZipFile(package/"predictions.zip") as pred:
        for arm in sys.argv[1:] or ("nominal", "noise", "inertia", "joint"):
            name = arm+"_p02"
            report = np.load(io.BytesIO(obs.read(name+".npy")), allow_pickle=False)
            sealed = json.loads(pred.read(name+"/decisions.json"))
            print(arm, json.dumps(evidence(reader, report, sealed)))
