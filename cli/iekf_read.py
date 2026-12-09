"""Read one anonymous PMU array with P07 equations. Usage: grid.json report.npy output_dir"""
import argparse
import importlib.abc
import json
import os
from pathlib import Path
import sys


class NoPlant(importlib.abc.MetaPathFinder):
    forbidden = {"andes", "andes_paired_torque_dec01", "bayes_v2", "bayes_v3"}

    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in self.forbidden:
            raise ImportError("plant imports are prohibited in the PMU reader")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("grid", "record", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("reader process already contains a plant module")
    sys.meta_path.insert(0, NoPlant())
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[key] = "1"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import numpy as np
    from models.iekf_grid import Grid
    from models.iekf_reader import Reader
    result, tensor = Reader(Grid(args.grid)).infer(np.load(args.record, allow_pickle=False))
    args.output.mkdir(parents=True, exist_ok=False)
    with (args.output / "tensor.npz").open("xb") as stream:
        np.savez_compressed(stream, **tensor)
    (args.output / "decisions.json").write_text(json.dumps(result, allow_nan=False) + "\n",
                                               encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
