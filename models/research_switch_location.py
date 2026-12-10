"""Two-boundary voltage-only diagnostic for a single bus shunt, with a 39-site search."""
import numpy as np
from scipy.linalg import solve

from models.iekf_grid import rectangular


class SwitchLocation:
    def __init__(self, grid):
        self.reference = grid.v0[grid.pb]
        # Real tangent of Kirchhoff's balance, including Norton generators and PQ loads.
        y = grid.y.copy()
        y[grid.gb, grid.gb] += 1 / grid.z
        slope = np.diag(-grid.load.conj() / grid.v0.conj()**2)
        conjugation = np.r_[np.ones(grid.n), -np.ones(grid.n)]
        kcl = rectangular(y) + rectangular(slope) * conjugation
        pick = np.eye(2 * grid.n)[np.r_[grid.pb, grid.n + grid.pb]]
        observed_inverse = solve(kcl.T, pick.T).T
        self.bases = []
        for index in range(grid.n):
            column = observed_inverse[:, [index, grid.n + index]]
            q, r = np.linalg.qr(column, mode="reduced")
            if np.linalg.matrix_rank(r) != 2:
                raise ArithmeticError("unobservable complex source amplitude")
            self.bases.append(q)

    def scores(self, jump):
        vector = np.r_[jump.real, jump.imag]
        energy = vector @ vector
        if energy <= 0:
            raise ValueError("zero observable voltage change")
        return np.array([np.linalg.norm(vector - q @ (q.T @ vector))**2 / energy
                         for q in self.bases])

    def read(self, reports):
        if reports.ndim != 3 or reports.shape[1:] != (8, 5):
            raise ValueError("expected time x eight PMUs x five fields")
        valid = np.all(reports[:, :, 4] == 1, axis=1)
        eligible = np.flatnonzero(valid[:-1] & valid[1:]) + 1
        if not len(eligible):
            return dict(detected=False, reason="no consecutive complete frames")
        log_v = reports[:, :, 0].astype(float)
        diff = np.zeros_like(log_v)
        diff[1:] = np.diff(log_v, axis=0)
        if not np.isfinite(diff[eligible]).all():
            raise ValueError("nonfinite voltage jump")
        fall = np.sqrt(np.mean(np.maximum(-diff, 0.)**2, axis=1))
        rise = np.sqrt(np.mean(np.maximum(diff, 0.)**2, axis=1))
        start = int(eligible[np.argmax(fall[eligible])])
        later = eligible[(eligible >= start + 6) & (eligible <= start + 30)]
        if not len(later):
            return dict(detected=False, reason="no complete clearance window", start=start)
        end = int(later[np.argmax(rise[later])])
        summary = dict(start=start, end=end, fall=float(fall[start]), rise=float(rise[end]))
        if min(fall[start], rise[end]) < .015:
            return dict(summary, detected=False, reason="below voltage threshold")
        # The reporter stores V(t)/V(0). Reconstruct complex voltage in the case reference.
        v = self.reference * np.exp(log_v + 1j * reports[:, :, 1].astype(float))
        on = self.scores(v[start] - v[start-1])
        off = self.scores(v[end] - v[end-1])
        joint = on + off
        calls = [int(1 + np.argmin(score)) for score in (on, off, joint)]
        return dict(summary, detected=True, on=calls[0], off=calls[1], joint=calls[2],
                    sites=sorted(set(calls[:2])), pair=int(23 if joint[22] <= joint[34] else 35),
                    on_residual=on.tolist(), off_residual=off.tolist())
