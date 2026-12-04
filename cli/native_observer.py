"""Fit the development state-observer inputs; no blind evaluation is implied."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    noise = commands.add_parser("fit-noise", help="fit quiet TRAIN scale with the archived VAR/AR structure")
    noise.add_argument("--train", type=Path, required=True)
    noise.add_argument("--structure", type=Path, required=True)
    noise.add_argument("--output", type=Path, required=True)
    bank = commands.add_parser("build-op", help="seven native PF/TDS.init operating points; no trajectory")
    bank.add_argument("--output", type=Path, required=True)
    bank.add_argument("--runtime", type=Path)
    args = parser.parse_args()
    if args.command == "fit-noise":
        from models.pmu_noise_state import fit_noise_state
        result = fit_noise_state(args.train, args.structure, args.output)
    else:
        from models.operating_point import build_operating_point_bank
        result = build_operating_point_bank(args.output, runtime=args.runtime)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
