"""Whole-record Gaussian onset scan and nonlinear reconstruction for the P07 grid."""

from dataclasses import dataclass

import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.special import logsumexp

from models.iekf_grid import DURATION, NORMAL, PMUS
from models.iekf_reader import Reader, diff, episodes


def inputs(reader, reports):
    if reports.ndim != 3 or reports.shape[1:] != (8, 5):
        raise ValueError("expected T x 8 x 5")
    if not np.isin(reports[..., 4], (0.0, 1.0)).all():
        raise ValueError("invalid availability flag")
    mask = np.repeat(reports[..., 4] == 1, 4, axis=1)
    present = np.flatnonzero(mask.any(axis=1))
    if not len(present):
        raise ValueError("no observations")
    first = int(present[0])
    mask = mask[first:]
    y = np.where(mask, reports[first:, :, :4].reshape(-1, 32), 0.0).astype(float)
    if not np.isfinite(y).all():
        raise ValueError("nonfinite observed coordinate")
    sd = reader.sd.copy()
    change = diff(y[1:], y[:-1])
    both = mask[1:] & mask[:-1]
    for c in range(32):
        z = change[:31, c][both[:31, c]]
        if len(z) >= 8:
            sd[c] = max(sd[c], 1.4826 * np.median(abs(z - np.median(z))) / np.sqrt(2.0))
    scale = np.ones(len(y))
    for k in range(1, len(y)):
        valid = both[k - 1]
        shock = np.sqrt(np.mean((change[k - 1, valid] / sd[valid]) ** 2)) if valid.any() else 0.0
        scale[k] = min(40.0, max(1.0, 0.93 * scale[k - 1], 2.0 * shock))
    gaps = []
    for col, bus in enumerate(PMUS):
        edges = first + np.flatnonzero(np.diff(np.r_[False, ~mask[:, 4 * col], False]))
        gaps.extend(
            dict(code=5, i=bus, j=bus, onset=int(a), end=int(b))
            for a, b in zip(edges[::2], edges[1::2], strict=True)
        )
    return first, y, mask, sd, scale, gaps


@dataclass
class Forcing:
    keys: list
    b: np.ndarray
    d: np.ndarray


def forcings(reader, A, C):
    """Finite electrical forcing; free recovery extends to the end of the file."""
    g = reader.grid
    groups, clearance = [], {}
    for duration in sorted(set(DURATION.values())):
        keys = [key for key in reader.templates if DURATION[key[0]] == duration]
        b = np.zeros((duration, len(A), len(keys)))
        d = np.zeros((duration, len(C), len(keys)))
        for i, key in enumerate(keys):
            mode = g.mode(key)
            x = g.x0.copy()
            for age in range(duration):
                z = x - g.x0
                d[age, :, i] = diff(g.measure(x, mode)[0], reader.y0) - C @ z
                after, _ = g.step(x, mode)
                b[age, :, i] = after - g.x0 - A @ z
                x = after
            # Uncertain swing displacement and internal-voltage response at clearance.
            delta = x - g.x0
            swing = delta.copy()
            swing[: g.g] -= np.average(swing[: g.g], weights=g.mass)
            active = g.electrical(x, mode)[1][g.gb]
            restored = g.electrical(x, reader.normal)[1][g.gb]
            flux = np.zeros((len(x), g.g))
            flux[3 * g.g :] = np.diag(np.log(abs(active / restored)))
            clearance[key] = 0.5 * np.column_stack((swing, flux))
        groups.append(Forcing(keys, b, d))
    return groups, clearance


class GaussianSweep:
    """Exact fixed-amplitude single-onset log likelihood in the affine surrogate."""

    def __init__(self, A, C, P, Q, sd, scale, y, mask):
        self.A, self.C = A, C
        t, m = y.shape
        n = len(A)
        self.F = np.empty((t, n, n))
        self.U = np.zeros((t, n, m))
        self.prec = np.zeros((t, m, m))
        self.e = np.zeros_like(y)
        x = np.zeros(n)
        for k, valid in enumerate(mask):
            h = C[valid]
            if valid.any():
                hp = h @ P
                s = hp @ h.T + np.diag(sd[valid] ** 2)
                w = cho_solve(cho_factor(s, lower=True), np.eye(len(h)))
                gain = hp.T @ w
                self.prec[k][np.ix_(valid, valid)] = w
                self.e[k, valid] = y[k, valid] - h @ x
                self.U[k][:, valid] = A @ gain
                x += gain @ self.e[k, valid]
                rem = np.eye(n) - gain @ h
                P = rem @ P @ rem.T + (gain * sd[valid] ** 2) @ gain.T
            x = A @ x
            P = A @ P @ A.T + Q * scale[k] ** 2
            self.F[k] = A - self.U[k] @ C
        self.G = np.zeros((t + 1, n, n))
        for k in reversed(range(t)):
            f = self.F[k]
            self.G[k] = C.T @ self.prec[k] @ C + f.T @ self.G[k + 1] @ f

    def linear(self, innovation, groups):
        """Adjoint correlation of every time-shifted input with the full record."""
        w = (self.prec @ innovation[..., None])[..., 0]
        next_b = np.zeros((len(w), len(self.A)))
        for k in range(len(w) - 1, 0, -1):
            next_b[k - 1] = self.C.T @ w[k] + self.F[k].T @ next_b[k]
        direct = w - (self.U.transpose(0, 2, 1) @ next_b[..., None])[..., 0]
        tables = []
        for g in groups:
            u = np.zeros((len(w), len(g.keys)))
            for l in range(min(len(w), len(g.b))):
                u[: len(w) - l] += direct[l:] @ g.d[l] + next_b[l:] @ g.b[l]
            tables.append(u)
        return tables

    def quadratic(self, group):
        t, n, _ = self.F.shape
        size = len(group.keys)
        energy = np.zeros((t, size))
        z = np.zeros((t, n, size))
        for l in range(min(len(group.b), t)):
            count = t - l
            v = self.C @ z[:count] + group.d[l]
            energy[:count] += np.sum(v * (self.prec[l:] @ v), axis=1)
            z[:count] = self.F[l:] @ z[:count] + group.b[l] - self.U[l:] @ group.d[l]
        count = t - l
        energy[:count] += np.sum(z[:count] * (self.G[l + 1 :] @ z[:count]), axis=1)
        return energy

    def signature(self, onset, group, col):
        z = np.zeros(len(self.A))
        v = np.zeros_like(self.e)
        for k in range(onset, len(v)):
            l = k - onset
            v[k] = self.C @ z
            z = self.F[k] @ z
            if l < len(group.b):
                v[k] += group.d[l, :, col]
                z += group.b[l, :, col] - self.U[k] @ group.d[l, :, col]
        return v


def leaders(tables, groups, excluded=None, per_family=2):
    """Two time-separated proposals per family; keep location alternatives below."""
    out = []
    for code in (1, 2, 3, 4, 7):
        options = []
        for table, group in zip(tables, groups, strict=True):
            ix = [i for i, key in enumerate(group.keys) if key[0] == code]
            if not ix:
                continue
            best = table[:, ix].max(axis=1)
            if excluded is not None:
                a, key = excluded
                t = np.arange(len(best))
                best[(t < a + DURATION[key[0]]) & (t + DURATION[code] > a)] = -np.inf
            for _ in range(per_family):
                t = int(np.argmax(best))
                if not np.isfinite(best[t]):
                    break
                order = sorted(ix, key=lambda i: (-table[t, i], group.keys[i]))
                options.append((float(best[t]), t, group.keys[order[0]]))
                best[max(0, t - 8) : t + 9] = -np.inf
        out.extend(sorted(options, reverse=True)[:per_family])
    return sorted(out, key=lambda row: (-row[0], row[1], row[2]))


def scan_histories(sweep, groups, tables):
    indices = {key: (j, i) for j, g in enumerate(groups) for i, key in enumerate(g.keys)}
    first = leaders(tables, groups)
    seeds = {(t, key) for _, t, key in first}
    pairs = {}
    for e in sorted(seeds):
        j, i = indices[e[1]]
        v = sweep.signature(e[0], groups[j], i)
        cross = sweep.linear(v, groups)
        conditional = [a - b for a, b in zip(tables, cross, strict=True)]
        rivals = leaders(conditional, groups, e, 1)
        for score, t, key in rivals:
            b = (t, key)
            pair = tuple(sorted((e, b)))
            pairs[pair] = float(tables[j][e[0], i] + score)
    # Reserve a rival of the same family at each leading onset for exact site comparison.
    singles = set(seeds)
    for t, key in seeds:
        j, _ = indices[key]
        compatible = [i for i, k in enumerate(groups[j].keys) if k[0] == key[0]]
        order = sorted(compatible, key=lambda i: -tables[j][t, i])
        singles.update((t, groups[j].keys[i]) for i in order[:3])
    best_pairs = sorted(pairs, key=lambda h: (-pairs[h], h))[:8]
    histories = {(), *((e,) for e in singles)}
    for pair in best_pairs:
        histories.add(pair)
        for idx, (t, key) in enumerate(pair):
            j, _ = indices[key]
            choices = [i for i, k in enumerate(groups[j].keys) if k[0] == key[0]]
            for i in sorted(choices, key=lambda i: -tables[j][t, i])[:3]:
                alt = (t, groups[j].keys[i])
                histories.add(tuple(sorted((alt, pair[1 - idx]))))
            histories.add(((t, key),))
    signatures = {}

    def get_sig(e):
        if e not in signatures:
            j, i = indices[e[1]]
            signatures[e] = sweep.signature(e[0], groups[j], i)
        return signatures[e]

    def score(h):
        value = sum(tables[indices[k][0]][t, indices[k][1]] for t, k in h)
        if len(h) == 2:
            a, b = map(get_sig, h)
            value -= (a * (sweep.prec @ b[..., None])[..., 0]).sum()
        return float(value)

    retained = {()}
    for k in (1, 2):
        ranked = sorted((h for h in histories if len(h) == k), key=lambda h: (-score(h), h))
        retained.update(ranked[:5])
        for h in ranked[:2]:
            for i, (t, key) in enumerate(h):
                j, _ = indices[key]
                choices = [c for c, k2 in enumerate(groups[j].keys) if k2[0] == key[0]]
                for col in sorted(choices, key=lambda c: -tables[j][t, c])[:3]:
                    retained.add(h[:i] + ((t, groups[j].keys[col]),) + h[i + 1 :])
    return sorted(retained)


class FullRecord:
    def __init__(self, grid):
        self.reader = Reader(grid)
        self.A = grid.step(grid.x0, self.reader.normal)[1]
        self.C = grid.measure(grid.x0, self.reader.normal)[1]
        self.groups, self.clearance = forcings(self.reader, self.A, self.C)

    def replay(self, history, uncertain, data, prefix, *, smooth=False):
        _, y, mask, sd, scale, _ = data
        reader, grid = self.reader, self.reader.grid
        start = 0 if smooth else min((e[0] for e in history), default=len(y))
        x, p, ll = prefix[start]
        mode_at, release = {}, {}
        for t, key in history:
            mode_at.update({k: key for k in range(t, min(t + DURATION[key[0]], len(y)))})
            if uncertain and key[0] in (1, 2, 3, 4):
                release[t + DURATION[key[0]]] = self.clearance[key]
        filtered, priors, cross = [], [], []
        for k in range(start, len(y)):
            if k in release:
                b = release[k]
                p = p + b @ b.T
            mode = grid.mode(mode_at.get(k, NORMAL))
            post, cov, inc = reader.update(x, p, y[k], mask[k], sd, mode)
            if smooth:
                filtered.append((post, cov))
                priors.append((x, p))
            x, f = grid.step(post, mode)
            if smooth:
                cross.append(cov @ f.T)
            p = f @ cov @ f.T + reader.q * scale[k] ** 2
            ll += inc
        if not smooth:
            return ll
        xs = np.stack([a for a, _ in filtered])
        last = filtered[-1][1]
        diagonal = np.empty_like(xs)
        diagonal[-1] = last.diagonal()
        for k in reversed(range(len(y) - 1)):
            xp, pp = priors[k + 1]
            gain = cho_solve(cho_factor(pp, lower=True), cross[k].T).T
            xs[k] += gain @ (xs[k + 1] - xp)
            last = filtered[k][1] + gain @ (last - pp) @ gain.T
            diagonal[k] = last.diagonal()
        return ll, xs, diagonal

    def infer(self, reports, compare=False):
        reader = self.reader
        data = inputs(reader, reports)
        first, y, mask, sd, scale, gaps = data
        sweep = GaussianSweep(self.A, self.C, reader.p0, reader.q, sd, scale, diff(y, reader.y0), mask)
        information = [sweep.quadratic(g) for g in self.groups]
        tables = [u - 0.5 * v for u, v in zip(sweep.linear(sweep.e, self.groups), information, strict=True)]
        banks = {"full": scan_histories(sweep, self.groups, tables)}
        if compare:
            anchors = reader.screen(y, mask, sd, 0) if len(y) >= 64 else []
            allowed = np.zeros(len(y), bool)
            for anchor, _ in anchors:
                allowed[max(0, anchor - 5) : anchor + 6] = True
            banks["anchors"] = scan_histories(
                sweep, self.groups, [np.where(allowed[:, None], u, -np.inf) for u in tables]
            )
        x, p, ll = reader.grid.x0, reader.p0, 0.0
        prefix = [(x, p, ll)]
        for k in range(len(y)):
            (x, p), inc = reader.advance((x, p), y[k], mask[k], sd, reader.normal, scale[k])
            ll += inc
            prefix.append((x, p, ll))
        base = ll
        trace, results, arrays = {}, {}, {}
        families = len(reader.templates)
        for name, bank in banks.items():
            for uncertain in (False, True) if compare else (True,):
                method = name + ("_uncertain" if uncertain else "_fixed")
                ledger = []
                for h in bank:
                    key = (h, uncertain and any(k[0] != 7 for _, k in h))
                    if key not in trace:
                        trace[key] = self.replay(h, uncertain, data, prefix) - base
                    lh = trace[key] - len(h) * np.log(families * len(y))
                    rows = [dict(onset=t + first, key=list(site)) for t, site in h]
                    ledger.append(dict(history=rows, log_weight=float(lh), calls=episodes(rows, gaps)))
                weights = np.array([row["log_weight"] for row in ledger])
                if not np.isfinite(weights).all():
                    raise ArithmeticError("nonfinite full-record evidence")
                logs = weights - logsumexp(weights)
                for row, lp in zip(ledger, logs, strict=True):
                    row["log_probability"] = float(lp)
                win = int(np.argmax(weights))
                results[method] = dict(calls=ledger[win]["calls"], winner=win, histories=ledger)
                if method == "full_uncertain":
                    ll, xs, var = self.replay(bank[win], True, data, prefix, smooth=True)
                    if not np.isclose(
                        ll - base,
                        trace[(bank[win], any(k[0] != 7 for _, k in bank[win]))],
                        atol=1e-6,
                        rtol=1e-9,
                    ):
                        raise ArithmeticError("winner replay disagrees with prefix reuse")
                    arrays.update(
                        smoothed_state=xs,
                        smoothed_variance=var,
                        state_reports=np.arange(first, first + len(y)),
                    )
                arrays.update({method + "_" + k: v for k, v in marginals(ledger, logs).items()})
        for g, t, v in zip(self.groups, tables, information, strict=True):
            for c in sorted({key[0] for key in g.keys}):
                ix = [i for i, key in enumerate(g.keys) if key[0] == c]
                arrays["scan_class_" + str(c)] = t[:, ix]
                arrays["information_class_" + str(c)] = v[:, ix]
                arrays["sites_class_" + str(c)] = np.array([g.keys[i][1:] for i in ix])
        return dict(
            first_report=first,
            records=len(y),
            single_candidates=families * len(y),
            methods=results,
            observed_gaps=gaps,
        ), arrays


def marginals(ledger, logs):
    cells, locations, pairs, counts = {}, {}, {}, {}
    for idx, row in enumerate(ledger):
        calls = row["calls"]
        occupied = {(c["i"] - 1, c["j"] - 1, c["code"]) for c in calls}
        for cell in occupied:
            cells.setdefault(cell, []).append(idx)
        for loc in {cell[:2] for cell in occupied}:
            locations.setdefault(loc, []).append(idx)
        for pair in {(c["i"] - 1, PMUS.index(c["pmu"])) for c in calls if c["code"] == 6}:
            pairs.setdefault(pair, []).append(idx)
        counts.setdefault(len(calls), []).append(idx)
    a = np.full((39, 39, 8), np.nan)
    b = np.full((39, 8), np.nan)
    n = np.zeros(max(counts) + 1)

    def prob(ix):
        return np.exp(min(0.0, float(logsumexp(logs[ix]))))

    for cell, ix in cells.items():
        a[cell] = prob(ix)
    for (i, j), ix in locations.items():
        a[i, j, 0] = prob(sorted(set(range(len(ledger))) - set(ix)))
    for pair, ix in pairs.items():
        b[pair] = prob(ix)
    for count, ix in counts.items():
        n[count] = prob(ix)
    return dict(tensor=a, mixed=b, count=n)
