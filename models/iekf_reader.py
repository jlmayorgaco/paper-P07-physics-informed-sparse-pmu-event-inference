"""Offline screened multiple-model IEKF using only the static case and PMU reports."""
from itertools import product

import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.special import logsumexp

from models.forensic_onset import neighborhood, profile_curve
from models.iekf_grid import DURATION, NORMAL, PMUS


BEFORE, AFTER, SEPARATION, RADIUS = 10, 54, 100, 5
AR = .8


def diff(a, b):
    z = np.array(a - b).reshape(-1, 8, 4)
    z[:, :, 1] = (z[:, :, 1] + np.pi) % (2*np.pi) - np.pi
    z[:, :, 3] = (z[:, :, 3] + 180) % 360 - 180
    return z.reshape(np.shape(a))


def innovations(values):
    out = values.copy()
    out[1:] -= AR * values[:-1]
    return out


class Reader:
    def __init__(self, grid):
        self.grid = grid
        self.normal = grid.mode(NORMAL)
        self.y0 = grid.measure(grid.x0, self.normal)[0]
        self.q = np.diag(np.repeat([.00008, .000003, .0008, .00012], grid.g)**2)
        self.p0 = np.diag(np.repeat([.008, .0004, .05, .005], grid.g)**2)
        self.sd = np.tile([.0025, .003, 6., .35], 8)
        self.templates = {}
        for key in grid.catalogue():
            active = grid.mode(key)
            x = grid.x0.copy()
            values = np.zeros((BEFORE + AFTER, 32))
            for k in range(AFTER):
                mode = active if k < DURATION[key[0]] else self.normal
                values[k+BEFORE] = diff(grid.measure(x, mode)[0], self.y0)
                x, _ = grid.step(x, mode)
            self.templates[key] = innovations(values)

    def screen(self, observed, mask, sd, first):
        values = innovations(diff(observed, self.y0)) / sd
        usable = mask.copy()
        usable[0] = False
        usable[1:] &= mask[:-1]
        curves = {key: profile_curve(values, usable, shape/sd, BEFORE, first)
                  for key, shape in self.templates.items()}
        groups = []
        for _ in range(2):
            group = neighborhood(curves, groups[0][0] if groups else None, SEPARATION,
                                 RADIUS, len(curves))
            if group is None:
                break
            anchor, ranked = group
            # Screen times only. Enumerate every asset with finite support at the anchor.
            groups.append((anchor, sorted((row[1], row[2]) for row in ranked)))
        return sorted(groups)

    def update(self, prior, cov, y, valid, sd, mode):
        if not valid.any():
            return prior, cov, 0.
        x = prior
        var = sd[valid]**2
        for iteration in range(3):
            predicted, h = self.grid.measure(x, mode)
            h = h[valid]
            err = diff(y, predicted)[valid]
            hp = h @ cov
            s = hp @ h.T + np.diag(var)
            factor = cho_factor(s, lower=True, check_finite=False)
            gain = cho_solve(factor, hp, check_finite=False).T
            if iteration == 0:
                energy = err @ cho_solve(factor, err, check_finite=False)
                evidence = -.5*(energy + 2*np.log(np.diag(factor[0])).sum()
                                 + len(err)*np.log(2*np.pi))
            new = prior + gain @ (err + h @ (x-prior))
            if np.max(abs(new-x)) < 1e-7:
                x = new
                break
            x = new
        # Joseph covariance for the final linear subproblem, fixed original prior.
        rem = self.grid.eye - gain @ h
        post = rem @ cov @ rem.T + (gain * var) @ gain.T
        return x, .5*(post+post.T), float(evidence)

    def advance(self, state, y, mask, sd, mode, scale):
        x, p, score = self.update(*state, y, mask, sd, mode)
        new, f = self.grid.step(x, mode)
        return (new, f @ p @ f.T + self.q*scale**2), score

    def infer(self, reports):
        if reports.ndim != 3 or reports.shape[1:] != (8, 5):
            raise ValueError("expected time x eight PMUs x five fields")
        if not np.isin(reports[..., 4], (0., 1.)).all():
            raise ValueError("invalid reporting flag")
        mask = np.repeat(reports[..., 4] == 1, 4, axis=1)
        y = np.where(mask, reports[..., :4].reshape(-1, 32), 0.).astype(float)
        if not np.isfinite(y).all():
            raise ValueError("invalid observed phasor")
        present = np.flatnonzero(mask.any(axis=1))
        n = len(reports)
        if len(present) == 0:
            raise ValueError("record has no available PMU observations")
        first = int(present[0])
        # Estimate diagonal noise scale from the first 32 reports after restoration.
        sd = self.sd.copy()
        for c in range(32):
            valid = mask[first:first+32, c]
            z = np.diff(y[first:first+32, c])[valid[1:] & valid[:-1]]
            if len(z) >= 8:
                sd[c] = max(sd[c], 1.4826*np.median(abs(z-np.median(z)))/np.sqrt(2))
        groups = self.screen(y, mask, sd, first) if n-first >= BEFORE+AFTER else []
        if not groups:
            raise ValueError("no complete observable screening window")
        # A measured electrical jump increases uncertainty of the NEXT state for all modes.
        scale = np.ones(n)
        steps = diff(y[1:], y[:-1])/sd
        for k in range(first+1, n):
            both = mask[k] & mask[k-1]
            shock = np.sqrt(np.mean(steps[k-1, both]**2)) if both.any() else 0.
            scale[k] = min(40., max(1., .93*scale[k-1], 2.*shock))
        state = (self.grid.x0.copy(), self.p0.copy())
        windows = []
        cursor = first
        for anchor, candidates in groups:
            lo = min(t for t, _ in candidates)
            hi = min(n, anchor+AFTER)
            for k in range(cursor, lo):
                state, _ = self.advance(state, y[k], mask[k], sd, self.normal, scale[k])
            rows, ends = [], []
            for onset, key in [(lo, NORMAL), *candidates]:
                branch, ll = state, 0.
                for k in range(lo, hi):
                    active = key != NORMAL and onset <= k < onset + DURATION[key[0]]
                    mode = self.grid.mode(key) if active else self.normal
                    branch, inc = self.advance(branch, y[k], mask[k], sd, mode, scale[k])
                    ll += inc
                # One unit of prior expected onsets per record, uniform asset-time mass.
                odds = 1 / (max(n-first, 1) * len(self.templates))
                rows.append(dict(key=list(key), onset=onset, log_weight=ll+(np.log(odds) if key != NORMAL else 0.)))
                ends.append(branch)
            logs = np.array([r["log_weight"] for r in rows])
            if not np.isfinite(logs).all():
                raise ArithmeticError("nonfinite candidate evidence")
            for row, logp in zip(rows, logs-logsumexp(logs), strict=True):
                row["log_probability"] = float(logp)
            winner = int(np.argmax(logs))
            windows.append(dict(anchor=anchor, start=lo, stop=hi, winner=winner, candidates=rows))
            state, cursor = ends[winner], hi
        for k in range(cursor, n):
            state, _ = self.advance(state, y[k], mask[k], sd, self.normal, scale[k])
        gaps = []
        for c, bus in enumerate(PMUS):
            # Initial common recorder blackout lies outside the observation interval.
            missing = ~mask[first:, 4*c]
            edges = np.flatnonzero(np.diff(np.r_[False, missing, False])) + first
            gaps.extend(dict(code=5, i=bus, j=bus, onset=int(a), end=int(b))
                        for a, b in zip(edges[::2], edges[1::2], strict=True))
        selected = [w["candidates"][w["winner"]] for w in windows]
        result = dict(first=first, stop=n, sd=sd.tolist(), windows=windows, observed_gaps=gaps,
                      calls=episodes(selected, gaps), state_mean=state[0].tolist(),
                      state_covariance=state[1].tolist(), pf_error=self.grid.pf_error)
        return result, project(windows, gaps)


def episodes(rows, gaps):
    pending = list(gaps)
    calls = []
    for row in rows:
        code, i, j = row["key"]
        if code == 0:
            continue
        t = row["onset"]
        call = dict(code=code, i=i, j=j, onset=t, end=t+DURATION[code])
        paired = [g for g in pending if code == 3 and abs(g["onset"]-t) <= 8]
        if paired:
            gap = min(paired, key=lambda g: (abs(g["onset"]-t), g["i"]))
            pending.remove(gap)
            call.update(code=6, pmu=gap["i"], onset=min(t, gap["onset"]), end=max(call["end"], gap["end"]))
        calls.append(call)
    return sorted(calls + pending, key=lambda c: (c["onset"], c["code"]))


def project(windows, gaps):
    # Conditional product of local posteriors, with previous MAP state carried forward.
    histories = []
    for rows in product(*(w["candidates"] for w in windows)):
        calls = episodes(rows, gaps)
        cells = {(c["i"]-1, c["j"]-1, c["code"]) for c in calls}
        pairs = {(c["i"]-1, PMUS.index(c["pmu"])) for c in calls if c["code"] == 6}
        histories.append((sum(r["log_probability"] for r in rows), cells, pairs, len(calls)))
    tensor = np.full((39, 39, 8), np.nan)
    mixed = np.full((39, 8), np.nan)
    cells = set().union(*(r[1] for r in histories))

    def mass(values):
        return min(0., float(logsumexp(values)))

    for cell in cells:
        tensor[cell] = mass([ll for ll, present, _, _ in histories if cell in present])
    for i, j in {cell[:2] for cell in cells}:
        tensor[i, j, 0] = mass([ll for ll, present, _, _ in histories
                               if all(cell[:2] != (i, j) for cell in present)])
    for pair in set().union(*(r[2] for r in histories)):
        mixed[pair] = mass([ll for ll, _, present, _ in histories if pair in present])
    count = [mass([ll for ll, _, _, k in histories if k == n])
             for n in range(max(r[3] for r in histories)+1)]
    return dict(probability=np.exp(tensor), log_probability=tensor,
                mixed_probability=np.exp(mixed), count_probability=np.exp(count),
                bus_ids=np.arange(1, 40), pmu_ids=np.array(PMUS))
