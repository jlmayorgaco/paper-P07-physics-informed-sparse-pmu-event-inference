"""Offline P07 diagnosis on an anonymous record. The optional flag runs 2 x 2 controls."""

import argparse
import json
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("grid", "record", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    for var in ("MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
        os.environ[var] = "1"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from cli.iekf_read import NoPlant

    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant module in reader process")
    sys.meta_path.insert(0, NoPlant())
    import numpy as np
    from models.iekf_grid import Grid
    from models.forensic_sweep import FullRecord

    summary, arrays = FullRecord(Grid(args.grid)).infer(
        np.load(args.record, allow_pickle=False), args.compare
    )
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "decisions.json").write_text(
        json.dumps(summary, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
    np.savez_compressed(args.output / "forensic.npz", **arrays)


if __name__ == "__main__":
    main()
