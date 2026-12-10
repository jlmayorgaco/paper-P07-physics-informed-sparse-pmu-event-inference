"""Retrospective ablation of terminal-voltage feedback into the reduced EMF state."""
import argparse
import hashlib
from importlib.metadata import distribution
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import zipfile

import numpy as np
from openpyxl import load_workbook
from scipy.linalg import cho_factor, cho_solve
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.fault_pair_read import pair_read
from models.fault_site_certificate import locate_drop
from models.forensic_sweep import FullRecord, inputs
from models.iekf_grid import DURATION, Grid, NORMAL
from models.iekf_reader import Reader, diff

CASE = ROOT / "reproducibility/iekf/grid.json"
ARCHIVE = ROOT / "reproducibility/fault_site_certificate"


class FieldResponse(Grid):
    """Static proportional AVR surrogate about the common pre-event equilibrium.

    Add KA*(|V0|-|Vg|)/(Td10*|E0|) to dxi/dt. This is a local reduction
    with fixed regulator gain. It omits AVR transients, limits, PSS, and the
    d-axis current feedback of the full machine; the governor is unchanged.
    """
    def __init__(self, workbook):
        super().__init__(CASE)
        static_case = json.loads(CASE.read_text())
        if hashlib.sha256(workbook.read_bytes()).hexdigest() != static_case["workbook_sha256"]:
            raise ValueError("static workbook differs from the case used by the P07 reader")
        book = load_workbook(workbook, read_only=True, data_only=True)
        try:
            def rows(name):
                records = book[name].iter_rows(values_only=True)
                header = next(records)
                return [dict(zip(header, row)) for row in records]
            exciters = {r["syn"]: r for r in rows("IEEEX1") if r["u"] == 1}
            machines = {r["idx"]: r for r in rows("GENROU") if r["u"] == 1}
            order = [r["idx"] for r in static_case["GENROU"]]
            self.gain = np.array([exciters[g]["KA"]/machines[g]["Td10"] for g in order]) / abs(self.e0)
        finally:
            book.close()

    def flow(self, x, mode):
        f, jac = super().flow(x, mode)
        _, voltage, derivative = self.electrical(x, mode)
        terminal = voltage[self.gb]
        if np.any(abs(terminal) < 1.e-8):
            raise ValueError("terminal voltage magnitude is outside the differentiable domain")
        magnitude_jac = np.real((terminal.conj()/abs(terminal))[:, None] * derivative[self.gb])
        field = slice(3*self.g, 4*self.g)
        f[field] += self.gain * (abs(self.v0[self.gb]) - abs(terminal))
        correction = -self.gain[:, None] * magnitude_jac
        jac[field, :self.g] += correction[:, :self.g]
        jac[field, field] += correction[:, self.g:]
        return f, jac


def check(grid, original):
    x = grid.x0 + np.random.default_rng(67513).normal(0, .003, 4*grid.g)
    error = 0.
    for key in (NORMAL, (4, 8, 8), (1, 23, 23), (1, 35, 35)):
        mode = grid.mode(key)
        f, j = grid.flow(x, mode)
        f0, j0 = original.flow(x, original.mode(key))
        np.testing.assert_array_equal(f[:3*grid.g], f0[:3*grid.g])
        np.testing.assert_array_equal(j[:3*grid.g], j0[:3*grid.g])
        for v in np.eye(len(x)):
            fd = (grid.flow(x + 1.e-6*v, mode)[0] - grid.flow(x - 1.e-6*v, mode)[0])/2.e-6
            error = max(error, float(np.max(abs(j@v - fd))))
    if error > 1.e-6:
        raise ArithmeticError(f"flow Jacobian failed: {error}")
    eq = np.max(abs(grid.flow(grid.x0, grid.mode(NORMAL))[0]))
    if eq > 1.e-7:
        raise ArithmeticError(f"equilibrium drift: {eq}")
    return dict(jacobian_max_error=error, equilibrium_max_abs=float(eq),
                gain_min=float(grid.gain.min()), gain_max=float(grid.gain.max()))


def marginal_score(residual, covariance, valid):
    indices = np.flatnonzero(valid)
    if not len(indices):
        return 0.
    factor = cho_factor(covariance[np.ix_(indices, indices)], lower=True)
    e = residual[indices]
    return -.5*(e@cho_solve(factor, e) + 2*np.log(factor[0].diagonal()).sum()
                + len(indices)*np.log(2*np.pi))


def channel_contributions(model, report, start, sign):
    reader, grid = model.reader, model.reader.grid
    first, y, mask, sd, scale, _ = inputs(reader, report)
    onset = locate_drop(report) - first
    end = onset + DURATION[1]
    voltage_cols = np.tile([True, True, False, False], 8)
    load = (4, 8, 8)
    prior = (grid.x0, reader.p0)
    for k in range(onset):
        x, p = prior
        in_load = start is not None and start <= first+k < start+DURATION[4]
        if start is not None and first+k == start+DURATION[4]:
            b = model.clearance[load]
            p = p+b@b.T
        mode = grid.mode(load) if in_load else reader.normal
        prior, _ = reader.advance((x, p), y[k], mask[k], sd, mode, scale[k])
    sums = {}
    for candidate in (23, 35):
        key = (1, candidate, candidate)
        x, p = prior
        phases = np.zeros((2, 3))
        for k in range(onset, len(y)):
            mode = grid.mode(key) if k < end else reader.normal
            if k == end:
                b = model.clearance[key]
                p = p+b@b.T
            pred, h = grid.measure(x, mode)
            residual = diff(y[k], pred)
            cov = h@p@h.T+np.diag(sd**2)
            lv = marginal_score(residual, cov, mask[k] & voltage_cols)
            li = marginal_score(residual, cov, mask[k] & ~voltage_cols)
            (x, p), joint = reader.advance((x, p), y[k], mask[k], sd, mode, scale[k])
            phases[int(k >= end)] += [joint, .5*(lv+joint-li), .5*(li+joint-lv)]
        sums[candidate] = phases
    relative = sign*(sums[35]-sums[23])
    np.testing.assert_allclose(relative[:, 0], relative[:, 1:].sum(axis=1), atol=1e-7)
    return {p: dict(zip(("joint", "voltage", "current"), v, strict=True))
            for p, v in zip(("active", "after"), relative, strict=True)}


def replay(grid, blocks, channels):
    original = Grid(CASE)
    baseline = FullRecord(original)
    if channels:
        out = {"method": "two-group symmetric decomposition of joint predictive log odds; "
                         "original reader; scores oriented toward the true site", "rows": []}
    else:
        metadata = check(grid, original)
        # Hold the clearance covariance and all scoring choices fixed in the ablation.
        model = SimpleNamespace(clearance=baseline.clearance, reader=Reader(grid))
        out = {"method": "voltage feedback only, retrospective; no parameter fitting",
               "checks": metadata, "rows": []}
    design = json.loads((ARCHIVE / "context_freeze.json").read_text())
    centroids = json.loads((ARCHIVE / "calibration.json").read_text())["centroids"]
    for arm, zipname, reference in (("isolated", "test_pmu.zip", "test_results.json"),
                                    ("bus8", "context_pmu.zip", "context_results.json")):
        old = {r["id"]: r for r in json.loads((ARCHIVE / reference).read_text())["rows"]}
        start = design["load_clock"]+1 if arm == "bus8" else None
        with zipfile.ZipFile(ARCHIVE / zipname) as archive:
            for parent in design["records"]:
                if parent["pair"] not in blocks:
                    continue
                rid, bus = parent["id"], parent["bus"]
                sign = 1 if bus == 35 else -1
                observation = np.load(io.BytesIO(archive.read(rid + ".npy")), allow_pickle=False)
                row = old[rid] if arm == "isolated" else old[rid]["uncertain"]
                # Archived scores use positive values to mean evidence for the true site.
                rowout = dict(context=arm, id=rid, block=parent["pair"], bus=bus,
                              baseline={phase: row[phase] for phase in ("active", "after", "full")})
                if channels:
                    split = channel_contributions(baseline, observation, start, sign)
                    for phase in ("active", "after"):
                        np.testing.assert_allclose(split[phase]["joint"], row[phase], rtol=1.e-8, atol=1.e-6)
                    rowout["channels"] = split
                else:
                    actual = pair_read(model, observation, centroids, start)
                    rowout["field"] = {phase: sign*actual[phase] for phase in ("active", "after", "full")}
                out["rows"].append(rowout)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", type=int, nargs="+", default=list(range(12, 20)))
    parser.add_argument("--channels", action="store_true", help="attribute the archived original "
                        "reader's log odds to voltage and current instead of changing field dynamics")
    parser.add_argument("--workbook", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not set(args.blocks).issubset(range(12, 20)):
        parser.error("the archived test blocks have identifiers 12 through 19")
    file = args.workbook or Path(distribution("andes").locate_file("andes/cases/ieee39/ieee39_full.xlsx"))
    with threadpool_limits(limits=1):
        result = replay(None if args.channels else FieldResponse(file), args.blocks, args.channels)
    payload = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as file:
            file.write(payload)
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
