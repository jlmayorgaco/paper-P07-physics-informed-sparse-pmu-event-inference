"""Audit the single-shunt jump geometry on the static IEEE-39 case. Prints JSON."""
import json
from pathlib import Path
import sys

import numpy as np
from scipy.linalg import solve
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from models.iekf_grid import Grid, NORMAL, PMUS, rectangular
from models.iekf_reader import diff
from models.research_corotating_grid import CorotatingGrid
from models.research_switch_location import SwitchLocation


TOL = 1.e-10
PAIRS = ((22, 35), (23, 36), (23, 35))


def tangent(grid):
    admittance = grid.y.copy()
    admittance[grid.gb, grid.gb] += 1 / grid.z
    pq_slope = np.diag(-grid.load.conj() / grid.v0.conj() ** 2)
    conjugate = np.r_[np.ones(grid.n), -np.ones(grid.n)]
    return rectangular(admittance) + rectangular(pq_slope) * conjugate


def subspaces(grid, kcl, operator):
    # Each pair of columns gives the observed response to a unit real/imaginary
    # nodal current injection. The unknown fault-current amplitude is unconstrained.
    gain = solve(kcl.T, rectangular(operator).T).T
    result = []
    for b in range(grid.n):
        columns = gain[:, [b, grid.n + b]]
        q, r = np.linalg.qr(columns, mode="reduced")
        if np.linalg.matrix_rank(r) != 2:
            raise ArithmeticError(f"Rank deficient injection at BUS{b+1}.")
        result.append(q)
    return result


def angles(q1, q2):
    # More accurate near coincident subspaces than sqrt(1-cos(angle)**2).
    sine = np.linalg.svd(q2 - q1 @ (q1.T @ q2), compute_uv=False)
    return dict(sin_min=float(sine[-1]), sin_max=float(sine[0]))


def equivalence(bases):
    n = len(bases)
    distance = np.zeros((n, n))
    for i, qi in enumerate(bases):
        for j in range(i):
            distance[i, j] = distance[j, i] = angles(qi, bases[j])["sin_max"]
    same = distance < TOL
    groups = sorted({tuple(np.flatnonzero(row) + 1) for row in same})
    if sum(map(len, groups)) != n:
        raise ArithmeticError("Tolerance does not define disjoint equivalence classes.")
    return dict(classes=len(groups),
                groups=[[int(b) for b in group] for group in groups if len(group) > 1],
                max_within=float(np.max(distance[same])),
                min_between=float(np.min(distance[~same])),
                selected_pairs={f"{i}-{j}": angles(bases[i-1], bases[j-1]) for i, j in PAIRS})


def states(grid):
    rng = np.random.default_rng(2026121012)
    scales = np.repeat([.15, .003, .04, .04], grid.g)
    return [grid.x0.copy(), *(grid.x0 + rng.normal(size=len(scales)) * scales for _ in range(2))]


def jump_residuals(grid, operators, bases):
    worst = dict.fromkeys(operators, 0.)
    count = 0
    for base in states(grid):
        for angle in (0., .91, 2.9):
            x = base.copy()
            x[:grid.g] += angle
            v0 = grid.electrical(x, grid.mode(NORMAL))[1]
            for b in range(1, grid.n+1):
                vb = grid.electrical(x, grid.mode((1, b, b)))[1]
                for name, operator in operators.items():
                    y = operator @ (vb - v0)
                    vector = np.r_[y.real, y.imag]
                    q = bases[name][b-1]
                    residual = vector - q @ (q.T @ vector)
                    worst[name] = max(worst[name], float((residual @ residual) / (vector @ vector)))
                count += 1
    return dict(fixed_state_shunts=count, max_relative_squared_residual=worst)


def rotation_audit(grid):
    branch = tuple(sorted(grid.stamps))[0]
    modes = [NORMAL, (1, 23, 23), (1, 35, 35), (2, *branch),
             (3, 35, 35), (4, 8, 8), (7, 2, 2)]
    step = 1.e-6
    d = 4*grid.g
    columns = np.r_[0:grid.g, 3*grid.g:d]
    worst = dict(V_equivariance_pu=0., Pe_invariance_pu=0., flow_invariance=0.,
                 JV_relative_frobenius=0., JF_relative_frobenius=0., JH_relative_frobenius=0.)
    for base in states(grid):
        for key in modes:
            mode = grid.mode(key)
            e0, v0, _ = grid.electrical(base, mode)
            pe0 = (e0 * ((e0-v0[grid.gb])/grid.z).conj()).real
            f0 = grid.flow(base, mode)[0]
            for alpha in (-2.7, -.45, .91, 2.9):
                x = base.copy()
                x[:grid.g] += alpha
                e, v, jv = grid.electrical(x, mode)
                pe = (e * ((e-v[grid.gb])/grid.z).conj()).real
                f, jf = grid.flow(x, mode)
                _, jh = grid.measure(x, mode)
                observed = dict(V_equivariance_pu=np.max(abs(v - np.exp(1j*alpha)*v0)),
                                Pe_invariance_pu=np.max(abs(pe-pe0)),
                                flow_invariance=np.max(abs(f-f0)))
                num_v, num_f, num_h = [], [], []
                for j, direction in enumerate(step*np.eye(d)):
                    xp, xm = x+direction, x-direction
                    if j in columns:
                        num_v.append((grid.electrical(xp, mode)[1] -
                                      grid.electrical(xm, mode)[1])/(2*step))
                    num_f.append((grid.flow(xp, mode)[0] - grid.flow(xm, mode)[0])/(2*step))
                    num_h.append(diff(grid.measure(xp, mode)[0], grid.measure(xm, mode)[0])/(2*step))
                for name, num, jac in (("JV", num_v, jv), ("JF", num_f, jf), ("JH", num_h, jh)):
                    observed[name+"_relative_frobenius"] = np.linalg.norm(np.asarray(num).T-jac)/np.linalg.norm(jac)
                for name, value in observed.items():
                    worst[name] = max(worst[name], float(value))
    return dict(modes=modes, states=3, rotations=4, centered_difference_step=step, worst=worst)


def main():
    path = ROOT / "reproducibility/iekf/grid.json"
    case = json.loads(path.read_text())
    grid = Grid(path)
    kcl = tangent(grid)
    pick = np.eye(grid.n)[grid.pb]
    # Both normalized phasors are dimensionless. Nonsingular channel rescalings
    # preserve equality of subspaces, but in general change the principal angles.
    if np.any(np.abs(grid.i0) < 1.e-8):
        raise ArithmeticError("Reference terminal current too small for relative scaling.")
    voltage = pick / grid.v0[grid.pb, None]
    current = grid.terminal / grid.i0[:, None]
    operators = dict(voltage_pu=pick, relative_voltage=voltage,
                     relative_voltage_current=np.vstack((voltage, current)))
    bases = {name: subspaces(grid, kcl, op) for name, op in operators.items()}
    production = SwitchLocation(grid).bases
    same_reader = max(angles(a, b)["sin_max"] for a, b in zip(production, bases["voltage_pu"], strict=True))
    if same_reader >= TOL:
        raise ArithmeticError("Static voltage projector differs from the frozen switch reader.")
    by_terminal = []
    for ix, pmu in enumerate(PMUS):
        operator = np.vstack((voltage, current[[ix]]))
        summary = equivalence(subspaces(grid, kcl, operator))
        terminal = case["pmu"][ix]
        by_terminal.append(dict(pmu=pmu, line=grid.meter_line[ix], terminal=int(terminal["terminal"]),
                                classes=summary["classes"], selected_pairs=summary["selected_pairs"]))
    audit = dict(case="IEEE-39", tolerance=TOL, seed=2026121012, production_voltage_error=same_reader,
                 operators={name: equivalence(q) for name, q in bases.items()},
                 one_added_current=by_terminal, jump_check=jump_residuals(grid, operators, bases),
                 corotating_check=rotation_audit(CorotatingGrid(path)))
    print(json.dumps(audit, indent=2, allow_nan=False))


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
