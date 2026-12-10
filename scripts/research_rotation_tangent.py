"""Retrospective audit of common-angle equivariance in the P07 reduced grid."""
import argparse
import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.fault_pair_read import pair_read
from models.forensic_sweep import FullRecord
from models.iekf_grid import DT, NORMAL, Grid
from models.minimax_sites import PARAMETERS, PlantModes, observed, trajectory
from models.research_corotating_grid import CorotatingGrid

GRID = ROOT / "reproducibility" / "iekf" / "grid.json"
MINIMAX = ROOT / "reproducibility" / "minimax_sites"
PAIR = ROOT / "reproducibility" / "fault_site_certificate"


def invariance_check(grid):
    alpha = 0.4
    mode = grid.mode(NORMAL)
    x = grid.x0.copy()
    x[:grid.g] += np.linspace(-0.07, 0.03, grid.g)
    rotated = x.copy()
    rotated[:grid.g] += alpha
    _, v, derivative = grid.electrical(x, mode)
    _, v_rot, _ = grid.electrical(rotated, mode)
    fd_maximum = 0.0
    for j, index in enumerate([*range(grid.g), *range(3 * grid.g, 4 * grid.g)]):
        displacement = np.zeros_like(x)
        displacement[index] = 1.0e-6
        difference = (grid.electrical(x + displacement, mode)[1]
                      - grid.electrical(x - displacement, mode)[1]) / 2.0e-6
        fd_maximum = max(fd_maximum, float(np.max(abs(difference - derivative[:, j]))))
    return {
        "angle_rad": alpha,
        "voltage_max_equivariance_error_pu": float(np.max(abs(v_rot - np.exp(1j * alpha) * v))),
        "flow_max_invariance_error": float(np.max(abs(grid.flow(rotated, mode)[0] - grid.flow(x, mode)[0]))),
        "voltage_jacobian_max_central_difference_error": fd_maximum,
    }


def open_loop_before_fault(grid, substeps, comparisons):
    model = PlantModes(grid, 11, np.zeros(4))
    x = grid.x0.copy()
    dt = DT / substeps
    for k in range(-150, 0):
        mode = model.mode(k, "bus8")
        for _ in range(substeps):
            f = grid.flow(x, mode)[0]
            x += dt * grid.flow(x + 0.5 * dt * f, mode)[0]
    offset = x[:grid.g] - grid.x0[:grid.g]
    balance = {}
    for name, other in comparisons.items():
        e, v, _ = other.electrical(x, other.mode(NORMAL))
        injection = np.zeros(len(v), dtype=complex)
        np.add.at(injection, other.gb, (e - v[other.gb]) / other.z)
        defect = injection - other.y @ v - np.conj(other.load / v)
        balance[name] = {"max_abs_pu": float(np.max(abs(defect))),
                         "rms_pu": float(np.sqrt(np.mean(abs(defect)**2)))}
    return {
        "max_abs_rotor_displacement_rad": float(np.max(abs(offset))),
        "max_abs_speed_deviation_pu": float(np.max(abs(x[grid.g:2*grid.g]))),
        "inertia_weighted_mean_displacement_rad": float(np.average(offset, weights=grid.mass)),
        "max_relative_rotor_displacement_rad": float(np.ptp(offset)),
        "exact_pq_current_balance_at_this_state": balance,
    }


def open_loop_geometry(grid, estimator, test_samples):
    transform = np.asarray(estimator["transform"])
    buses = sorted(map(int, estimator["contexts"]["bus8"]["sites"]))
    signatures_by_context = {"isolated": [], "bus8": []}
    shifts = []
    empirical = []
    for bus in buses:
        signatures = {}
        for context in ("isolated", "bus8"):
            signatures[context] = transform @ trajectory(grid, bus, context, np.zeros(PARAMETERS))
            signatures_by_context[context].append(signatures[context])
        shifts.append(signatures["bus8"] - signatures["isolated"])
        sites = estimator["contexts"]
        empirical.append(np.array(sites["bus8"]["sites"][str(bus)]["centroid"])
                         - sites["isolated"]["sites"][str(bus)]["centroid"])
    shifts = np.asarray(shifts)
    forced = {}
    for context, centers in signatures_by_context.items():
        pair_correct, site_correct, records = 0, 0, 0
        for row, feature in test_samples:
            if row["context"] != context:
                continue
            records += 1
            i = buses.index(row["bus"])
            distance = np.linalg.norm(np.asarray(centers) - feature, axis=1)
            site_correct += int(np.argmin(distance) == i)
            for j in range(len(buses)):
                if j != i:
                    pair_correct += int((distance[i], i) < (distance[j], j))
        forced[context] = {"pair_correct": pair_correct, "pairs": records * (len(buses) - 1),
                           "six_site_correct": site_correct, "records": records}
    return {
        "mean_physical_shift_norm": float(np.linalg.norm(shifts.mean(axis=0))),
        "rms_error_vs_empirical_site_shifts": float(np.sqrt(np.mean(np.sum((shifts - empirical)**2, axis=1)))),
        "nearest_physical_center": forced,
    }


def pair_results(grid, ids, protocol):
    model = FullRecord(grid)
    anchors = json.loads((PAIR / "calibration.json").read_text())["centroids"]
    by_id = {row["id"]: row for row in protocol["records"]}
    rows = []
    for context, filename in (("isolated", "test_pmu.zip"), ("bus8", "context_pmu.zip")):
        start = protocol["load_clock"] + 1 if context == "bus8" else None
        with zipfile.ZipFile(PAIR / filename) as archive:
            for record in ids:
                report = np.load(io.BytesIO(archive.read(record + ".npy")), allow_pickle=False)
                result = pair_read(model, report, anchors, start)
                rows.append({"context": context, "id": record, "actual_site": by_id[record]["bus"],
                             "log_odds_35_over_23": {k: float(result[k]) for k in ("active", "after", "full")},
                             "published_set_from_archived_rule": result["sites"]})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-pairs", action="store_true", help="compare all 16 parents in each context")
    args = parser.parse_args()
    estimator = json.loads((MINIMAX / "estimator.json").read_text())
    design = json.loads((MINIMAX / "design.json").read_text())
    transform = np.asarray(estimator["transform"])
    test_samples = []
    with zipfile.ZipFile(MINIMAX / "test_pmu.zip") as archive:
        for row in design["rows"]:
            if row["split"] == "test":
                report = np.load(io.BytesIO(archive.read(f"pmu/{row['id']}.npy")), allow_pickle=False)
                test_samples.append((row, transform @ observed(report)[1]))
    protocol = json.loads((PAIR / "context_freeze.json").read_text())
    ids = [row["id"] for row in protocol["records"]] if args.all_pairs else ["80cf1d358278852b"]
    result = {"status": "retrospective diagnostic using previously graded records"}
    grids = {"fixed_tangent": Grid(GRID), "rotating_tangent": CorotatingGrid(GRID)}
    for name, grid in grids.items():
        result[name] = {
            "local_identity_and_jacobian": invariance_check(grid),
            "open_loop_prior_load": {k: open_loop_before_fault(grid, k, grids) for k in (1, 16)},
            "open_loop_geometry": open_loop_geometry(grid, estimator, test_samples),
            "filtered_replay": pair_results(grid, ids, protocol),
        }
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
