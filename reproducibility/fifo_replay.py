"""Causal one-report-at-a-time FIFO driver for online readers."""
from __future__ import annotations

import copy
import math
import time
from typing import Any

import numpy as np


class ReplayFailure(RuntimeError):
    """Replay exception carrying only outputs completed before the failure."""
    def __init__(self, message: str, partial: dict[str, Any]):
        super().__init__(message)
        self.partial = copy.deepcopy(partial)


def _alarms_from(result):
    if result is None:
        return []
    if isinstance(result, dict):
        if "alarms" in result:
            value = result["alarms"]
            return [] if value is None else list(value)
        if "code" in result:
            return [result]
        raise ValueError("model result dict must contain 'alarms' or represent one alarm")
    if isinstance(result, (list, tuple)):
        return list(result)
    raise TypeError("model must return an alarm list, alarm dict, or None")


def _alarm_key(alarm):
    return (alarm.get("code"), alarm.get("source", alarm.get("site")),
            alarm.get("pmu"), alarm.get("onset_est", alarm.get("onset")),
            alarm.get("detected"))


def _call_model(model, raw, k):
    """Call a stateful step, or a stateless predictor on an owned causal prefix."""
    frame = np.array(raw[k], copy=True, order="C")
    if frame.base is not None:
        raise RuntimeError("frame copy must own its data")
    step = getattr(model, "step", None)
    if callable(step):
        return step(frame)
    predict = getattr(model, "predict", None)
    if callable(predict):
        prefix = np.array(raw[:k+1], copy=True, order="C")
        if prefix.base is not None or len(prefix) != k+1:
            raise RuntimeError("predictor prefix must own exactly the arrived reports")
        return predict(prefix)
    raise TypeError("model must provide step(frame) or predict(owned_prefix)")


def replay_fifo(model, raw, record_id, rate_hz=30, clock=time.perf_counter,
                sleep=time.sleep):
    """Replay reports through a causal FIFO clock, publishing each call's alarms.

    Model construction and any caller-side setup are outside this function and
    should be included by the caller if they belong to measured runtime. Frames
    arrive at ``t0+k/rate_hz``; none are dropped or coalesced. A stateful model
    receives one owned frame per ``step`` call. A stateless predictor receives
    a fresh owned prefix ending exactly at the current frame.
    """
    values = np.asarray(raw, dtype=float)
    if values.ndim != 3 or values.shape[1:] != (8, 5):
        raise ValueError("raw must have shape (T,8,5); missing values are allowed for masked fields")
    hz = float(rate_hz)
    if not np.isfinite(hz) or hz <= 0:
        raise ValueError("rate_hz must be finite and positive")
    t0 = float(clock())
    if not np.isfinite(t0):
        raise ValueError("clock must return finite monotonic seconds")
    ledger: list[dict[str, Any]] = []
    calls: list[dict[str, Any]] = []
    seen = set()
    max_backlog = 0
    result = {"record_id": copy.deepcopy(record_id), "alarms": ledger,
              "calls": calls, "max_backlog_reports": 0, "rate_hz": hz,
              "reports": len(values), "elapsed_seconds": 0.}
    try:
        for k in range(len(values)):
            arrival = t0+k/hz
            now = float(clock())
            while now < arrival:
                sleep(arrival-now)
                now = float(clock())
                if not np.isfinite(now):
                    raise ValueError("clock returned a nonfinite time")
            call_start = float(clock())
            returned = _alarms_from(_call_model(model, values, k))
            call_end = float(clock())
            if not np.isfinite(call_end) or call_end < call_start:
                raise ValueError("clock must be finite and monotonic")
            end_seconds = call_end-t0
            due = max(0, int(math.floor(end_seconds*hz+1e-10))+1)
            backlog = max(0, min(len(values), due)-(k+1))
            max_backlog = max(max_backlog, backlog)
            calls.append({"report_index": k, "prefix_reports": k+1,
                          "call_start_seconds": call_start-t0,
                          "call_end_seconds": end_seconds,
                          "call_duration_seconds": call_end-call_start,
                          "backlog_reports": backlog})

            # Deep-copy immediately: later mutation by the model cannot alter
            # the publication ledger. A cumulative output is de-duplicated by
            # its first-publication identity tuple.
            for raw_alarm in returned:
                if not isinstance(raw_alarm, dict):
                    raise TypeError("each alarm must be a dictionary")
                alarm = copy.deepcopy(raw_alarm)
                if "code" not in alarm:
                    raise ValueError("each alarm must include its event code")
                key = _alarm_key(alarm)
                if key in seen:
                    continue
                detected = int(alarm.get("detected", k))
                if detected > k:
                    raise ValueError("model returned an alarm detected after the available prefix")
                seen.add(key)
                alarm["detected"] = detected
                alarm["observed_at_prefix"] = k
                alarm["publish_call_end_seconds"] = end_seconds
                alarm["actual_published_report_equivalent"] = int(math.ceil(end_seconds*hz))
                alarm["truth_event"] = None
                alarm["truth_code"] = None
                alarm["truth_source"] = None
                alarm["truth_onset"] = None
                ledger.append(alarm)
        result["max_backlog_reports"] = max_backlog
        result["elapsed_seconds"] = float(clock())-t0
        return copy.deepcopy(result)
    except Exception as exc:
        result["max_backlog_reports"] = max_backlog
        try:
            result["elapsed_seconds"] = max(0., float(clock())-t0)
        except Exception:
            pass
        raise ReplayFailure(str(exc), result) from exc
