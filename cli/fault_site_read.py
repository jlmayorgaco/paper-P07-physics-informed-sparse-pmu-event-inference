"""Write certified fault-site tensor intervals, or audit the pruning of a P07 history ledger."""
import argparse
import os
from pathlib import Path
import sys

for var in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[var] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from cli.iekf_read import NoPlant
from cli.iekf_trial import read, write
from models import fault_site_certificate as cert
from models.forensic_sweep import FullRecord, inputs
from models.iekf_grid import Grid, DURATION


def audit_ledger(model, report, ledger):
    data = inputs(model.reader, report)
    first = data[0]
    prefix, _, _ = cert.normal_prefix(model.reader, data)
    # The frozen ledger subtracted the fully evaluated no-event log likelihood.
    # prefix[-1] restores that common offset in ceiling-relative coordinates.
    durations = [DURATION[key[0]] for key in model.reader.templates]
    result = {}
    for name, method in ledger["methods"].items():
        rows = method["histories"]
        if ledger["first_report"] != first or ledger["records"] != len(prefix)-1:
            raise ValueError("ledger observation clock mismatch")
        kept = {}
        for r in rows:
            key = tuple((e["onset"]-first, tuple(e["key"])) for e in r["history"])
            kept[key] = prefix[-1]+r["log_weight"]
        if len(kept) != len(rows) or () not in kept or abs(kept[()]-prefix[-1]) > 1.e-6:
            raise ValueError("ledger must contain unique histories and its zero reference")
        result[name] = cert.global_bound(prefix, durations, kept)
    return result


def tensor_intervals(result):
    lower = np.full((39, 39, 8), np.nan)
    upper = lower.copy()
    omitted = result["upper_mass"]
    weights = {int(k): v for k, v in result["weights"].items()}
    for site in cert.BUSES:
        w = weights.get(site)
        lo, hi = (0., omitted) if w is None else ((1-omitted)*w, w)
        lower[site-1, site-1, 1], upper[site-1, site-1, 1] = lo, hi
        lower[site-1, site-1, 0], upper[site-1, site-1, 0] = 1-hi, 1-lo
    return lower, upper


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pmu", type=Path)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--ledger", type=Path, help="previous decisions.json for precisely this PMU record")
    mode.add_argument("--pair", action="store_true", help="confirmed class and rivals BUS23/BUS35")
    parser.add_argument("--bus8-start", type=int, help="first affected report for the known prior BUS8 load in pair mode")
    parser.add_argument("--audit", action="store_true", help="finish every pruned site for numerical validation")
    args = parser.parse_args()
    if args.bus8_start is not None and not args.pair:
        parser.error("--bus8-start requires --pair")
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant module already in reader")
    sys.meta_path.insert(0, NoPlant())
    model = FullRecord(Grid(ROOT/"reproducibility/iekf/grid.json"))
    report = np.load(args.pmu, allow_pickle=False)
    if args.ledger:
        result = audit_ledger(model, report, read(args.ledger))
    else:
        from cli.fault_site_trial import FREEZE, LOCK, verify
        from cli.iekf_trial import digest
        verify()
        lock = read(LOCK)
        if lock["freeze"] != digest(FREEZE):
            raise ValueError("calibration and freeze differ")
        if args.pair:
            from cli.fault_pair_read import pair_read
            result = pair_read(model, report, lock["centroids"], args.bus8_start)
        else:
            result = cert.physical_scores(model, report, audit=args.audit)
            result["set"] = cert.site_set(result, lock["cutoff"])
    args.output.mkdir(parents=True, exist_ok=False)
    if args.pair:
        from scipy.special import expit
        probability = np.full((39, 39, 8), np.nan)
        if "full" in result:
            for bus, direction in ((23, -1), (35, 1)):
                probability[bus-1, bus-1, 1] = expit(direction * result["full"])
                probability[bus-1, bus-1, 0] = expit(-direction * result["full"])
        np.savez_compressed(args.output/"tensor.npz", physical_probability=probability, sites=result["sites"])
    elif not args.ledger:
        lower, upper = tensor_intervals(result)
        np.savez_compressed(args.output/"tensor.npz", lower=lower, upper=upper, sites=result["set"])
    write(args.output/"decision.json", result)


if __name__ == "__main__":
    main()
