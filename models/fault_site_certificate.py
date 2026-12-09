"""Certified site inference for one detected shunt fault and a bound for P07 histories."""
import numpy as np
from scipy.special import logsumexp

from models.forensic_sweep import inputs
from models.iekf_grid import DURATION
from models.iekf_reader import diff


EPSILON = 0.01
ALPHA = 0.10
BUSES = tuple(range(1, 40))
PAIR = (23, 35)


def log_caps(mask, sd):
    """Gaussian log-density ceiling from S >= diag(sd**2), also for an empty report."""
    return mask @ (-np.log(sd) - 0.5 * np.log(2 * np.pi))


def omitted_bound(log_kept, log_upper):
    if not np.isfinite(log_kept):
        raise ValueError("at least one finite retained mass is required")
    if log_upper == -np.inf:
        return 0.0
    delta = float(-np.logaddexp(0., log_kept - log_upper))
    return max(float(np.nextafter(0., 1.)), float(np.exp(delta)))


def global_bound(prefix, durations, kept):
    """All onsets, null, singles and disjoint chronological pairs. Scores relative to
    the common sum of log density ceilings. kept maps unique histories to log masses
    INCLUDING the original count penalty; keys use local (report, (class,i,j)).
    """
    n = len(prefix) - 1
    catalogue = len(durations)
    penalty = np.log(n * catalogue)
    start = np.arange(n)
    remaining = np.zeros((2, n), dtype=np.int64)
    remaining[0] = catalogue
    for d in durations:
        remaining[1] += catalogue * np.maximum(0, n - start - d)
    for h in kept:
        if h:
            remaining[len(h) - 1, h[0][0]] -= 1
    if remaining.min() < 0:
        raise ValueError("retained bank exceeds the declared universe")
    parts = [] if () in kept else [prefix[-1]]
    for i, row in enumerate(remaining):
        valid = row > 0
        parts.extend(prefix[:-1][valid] + np.log(row[valid]) - (i + 1) * penalty)
    log_upper = float(logsumexp(parts))
    log_kept = float(logsumexp(list(kept.values())))
    return dict(omitted=int(remaining.sum()) + int(() not in kept),
                retained=len(kept), log_kept=log_kept,
                log_upper=None if not parts else log_upper,
                upper_mass=omitted_bound(log_kept, log_upper))


def normal_prefix(reader, data):
    _, y, mask, sd, scale, _ = data
    caps = log_caps(mask, sd)
    state = reader.grid.x0, reader.p0
    states = [state]
    prefix = [0.]
    for k in range(len(y)):
        state, inc = reader.advance(state, y[k], mask[k], sd, reader.normal, scale[k])
        prefix.append(prefix[-1] + inc - caps[k])
        states.append(state)
    return np.asarray(prefix), states, caps


def locate_drop(report):
    """Onset for the single-fault experiment. Two consecutive complete PMU frames."""
    available = np.all(report[:, :, 4] == 1, axis=1)
    eligible = np.flatnonzero(available[:-1] & available[1:]) + 1
    if not len(eligible):
        raise ValueError("no consecutive complete voltage observations")
    drop = np.maximum(0., report[eligible-1, :, 0] - report[eligible, :, 0])
    return int(eligible[np.argmax(np.sum(drop ** 2, axis=1))])


def phase_features(report, onset):
    """Independent PMU-only witness: three active bins and six early recovery bins."""
    y = report[:, :, :4].reshape(-1, 32).astype(float)
    if onset < 12 or onset + 75 > len(y) or not (report[onset-12:onset+75, :, 4] == 1).all():
        raise ValueError("incomplete witness window")
    ref = y[onset-1]
    z = diff(y[onset-12:onset+75], ref)
    z = (z[12:] - np.median(z[:12], axis=0)) / np.tile([.0025, .003, 6., .35], 8)
    return [z[:15].reshape(3, 5, 32).mean(axis=1).ravel(),
            z[15:].reshape(6, 10, 32).mean(axis=1).ravel()]


def physical_scores(model, report, audit=False):
    reader = model.reader
    data = inputs(reader, report)
    first, y, mask, sd, scale, _ = data
    onset = locate_drop(report)
    t = onset - first
    end = t + DURATION[1]
    if end > len(y):
        raise ValueError("incomplete active window")
    prefix, states, caps = normal_prefix(reader, data)
    def advance(site, k, state, total):
        key = (1, site, site)
        x, p = state
        if k == end:
            b = model.clearance[key]
            p = p + b @ b.T
        mode = reader.grid.mode(key) if k < end else reader.normal
        state, inc = reader.advance((x, p), y[k], mask[k], sd, mode, scale[k])
        slack = inc - caps[k]
        if not np.isfinite(slack) or slack > 1.e-8:
            raise ArithmeticError("predictive density exceeded its declared ceiling")
        return state, total + slack

    active, starts = {}, {}
    for site in BUSES:
        state, total = states[t], 0.
        for k in range(t, end):
            state, total = advance(site, k, state, total)
        starts[site], active[site] = state, total
    full, upper, stopped, audit_scores = {}, {}, {}, {}
    best = -np.inf
    log_allow = np.log(EPSILON / (1 - EPSILON) / len(BUSES))
    order = [*PAIR, *sorted(set(BUSES) - set(PAIR), key=lambda b: (-active[b], b))]
    for site in order:
        state, total = starts[site], active[site]
        for k in range(end, len(y)):
            if (k-end) % 16 == 0 and site not in PAIR and total < best + log_allow:
                upper[site], stopped[site] = total, k
                break
            state, total = advance(site, k, state, total)
        else:
            full[site] = total
            best = max(best, total)
        if audit and site in stopped:
            for k in range(stopped[site], len(y)):
                state, total = advance(site, k, state, total)
        if audit:
            audit_scores[site] = total
    kept_log = float(logsumexp(list(full.values())))
    bound = omitted_bound(kept_log, float(logsumexp(list(upper.values()))))
    if bound > EPSILON + 1.e-12:
        raise ArithmeticError("pruning budget exceeded")
    weights = {b: float(np.exp(v - kept_log)) for b, v in full.items()}
    ranked = sorted(weights, key=lambda b: (-weights[b], b))
    credible, mass = [], 0.
    for b in ranked:
        credible.append(b)
        mass += weights[b]
        if (1 - bound) * mass >= 1 - ALPHA:
            break
    high = {**full, **upper}
    gaps = {b: float(min(max(active.values()) - active[b], best - high[b])) for b in BUSES}
    durations = [DURATION[key[0]] for key in reader.templates]
    penalty = np.log(len(y) * len(durations))
    kept = {(): prefix[-1]}
    kept.update({((t, (1, b, b)),): prefix[t] + value - penalty for b, value in full.items()})
    result = dict(onset=onset, credible=credible, lower_mass=(1-bound)*mass,
                  weights=weights, upper_mass=bound, stopped=stopped,
                  log_active=active, log_full=full, log_upper=upper, gaps=gaps,
                  pair_active=active[35]-active[23], pair_full=full[35]-full[23],
                  global_bank=global_bound(prefix, durations, kept))
    if audit:
        exact = logsumexp(list(audit_scores.values()))
        actual = sum(float(np.exp(audit_scores[b]-exact)) for b in upper)
        if actual > bound + 1.e-11 or any(audit_scores[b] > upper[b]+1.e-7 for b in upper):
            raise ArithmeticError("exhaustive replay invalidated certificate")
        result.update(actual_omitted=actual, exhaustive= audit_scores)
    return result


def calibrate(rows):
    """Separate order statistics for each evaluated source; common conservative cutoff."""
    quantiles = []
    for site in PAIR:
        a = sorted(r["gaps"][str(site)] for bus, r in rows if bus == site)
        k = int(np.ceil((len(a) + 1) * (1 - ALPHA)))
        if k > len(a):
            raise ValueError("too few independent calibration parents")
        quantiles.append(a[k-1])
    return max(quantiles)


def site_set(result, cutoff):
    return sorted(set(result["credible"]) | {int(b) for b, gap in result["gaps"].items() if gap <= cutoff})
