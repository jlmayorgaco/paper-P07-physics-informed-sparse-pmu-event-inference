"""Predict unseen source signatures by harmonic continuation of a physical model discrepancy."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

import numpy as np
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.iekf_trial import digest, read, write
from cli.research_site_atlas import CASE, DEST, FREEZE, blind_switch, observed
from models.iekf_grid import DURATION, Grid, NORMAL
from models.fault_site_certificate import phase_features
from models.research_corotating_grid import CorotatingGrid

LOCK = DEST / "transfer_protocol.json"
COEFFICIENTS = DEST / "transfer_models.npz"
SEAL = DEST / "transfer_predictions.json"
SEEN = np.arange(0, 39, 2)
UNSEEN = np.arange(1, 39, 2)
METHODS = ("fixed_physics", "rotated_physics", "graph_only", "graph_and_physics")
SOURCES = ("cli/research_atlas_transfer.py", "cli/research_site_atlas.py",
           "models/research_corotating_grid.py", "models/iekf_grid.py",
           "models/fault_site_certificate.py", "models/research_switch_location.py")


def hashes():
    return {p: hashlib.sha256((ROOT / p).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for p in SOURCES}


def freeze():
    write(LOCK, dict(atlas_freeze=digest(FREEZE), sources=hashes(),
          calibration_buses=(SEEN + 1).tolist(), challenge_buses=(UNSEEN + 1).tolist(),
          goal="Same single-shunt detector and onset for all methods, blind to site/context. Search all 39. "
               "Even buses have no labelled template in training. Compare fixed and corotating nominal physics "
               "with graph-only harmonic interpolation of odd-bus templates and harmonic interpolation of the "
               "discrepancy around the corotating model. No fitted bandwidth or validation tuning. "
               "Weight each graph edge by the mean magnitude of both off-diagonal Y-bus entries. "
               "Compare mean squared error in each of the existing active and recovery features and sum equally. "
               "Score points by known vs unseen asset and context. Independent full-supervision comparison uses "
               "the previously frozen atlas reader in the same cohort. A failed detection has zero source accuracy. "
               "Theoretical unique harmonic extension supposes connected positive-weight graph and anchored component."))


def nominal(grid, bus):
    mode = grid.mode((1, bus, bus))
    normal = grid.mode(NORMAL)
    state = grid.x0.copy()
    reports = np.ones((87, 8, 5))
    for t in range(87):
        active = mode if 12 <= t < 12 + DURATION[1] else normal
        reports[t, :, :4] = grid.measure(state, active)[0].reshape(8, 4)
        state, _ = grid.step(state, active)
    active, recovery = phase_features(reports, 12)
    return np.r_[active, recovery]


def harmonic(laplacian, boundary):
    extension = np.empty((39, boundary.shape[1]))
    extension[SEEN] = boundary
    extension[UNSEEN] = np.linalg.solve(laplacian[np.ix_(UNSEEN, UNSEEN)],
                                        -laplacian[np.ix_(UNSEEN, SEEN)] @ boundary)
    return extension


def fit():
    switch = blind_switch()
    fixed, rotated = Grid(CASE), CorotatingGrid(CASE)
    bases = [np.stack([nominal(grid, b) for b in range(1, 40)]) for grid in (fixed, rotated)]
    labels = read(DEST / "reference_labels.json")
    anchors = {}
    with zipfile.ZipFile(DEST / "reference.zip") as archive:
        entries = {r["id"]: r for r in json.loads(archive.read("index.json"))}
        for rid, bus in labels.items():
            if bus - 1 not in SEEN:
                continue
            raw = archive.read(f"pmu/{rid}.npy")
            if hashlib.sha256(raw).hexdigest() != entries[rid]["sha"]:
                raise ValueError("unbound calibration observation")
            report = np.load(io.BytesIO(raw), allow_pickle=False)
            anchors[bus] = np.concatenate(phase_features(report, switch.read(report)["start"]))
    boundary = np.stack([anchors[int(i+1)] for i in SEEN])
    weights = .5 * (abs(fixed.y) + abs(fixed.y.T))
    np.fill_diagonal(weights, 0.)
    laplacian = np.diag(weights.sum(axis=1)) - weights
    graph = harmonic(laplacian, boundary)
    combined = bases[1] + harmonic(laplacian, boundary - bases[1][SEEN])
    if not np.isfinite(np.stack([*bases, graph, combined])).all():
        raise ArithmeticError("nonfinite model template bank")
    with COEFFICIENTS.open("xb") as stream:
        np.savez_compressed(stream, **dict(zip(METHODS, [*bases, graph, combined], strict=True)))
    write(DEST / "transfer_fit.json", dict(protocol=digest(LOCK), coefficients=digest(COEFFICIENTS),
          reference=digest(DEST / "reference.zip"), anchor_ids=sorted(k for k in labels if labels[k]-1 in SEEN)))


def predict():
    switch = blind_switch()
    params = read(DEST / "transfer_fit.json")
    if params["coefficients"] != digest(COEFFICIENTS) or params["protocol"] != digest(LOCK):
        raise ValueError("model no longer matches fit")
    test = DEST / "test.zip"
    rows = []
    with zipfile.ZipFile(test) as archive, np.load(COEFFICIENTS, allow_pickle=False) as bank:
        for rid, report in observed(archive):
            row = dict(id=rid)
            rows.append(row)
            if report is None:
                row["failure"] = "missing observation"
                continue
            out = switch.read(report)
            row["detected"] = out["detected"]
            if not out["detected"]:
                continue
            try:
                active, recovery = phase_features(report, out["start"])
            except ValueError as exc:
                row["failure"] = str(exc)
                continue
            for method in METHODS:
                a, r = np.split(bank[method], [len(active)], axis=1)
                loss = np.mean((a-active)**2, axis=1) + np.mean((r-recovery)**2, axis=1)
                sort = np.argsort(loss, kind="stable")
                row[method] = (sort+1).tolist()
    write(SEAL, dict(fit=digest(DEST / "transfer_fit.json"), test=digest(test), rows=rows))


def grade():
    pred = read(SEAL)
    assert pred["fit"] == digest(DEST / "transfer_fit.json") and pred["test"] == digest(DEST / "test.zip")
    truth = {r["id"]: r for r in read(DEST / "design.json")["records"] if r["stage"] == "test"}
    if set(truth) != {r["id"] for r in pred["rows"]} or len(truth) != len(pred["rows"]):
        raise ValueError("unmatched reading")
    summary = {}
    for row in pred["rows"]:
        meta = truth[row["id"]]
        bus = meta["bus"]
        group = "known" if bus % 2 else ("unseen" if bus else "control")
        key = f"{group}_{meta['context']}"
        counts = summary.setdefault(key, dict(n=0, detected=0, **{m:0 for m in METHODS}))
        counts["n"] += 1
        counts["detected"] += int(row.get("detected", False))
        for m in METHODS:
            counts[m] += int(bus > 0 and row.get(m, [0])[0] == bus)
    write(DEST / "transfer_results.json", dict(predictions=digest(SEAL), groups=summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["freeze", "fit", "predict", "grade"])
    stage = parser.parse_args().stage
    if stage != "freeze":
        lock = read(LOCK)
        if hashes() != lock["sources"] or lock["atlas_freeze"] != digest(FREEZE):
            raise ValueError("transfer specification changed")
    with threadpool_limits(limits=1):
        {"freeze":freeze, "fit":fit, "predict":predict, "grade":grade}[stage]()
