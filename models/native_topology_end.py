"""One-report native likelihood for ending an active fault or line opening.

This returns a reversible branch candidate. Event adoption and duration/hazard
logic belong to the caller.
"""
from __future__ import annotations

import numpy as np


def _masked_gaussian_update(y, mask, H, predicted, mean, covariance, R):
    y = np.asarray(y, dtype=float)
    mask = np.asarray(mask, dtype=bool)
    H = np.asarray(H, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    mean = np.asarray(mean, dtype=float)
    P = np.asarray(covariance, dtype=float)
    R = np.asarray(R, dtype=float)
    if y.ndim != 1 or mask.shape != y.shape or predicted.shape != y.shape:
        raise ValueError("observation, mask, and prediction dimensions disagree")
    if H.shape != (len(y), len(mean)) or P.shape != (len(mean), len(mean)):
        raise ValueError("observation/state dimensions disagree")
    if R.shape != (len(y), len(y)):
        raise ValueError("observation covariance dimension disagrees")
    if not np.isfinite(mean).all() or not np.isfinite(P).all():
        raise ValueError("prior moments must be finite")
    live = np.flatnonzero(mask)
    if not len(live):
        return mean.copy(), P.copy(), 0., np.empty(0), np.empty((0, 0))

    Hl = H[live]
    Rl = (R[np.ix_(live, live)] + R[np.ix_(live, live)].T) * .5
    innovation = y[live] - predicted[live]
    S = Hl @ P @ Hl.T + Rl
    S = (S + S.T) * .5
    chol = np.linalg.cholesky(S)
    white = np.linalg.solve(chol, innovation)
    logp = -.5 * (len(live)*np.log(2*np.pi) + 2*np.log(np.diag(chol)).sum()
                  + float(white @ white))
    cross = P @ Hl.T
    K = np.linalg.solve(S, cross.T).T
    post_mean = mean + K @ innovation
    ident = np.eye(len(mean))
    left = ident-K@Hl
    post_cov = left@P@left.T + K@Rl@K.T
    post_cov = (post_cov+post_cov.T)*.5
    return post_mean, post_cov, float(logp), innovation, S


def _monitored_current_rows(plant, site):
    """Return the two magnitude/angle rows for a uniquely mapped line PMU."""
    lines = plant.system.Line
    ids = np.asarray(lines.idx.v).astype(str)
    found = np.flatnonzero(ids == str(site))
    if not len(found) and str(site).upper().startswith("LINE") and "-" in str(site):
        try:
            a, b = (int(v) for v in str(site)[4:].split("-", 1))
        except ValueError as exc:
            raise ValueError(f"invalid line endpoint site {site!r}") from exc
        found = np.asarray([j for j, (u, v) in enumerate(zip(lines.bus1.v, lines.bus2.v))
                            if {int(u), int(v)} == {a, b}], dtype=int)
    if len(found) != 1:
        raise ValueError(f"line site {site!r} does not resolve to one native branch")
    branch = int(found[0])
    terminal_lines = np.asarray(plant._terminal_lines, dtype=int)
    pmus = np.flatnonzero(terminal_lines == branch)
    if len(pmus) > 1:
        raise ValueError("one monitored branch maps to multiple PMU current channels")
    if not len(pmus):
        return np.empty(0, dtype=int)
    j = int(pmus[0])
    return np.array([4*j+2, 4*j+3], dtype=int)


def _null_current_posterior(tracker, row, code, site):
    """Return the already-assimilated null posterior exactly, with BF fixed 0."""
    return {
        "code": int(code), "site": site, "report_index": int(row.get("index", tracker.index)),
        "readout_only": True, "approximation": "same current-report measurement map as null",
        "log_evidence_open": float(row["log_evidence"]),
        "log_evidence_closed": float(row["log_evidence"]),
        "conditional_log_evidence_increment": 0.,
        "log_bayes_factor_closed_vs_open": 0.,
        "posterior_mean": tracker.filter.mean.copy(),
        "posterior_covariance": tracker.filter.covariance.copy(),
        "native_closed_state": None, "closure_projection_deferred": True,
        "native_report_prior_snapshot": tracker.plant.snapshot(),
        "innovation": np.empty(0), "innovation_covariance": np.empty((0, 0)),
        "reports_assimilated": 1, "committed": False,
    }


def compare_instant_end(tracker, row, code, site, readout_only=False, algebraic_seed=None):
    """Compare an instantaneous closed-mode branch at report ``row['index']``.

    Inputs in ``row`` are the unassimilated Gaussian prior and the exact
    received report: ``prior_mean``, ``prior_cov``, ``Y``, ``mask`` and
    ``log_evidence`` (the open-mode report likelihood). The branch uses the
    same observation covariance and mask. It returns a candidate only; the
    input tracker is restored byte-for-byte at its API state level.

    With ``readout_only=True``, line current readout is restored for this report
    while the branch keeps the open electrical topology until after the update.
    This is useful for a tagged report whose current channel already reflects
    closure. Readout-only scoring never relinearizes unrelated report rows.
    For a fault or an unmonitored line, it is exactly the null hypothesis.
    """
    code = int(code)
    if code not in (1, 2):
        raise ValueError("only native fault (1) and line opening (2) can end")
    if not isinstance(readout_only, (bool, np.bool_)):
        raise ValueError("readout_only must be boolean")
    prior = np.asarray(row["prior_mean"], dtype=float).copy()
    prior_cov = np.asarray(row["prior_cov"], dtype=float).copy()
    y = np.asarray(row["Y"], dtype=float).copy()
    mask = np.asarray(row["mask"], dtype=bool).copy()
    baseline_ll = float(row["log_evidence"])
    snapshot = tracker.snapshot()
    missing = object()
    old_output_map = getattr(tracker, "_last_physical_output_map", missing)
    try:
        from models.cached_gaussian import CachedGaussianFilter

        if readout_only:
            if code == 1:
                return _null_current_posterior(tracker, row, code, site)
            affected_rows = _monitored_current_rows(tracker.plant, site)
            if not len(affected_rows):
                return _null_current_posterior(tracker, row, code, site)

            # Only this monitored line's two I features change under a
            # readout-only action. Retain the exact causal null affine map on
            # every other row; a fresh full-output relinearization would
            # spuriously alter the likelihood for identical physical modes.
            tracker.filter = CachedGaussianFilter(prior, prior_cov)
            tracker.plant.set_state(prior[:tracker.np])
            native_report_prior_snapshot = tracker.plant.snapshot()
            with tracker.plant.current_readout(site, closed=True):
                lin = tracker.plant.observation_model()
                D = tracker.observation_input_map(lin)
                H_new, predicted_new = tracker._measurement_model(lin, D)
            H = np.asarray(row["H"], dtype=float).copy()
            d = np.asarray(row["d"], dtype=float).copy()
            H[affected_rows] = H_new[affected_rows]
            d[affected_rows] = predicted_new[affected_rows]-H_new[affected_rows]@prior
            predicted = H@prior+d
            posterior_mean, posterior_cov, candidate_ll, innovation, S = _masked_gaussian_update(
                y, mask, H, predicted, prior, prior_cov, row.get("R", tracker.R))
            return {
                "code": code, "site": site, "report_index": int(row.get("index", tracker.index)),
                "readout_only": True,
                "approximation": "readout-only change on the monitored line's two current rows",
                "log_evidence_open": baseline_ll,
                "log_evidence_closed": float(candidate_ll),
                "conditional_log_evidence_increment": float(candidate_ll-baseline_ll),
                "log_bayes_factor_closed_vs_open": float(candidate_ll-baseline_ll),
                "posterior_mean": posterior_mean, "posterior_covariance": posterior_cov,
                "native_closed_state": None, "closure_projection_deferred": True,
                "native_report_prior_snapshot": native_report_prior_snapshot,
                "innovation": innovation, "innovation_covariance": S,
                "changed_observation_rows": affected_rows,
                "reports_assimilated": 1, "committed": False,
            }

        # Restore the distribution that existed before the current report.
        trial_filter = CachedGaussianFilter(prior, prior_cov)
        trial_filter.log_evidence = float(snapshot["log_evidence"])-baseline_ll
        trial_filter.report_count = max(0, int(snapshot["report_count"])-1)
        tracker.filter = trial_filter

        if not readout_only:
            tracker.plant.apply_electrical(code, site, active=False)
            if algebraic_seed is not None:
                dae = tracker.plant.system.dae
                seed_x = np.asarray(algebraic_seed["x"], dtype=float)
                seed_y = np.asarray(algebraic_seed["y"], dtype=float)
                if seed_x.shape != dae.x.shape or seed_y.shape != dae.y.shape:
                    raise ValueError("algebraic_seed x/y shape differs from the native DAE")
                # Seed Newton with the last closed-topology iterate, changing
                # only x/y. Preserve the just-closed topology, current time,
                # torque, and load settings.
                dae.x[:] = seed_x
                dae.y[:] = seed_y
                tracker.plant._update_fg()
                tracker.plant._last_linearization = None
        tracker.plant.set_state(prior[:tracker.np])
        native_seed = {"x": np.asarray(tracker.plant.system.dae.x, dtype=float).copy(),
                       "y": np.asarray(tracker.plant.system.dae.y, dtype=float).copy()}
        # Preserve the complete native closed-mode state before the Gaussian
        # report update. AugmentedNativeModel.snapshot includes discrete
        # limiter/relay memory as well as DAE arrays and topology statuses.
        native_closed_prior_snapshot = tracker.plant.snapshot()

        lin = tracker.plant.observation_model()
        D = tracker.observation_input_map(lin)
        H, predicted = tracker._measurement_model(lin, D)

        offset = predicted-H@prior
        predicted_affine = H@prior+offset
        posterior_mean, posterior_cov, candidate_ll, innovation, S = _masked_gaussian_update(
            y, mask, H, predicted_affine, prior, prior_cov, row.get("R", tracker.R))

        return {
            "code": code, "site": site, "report_index": int(row.get("index", tracker.index)),
            "readout_only": bool(readout_only),
            "approximation": "instantaneous topology close at current report; no interval replay",
            "log_evidence_open": baseline_ll,
            "log_evidence_closed": float(candidate_ll),
            "conditional_log_evidence_increment": float(candidate_ll-baseline_ll),
            "log_bayes_factor_closed_vs_open": float(candidate_ll-baseline_ll),
            "posterior_mean": posterior_mean, "posterior_covariance": posterior_cov,
            "native_seed": native_seed, "native_closed_state": None,
            "native_closed_prior_snapshot": native_closed_prior_snapshot,
            "closure_projection_deferred": True,
            "innovation": innovation, "innovation_covariance": S,
            "reports_assimilated": 1, "committed": False,
        }
    finally:
        tracker.restore(snapshot)
        if old_output_map is not missing:
            tracker._last_physical_output_map = old_output_map
