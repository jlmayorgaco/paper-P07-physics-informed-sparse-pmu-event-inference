"""Post-score sensitivity check. A single symbolic impedance scale is profiled for all source sites."""
import json
from pathlib import Path
import sys
import zipfile

import numpy as np
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import research_site_atlas as atlas
from models.fault_site_certificate import phase_features
from models.minimax_sites import PlantModes
from models.research_corotating_grid import CorotatingGrid


def physical_signature(grid, bus, scale):
    params = np.array([0., 0., np.log(scale)/.2, np.log(scale)/.2])
    modes = PlantModes(grid, bus, params)
    reports = np.ones((87, 8, 5))
    x = grid.x0.copy()
    for j in range(len(reports)):
        h = modes.mode(j-12, "isolated")
        reports[j, :, :4] = grid.measure(x, h)[0].reshape(8, 4)
        x = grid.step(x, h)[0]
    return np.concatenate(phase_features(reports, 12))


def study():
    grid = CorotatingGrid(atlas.CASE)
    switch = atlas.blind_switch()
    scales = np.geomspace(.5, 2., 9)
    with np.load(atlas.DEST / "transfer_models.npz", allow_pickle=False) as fixed:
        correction = fixed["graph_and_physics"] - fixed["rotated_physics"]
        nominal = fixed["graph_and_physics"]
    curves = np.stack([[physical_signature(grid, b, ratio) for b in range(1, 40)] for ratio in scales])
    curves += correction[None, :, :]
    if not np.allclose(curves[4], nominal, atol=1e-8, rtol=1e-10):
        raise ArithmeticError("nominal physical model failed to nest in the curve")
    impedance = ROOT / "reproducibility/recovery_impedance_20261210"
    cases = [(atlas.DEST/"test.zip", atlas.DEST/"design.json", "nominal"),
             (impedance/"observations.zip", impedance/"design.json", "changed")]
    output = {}
    for archive_path, design_path, regime in cases:
        ranks = {}
        with zipfile.ZipFile(archive_path) as archive:
            for rid, report in atlas.observed(archive):
                ranks[rid] = []
                if report is None:
                    continue
                call = switch.read(report)
                if not call["detected"]:
                    continue
                a, r = phase_features(report, call["start"])
                left, right = np.split(curves, [len(a)], axis=2)
                score = np.mean((left-a)**2, axis=2) + np.mean((right-r)**2, axis=2)
                idx = np.argsort(score.min(axis=0), kind="stable")
                ranks[rid] = (idx+1).tolist()
        truth = {x["id"]:x for x in json.loads(design_path.read_text())["records"]}
        faults = [(i, truth[i]["bus"]) for i in ranks if truth[i]["bus"]]
        output[regime] = dict(n=len(faults), detected=sum(bool(ranks[i]) for i,b in faults),
                              top1=sum(b in ranks[i][:1] for i,b in faults),
                              top2=sum(b in ranks[i][:2] for i,b in faults),
                              rank_by_record={i:(ranks[i].index(b)+1 if ranks[i] else None) for i,b in faults})
    return dict(status="exploratory after the impedance test; same learned residual at every candidate impedance",
                scales=scales.tolist(), results=output)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        print(json.dumps(study(), indent=2))
