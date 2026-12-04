"""Causal, fixed-prior refinement of a physical input candidate.

Each pass restarts from the same pre-onset checkpoint and repeats the same
Gaussian amplitude prior. The previous pass changes only the native physical
anchor used for local linearization; it is never substituted for that prior.
"""
from __future__ import annotations

import copy
import inspect
from contextlib import nullcontext

import numpy as np
from scipy.linalg import block_diag
from scipy.special import log_ndtr

from models.dynamic_gaussian import _truncated_normal_moments


def _append_independent_input_prior(tracker, *, code: int, site: int, onset: int,
                                    unit: float, mean: float, variance: float,
                                    native_anchor: float) -> None:
    """Append one independent scalar prior without adding likelihood evidence."""
    if hasattr(tracker, "flush"):
        tracker.flush()
    old_log = float(tracker.filter.log_evidence)
    old_count = int(tracker.filter.report_count)
    filter_type = tracker.filter.__class__
    tracker.filter = filter_type(
        np.r_[tracker.filter.mean, float(mean)],
        block_diag(tracker.filter.covariance, np.array([[float(variance)]])))
    tracker.filter.log_evidence = old_log
    tracker.filter.report_count = old_count
    tracker.inputs.append(dict(code=int(code), site=int(site), onset=int(onset), unit=float(unit)))
    tracker.n += 1
    tracker.Q = block_diag(tracker.Q, np.zeros((1, 1)))
    if hasattr(tracker, "rows"):
        tracker.rows.clear()
    overrides = getattr(tracker, "input_anchor_overrides", None)
    if overrides is None:
        overrides = {}
        tracker.input_anchor_overrides = overrides
    overrides[(int(code), int(site))] = float(native_anchor)
    tracker._refresh_tangent()


def _normalise_controls(controls, report_index: int) -> tuple[list[dict], tuple | None]:
    """Read accepted controls at a report; controls default to after-observation."""
    if controls is None:
        return [], None
    specification = controls.get(int(report_index))
    if specification is None:
        return [], None
    if not isinstance(specification, dict):
        raise TypeError("controls[index] must be a mapping")
    events = specification.get("electrical", specification.get("events", []))
    if isinstance(events, dict):
        events = [events]
    result = []
    for item in events:
        if isinstance(item, dict):
            event = dict(item)
        else:
            code, site, active, *tail = item
            event = dict(code=code, site=site, active=active,
                         amplitude=tail[0] if tail else 0.)
        result.append(event)
    readout = specification.get("current_readout")
    if readout is not None:
        if isinstance(readout, dict):
            readout = (readout["site"], bool(readout["closed"]))
        else:
            readout = (readout[0], bool(readout[1]))
    return result, readout


def _step_with_readout(tracker, report, readout):
    if readout is None:
        return tracker.step(report)
    if "current_readout" in inspect.signature(tracker.step).parameters:
        return tracker.step(report, current_readout=readout)
    context = tracker.plant.current_readout(readout[0], closed=readout[1])
    with context:
        return tracker.step(report)


def _apply_controls_before_step(tracker, events: list[dict], report_index: int) -> None:
    for item in events:
        if "code" not in item or "site" not in item:
            raise ValueError(f"electrical control at report {report_index} needs code and site")
        after = bool(item.get("after_observation", True))
        active = bool(item.get("active", True))
        amplitude = float(item.get("amplitude", 0.))
        tracker.queue_electrical(int(item["code"]), item["site"], active=active,
                                 amplitude=amplitude, after_observation=after)


def _truncate_final_amplitude(tracker, prior_mean: float, prior_variance: float) -> tuple[float, float, float]:
    """Moment-match the final joint Gaussian conditional on amplitude >= 0."""
    mean = tracker.filter.mean
    covariance = tracker.filter.covariance
    index = len(mean)-1
    mu, var = float(mean[index]), float(covariance[index, index])
    if not np.isfinite(var) or var <= 0:
        raise FloatingPointError("candidate amplitude posterior variance must be positive")
    truncated_mean, truncated_var, log_post_positive = _truncated_normal_moments(mu, var)
    _, _, log_prior_positive = _truncated_normal_moments(prior_mean, prior_variance)
    cross = covariance[:index, index].copy()
    regression = cross/var
    updated_mean = mean.copy()
    updated_cov = covariance.copy()
    updated_mean[:index] += regression*(truncated_mean-mu)
    updated_cov[:index, :index] += np.outer(regression, regression)*(truncated_var-var)
    updated_cov[:index, index] = regression*truncated_var
    updated_cov[index, :index] = regression*truncated_var
    updated_mean[index] = truncated_mean
    updated_cov[index, index] = truncated_var
    updated_cov = (updated_cov+updated_cov.T)/2
    old_log_evidence = float(tracker.filter.log_evidence)
    old_report_count = int(tracker.filter.report_count)
    filter_type = tracker.filter.__class__
    tracker.filter = filter_type(updated_mean, updated_cov)
    tracker.filter.report_count = old_report_count
    log_correction = log_post_positive-log_prior_positive
    tracker.filter.log_evidence = old_log_evidence+log_correction
    return float(truncated_mean), float(truncated_var), float(log_correction)


def refine_input(tracker, checkpoint, raw_prefix, label, prior_mean, prior_var,
                 initial_anchor, max_iterations=2, tolerance=1e-4, controls=None) -> dict:
    """Refine one accepted candidate from a causal pre-onset checkpoint.

    Args:
        tracker: tracker exposing ``snapshot/restore/step`` and static input
            augmentation (`inputs`, `n`, `Q`, `_refresh_tangent`).
        checkpoint: state immediately after report ``onset-1``. Every pass is
            restored to this exact state.
        raw_prefix: reports through the current causal endpoint, shape ``[T,8,5]``.
        label: ``(code, site, onset)``; supported physical inputs are torque 3
            and load 4.
        prior_mean/prior_var: unchanged untruncated scalar Gaussian prior used
            on every pass; final posterior is conditioned on positive amplitude.
        initial_anchor: first-pass native physical amplitude anchor. Later anchors
            are the previous Gaussian posterior's nonnegative moment mean.
        controls: optional mapping ``report_index -> {events/current_readout}``.
            Electrical controls are queued after observation by default.

    The caller's original state and input-anchor overrides are restored in a
    ``finally`` block. The returned snapshot is an independent candidate state;
    this helper does not adopt or publish it.
    """
    raw = np.asarray(raw_prefix, dtype=float)
    if raw.ndim != 3 or raw.shape[1:] != (8, 5) or not np.isfinite(raw).all():
        raise ValueError("raw_prefix must be finite with shape [reports,8,5]")
    if len(label) != 3:
        raise ValueError("label must be (code, site, onset)")
    code, site, onset = int(label[0]), int(label[1]), int(label[2])
    if code not in (3, 4):
        raise ValueError("native input refinement supports torque code 3 and load code 4")
    if prior_var <= 0 or not np.isfinite(prior_var) or not np.isfinite(prior_mean):
        raise ValueError("prior_mean must be finite and prior_var positive")
    if not np.isfinite(initial_anchor) or initial_anchor < 0:
        raise ValueError("initial_anchor must be finite and nonnegative")
    if int(max_iterations) < 1 or not np.isfinite(tolerance) or tolerance < 0:
        raise ValueError("max_iterations must be positive and tolerance nonnegative")
    checkpoint_index = int(checkpoint["index"])
    if checkpoint_index != onset-1:
        raise ValueError("checkpoint must be immediately after report onset-1")
    if len(raw) <= onset:
        raise ValueError("raw_prefix must include the candidate onset report")
    if len(raw)-1 <= checkpoint_index:
        raise ValueError("raw_prefix contains no reports after the checkpoint")

    caller_state = tracker.snapshot()
    caller_overrides = copy.deepcopy(getattr(tracker, "input_anchor_overrides", None))
    baseline_log_evidence = float(checkpoint["log_evidence"])
    anchor = float(initial_anchor)
    passes = []
    final_snapshot = None
    try:
        for iteration in range(int(max_iterations)):
            tracker.restore(checkpoint)
            if hasattr(tracker, "flush"):
                tracker.flush()
            # A checkpoint normally has no candidate, but enforce a clean
            # override map so a previous pass cannot leak its physical anchor.
            if hasattr(tracker, "input_anchor_overrides"):
                tracker.input_anchor_overrides = copy.deepcopy(checkpoint.get("input_anchor_overrides", {}))
            birth_prior_mean = birth_prior_variance = None
            for report_index in range(checkpoint_index+1, len(raw)):
                events, readout = _normalise_controls(controls, report_index)
                _apply_controls_before_step(tracker, events, report_index)
                _step_with_readout(tracker, raw[report_index], readout)
                if report_index == onset:
                    unit = .1 if code == 3 else 1.
                    _append_independent_input_prior(
                        tracker, code=code, site=site, onset=onset, unit=unit,
                        mean=float(prior_mean), variance=float(prior_var), native_anchor=anchor)
                    birth_prior_mean = float(tracker.filter.mean[-1])
                    birth_prior_variance = float(tracker.filter.covariance[-1, -1])

            if tracker.index != len(raw)-1:
                raise RuntimeError("replay did not stop at the final report in raw_prefix")
            if not tracker.inputs or int(tracker.inputs[-1]["code"]) != code or int(tracker.inputs[-1]["site"]) != site:
                raise RuntimeError("candidate input was not appended at its onset report")
            amp_mean = float(tracker.filter.mean[-1])
            amp_var = float(tracker.filter.covariance[-1, -1])
            log_evidence = float(tracker.filter.log_evidence)
            anchor_next, _, _ = _truncated_normal_moments(amp_mean, amp_var)
            passes.append({"iteration": iteration+1, "native_anchor": anchor,
                           "input_prior_mean_after_birth": birth_prior_mean,
                           "input_prior_variance_after_birth": birth_prior_variance,
                           "gaussian_posterior_mean": amp_mean,
                           "gaussian_posterior_variance": amp_var,
                           "log_evidence_increment_untruncated": log_evidence-baseline_log_evidence,
                           "reports_replayed": len(raw)-checkpoint_index-1})
            final_snapshot = tracker.snapshot()
            if abs(anchor_next-anchor) <= tolerance:
                break
            anchor = float(max(anchor_next, 0.))

        # Positivity conditioning is applied once to the final candidate state,
        # never used to move or renormalize a subsequent pass's prior.
        tracker.restore(final_snapshot)
        amplitude, variance, log_correction = _truncate_final_amplitude(
            tracker, float(prior_mean), float(prior_var))
        if hasattr(tracker, "input_anchor_overrides"):
            tracker.input_anchor_overrides[(code, site)] = amplitude
            tracker._refresh_tangent()
        final_snapshot = tracker.snapshot()
        result = {
            "snapshot": final_snapshot,
            "log_evidence_increment": float(tracker.filter.log_evidence-baseline_log_evidence),
            "amplitude": amplitude, "variance": variance,
            "diagnostics": {
                "label": [code, site, onset], "prior_mean_each_pass": float(prior_mean),
                "prior_variance_each_pass": float(prior_var), "initial_anchor": float(initial_anchor),
                "iterations": len(passes), "passes": passes,
                "final_positive_log_normalizer_correction": float(log_correction),
                "baseline_log_evidence": baseline_log_evidence,
                "final_report_index": int(tracker.index),
                "reports_replayed_per_pass": len(raw)-checkpoint_index-1,
                "current_input_anchor": float(tracker.input_anchor_overrides[(code, site)])
                    if hasattr(tracker, "input_anchor_overrides") else float(anchor),
            },
        }
        return result
    finally:
        tracker.restore(caller_state)
        if caller_overrides is None:
            if hasattr(tracker, "input_anchor_overrides"):
                delattr(tracker, "input_anchor_overrides")
        else:
            tracker.input_anchor_overrides = caller_overrides
