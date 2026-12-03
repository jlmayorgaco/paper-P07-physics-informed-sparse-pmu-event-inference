"""Independent seven-class joint observer without the legacy estimator chain.

The reader combines the incremental electrical response bank, causal Gaussian
integrity adjudication, finite-history torque/load models, and an availability
loss ledger. It never imports or instantiates FastSuccessorEstimator or
NetworkObserver. Electrical reports are processed individually. A common-window
decoder, when selected by its weights, evaluates the latest window once per call.
"""
from __future__ import annotations

import copy
import os
from pathlib import Path
import sys
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WEIGHTS = ROOT / "output/review_campaign_20261203/weights/joint_torque.npz"
PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
E_PRE, E_POST = 7, 4
E_WINDOW = E_PRE + E_POST
E_SCALE = np.array([.002, .002, 7., .015])
LOSS_WAIT_REPORTS = 38  # E/T completion and ±10-report association horizon, fixed pre-evaluation.


def _component_factory(weights=None):
    """Load only the fast, finite-bank components used by this reader."""
    runtime = Path(os.environ.get("P07_RUNTIME_ROOT", ROOT / "output/reproducibility/runtime")).resolve()
    source = runtime / "src"
    if not source.is_dir():
        source = ROOT / "src"
    if str(source) not in sys.path:
        sys.path.insert(0, str(source))
    from bayes_v3.electrical import ElectricalObserver
    from models.joint_window import JointTorque
    from models.joint_load import JointLoad
    from models.joint_integrity import IntegrityGaussian
    weight_path = Path(weights) if weights is not None else DEFAULT_WEIGHTS
    if weight_path.is_dir():
        weight_path = weight_path / "joint_torque.npz"
    if not weight_path.is_file():
        raise FileNotFoundError(weight_path)
    with np.load(weight_path, allow_pickle=False) as metadata:
        changepoint = bool(metadata["changepoint_decoder"]) if "changepoint_decoder" in metadata else False
    if changepoint:
        from models.joint_changepoint import JointChangePoint
        torque = JointChangePoint(weight_path)
    else:
        torque = JointTorque(weight_path)
    return {
        "electrical": ElectricalObserver(),
        "torque": torque,
        "load": JointLoad(weight_path),
        "integrity": IntegrityGaussian(weight_path),
        "faultline_factory": _faultline_factory,
    }


def _faultline_factory():
    # Loaded only when joint Gaussian evidence cannot classify a code 1/2 step.
    from bayes_v3.fault_line import build_fault_line
    return build_fault_line()


def _on(alarm: dict) -> int:
    return int(alarm.get("onset_est", alarm.get("detected", alarm.get("published", 0))))


def _pub(alarm: dict) -> int:
    return int(alarm.get("published", alarm.get("detected", 0)))


def _same_event(left: dict, right: dict) -> bool:
    """Causal event deduplication, including mixed torque/dropout identity."""
    code = int(left.get("code", 0))
    if code != int(right.get("code", 0)) or str(left.get("source", "")) != str(right.get("source", "")):
        return False
    if code == 6 and str(left.get("pmu") or "") != str(right.get("pmu") or ""):
        return False
    if code in (5, 7) and str(left.get("pmu") or left.get("source", "")) != str(
            right.get("pmu") or right.get("source", "")):
        return False
    if code == 6 and _pub(left) == _pub(right) and int(left.get("detected", _pub(left))) == int(
            right.get("detected", _pub(right))):
        return True
    return abs(_on(left) - _on(right)) <= 3


def _family_code(result: dict | None) -> int | None:
    if not result:
        return None
    value = result.get("family", result.get("code"))
    if isinstance(value, str):
        value = {"fault": 1, "line": 2, "line_opening": 2, "torque": 3,
                 "load": 4, "loss": 5, "mixed": 6, "bias": 7}.get(value.lower(), value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _copy_active(active):
    return {key: tuple(np.copy(value) if isinstance(value, np.ndarray) else value for value in val)
            if isinstance(val, tuple) else copy.deepcopy(val) for key, val in active.items()}


class JointObserver:
    """Incremental seven-family reader with no legacy successor chain."""
    def __init__(self, weights=None, *, _components=None, _factory=None):
        self.weights = weights
        self._factory = _factory or _component_factory
        self._provided_components = _components
        self._reset()

    def _reset(self):
        components = self._provided_components if self._provided_components is not None else self._factory(self.weights)
        self.electrical = components["electrical"]
        self.torque = components["torque"]
        self.load = components["load"]
        self.integrity = components["integrity"]
        self._faultline = components.get("faultline")
        self._faultline_factory = components.get("faultline_factory", _faultline_factory)
        self.history: list[dict] = []
        self.losses: dict[tuple[int, str], bool] = {}
        self._last_prefix = None
        self._cursor = 0

    def _append(self, alarm: dict) -> None:
        if not any(_same_event(alarm, prior) for prior in self.history):
            self.history.append(dict(alarm))

    @staticmethod
    def _curvature(prefix: np.ndarray) -> tuple[bool, int]:
        """Use the E-bank's original >5 whitened-curvature pretest causally."""
        if len(prefix) < E_WINDOW:
            return False, max(0, len(prefix) - E_POST)
        segment = prefix[-E_WINDOW:]
        left, right = segment[E_PRE-2:E_PRE], segment[E_PRE:E_PRE+2]
        present = (segment[E_PRE-2:E_PRE+2, :, 4] > .5).all(axis=0)
        if present.sum() < 3:
            return False, len(prefix) - E_POST
        d = (right[1, :, :4] - left[1, :, :4]) - 2 * (left[1, :, :4] - left[0, :, :4])
        d[:, 1] = (d[:, 1] + np.pi) % (2*np.pi) - np.pi
        d[:, 3] = (d[:, 3] + 180.) % 360. - 180.
        d[-1, 3] = 0.
        return bool(np.max(np.abs(d[present] / E_SCALE)) > 5.), len(prefix) - E_POST

    def _record_losses(self, prefix: np.ndarray) -> None:
        if len(prefix) < 2:
            return
        old, new = prefix[-2], prefix[-1]
        for channel in np.flatnonzero((new[:, 4] <= .5) & (old[:, 4] > .5)):
            self.losses[(len(prefix)-1, f"PMU{PMUS[int(channel)]}")] = False

    def _rollback_electrical(self, snapshot: dict, onset: int) -> bool:
        """Remove a same-report E transition adjudicated as a PMU bias."""
        transitions = self.electrical.transitions
        prior = snapshot["transitions"]
        new = transitions[len(prior):]
        if not new or not any(abs(int(t[0])-int(onset)) <= 5 for t in new):
            return False
        self.electrical.active = snapshot["active"]
        self.electrical.transitions = prior
        self.electrical.last_transition = snapshot["last_transition"]
        return True

    def _integrity_score(self, prefix: np.ndarray, onset: int) -> dict | None:
        # IntegrityGaussian requires the complete 24-pre/4-post window. A
        # quick E curvature flag may occur before that aperture is available.
        if int(onset) < 24 or int(onset) + 4 > len(prefix):
            return None
        self._sync_bias_history(len(prefix)-1)
        result = self.integrity.score(prefix, int(onset),
                                     torque_history=self.torque.pulses,
                                     load_history=self.load.history)
        if result and result.get("decision") == "bias_end":
            pmu = result.get("pmu_index")
            remembered = next((bias for bias in reversed(getattr(self.torque, "biases", ()))
                               if bias.get("end") is None and int(bias["pmu_index"]) == pmu), None)
            bounds = getattr(self.torque, "bias_duration_bounds", None)
            if remembered is not None and bounds is not None and not (
                    bounds[0] <= int(onset)-int(remembered["onset"]) <= bounds[1]):
                return {"decision": "continue", "family": "continue", "usable": True,
                        "reason": "endpoint_outside_registered_bias_duration_support"}
            self.integrity.accept(result)
            for bias in reversed(getattr(self.torque, "biases", ())):
                if bias.get("end") is None and int(bias["pmu_index"]) == pmu:
                    bias["end"] = int(onset)
                    break
        return result

    def _sync_bias_history(self, current: int) -> bool:
        """Expose the decoder's single bias ledger to the short adjudicator."""
        biases = getattr(self.torque, "biases", None)
        if biases is None or not hasattr(self.integrity, "active_biases"):
            return False
        active = {int(item["pmu_index"]): int(item["onset"]) for item in biases
                  if int(item["onset"]) <= current and
                  (item.get("end") is None or int(item["end"]) > current)}
        self.integrity.active_biases = active
        return True

    def _rollback_load_end(self, onset: int, result: dict) -> None:
        index = result.get("end_index")
        if index is None or int(index) >= len(self.load.history):
            return
        item = self.load.history[int(index)]
        if item.get("end") is not None:
            return
        item["end"] = int(onset)
        key = (4, str(item["site"]))
        state = self.electrical.active.get(key)
        if state is not None and int(state[0]) == int(item["onset"]):
            self.electrical.active.pop(key, None)
        self.electrical.transitions.append((int(onset), 4, str(item["site"]), True))

    def _relabel_electrical(self, snapshot: dict, onset: int, code: int, source: str) -> None:
        """Make E's active ledger match the accepted joint physical label."""
        old_keys = []
        for key, state in tuple(self.electrical.active.items()):
            if int(state[0]) == int(onset) and key != (int(code), str(source)):
                old_keys.append((key, state))
        for key, state in old_keys:
            self.electrical.active.pop(key, None)
            self.electrical.active.setdefault((int(code), str(source)), state)
        prior_len = len(snapshot["transitions"])
        for index in range(prior_len, len(self.electrical.transitions)):
            transition = self.electrical.transitions[index]
            if int(transition[0]) == int(onset) and not bool(transition[3]):
                self.electrical.transitions[index] = (transition[0], int(code), str(source), transition[3])

    def _sync_load_closures(self, transitions) -> None:
        for onset, code, site, closing in transitions:
            if int(code) != 4 or not bool(closing):
                continue
            match = next((item for item in reversed(self.load.history)
                          if item.get("end") is None and str(item.get("site", "")) == str(site)
                          and int(item["onset"]) < int(onset)), None)
            if match is not None:
                match["end"] = int(onset)

    def _handle_electrical(self, prefix: np.ndarray, current: int, proposal: dict,
                           snapshot: dict) -> bool:
        code, onset = int(proposal.get("code", 0)), _on(proposal)
        # Preserve the frozen E policy: the first native load is accepted
        # without Gaussian adjudication when no load has yet been remembered.
        evidence = None if code == 4 and not self.load.history else self._integrity_score(prefix, onset)
        if evidence and evidence.get("decision") == "bias_birth":
            self._rollback_electrical(snapshot, onset)
            # The short electrical aperture may veto its provisional physical
            # transition, but it cannot publish or commit a bias birth. The
            # full 48-report torque model owns code 7 and its state transition.
            return True
        family = _family_code(evidence)
        source = str(evidence.get("source", evidence.get("site", ""))) if evidence else ""
        if (code in (1, 2, 4) and evidence
                and evidence.get("decision") == "physical" and family == 3):
            # Integrity may recognize torque in this short E aperture, but
            # E has neither the torque bank's 24-post timing nor authority to
            # publish it. Roll back its provisional transition; JointTorque
            # will assess the event at its own causal window and keep its site.
            self._rollback_electrical(snapshot, onset)
            return True
        if evidence and evidence.get("decision") == "physical" and family in (1, 2, 3, 4) and source:
            proposal = dict(proposal, code=family, source=source)
            code = family
            self._relabel_electrical(snapshot, onset, family, source)
        elif code in (1, 2) and (evidence is None or evidence.get("usable") is False
                                 or evidence.get("decision") in {"insufficient", "unavailable"}
                                 or (evidence.get("decision") == "physical" and (family not in (1, 2) or not source))):
            # The legacy physical FaultLine is a lazy fallback only when the
            # joint Gaussian has no usable family/site contrast.
            if self._faultline is None:
                self._faultline = self._faultline_factory()
            refined = self._faultline.classify(prefix, dict(proposal, published=current), self.history)
            if refined is not None:
                proposal = refined
                code = int(refined.get("code", code))
        elif code in (1, 2, 4) and evidence and evidence.get("usable") is not False and evidence.get("decision") != "physical":
            # Any usable non-physical joint verdict vetoes this E transition.
            # bias_end only updates instrument state; it is never a new alarm.
            self._rollback_electrical(snapshot, onset)
            return True
        if code == 4:
            proposal_source = str(proposal.get("source", ""))
            result = self.load.accept(prefix, onset, str(proposal.get("source", "")))
            if result is None:
                return False
            if result.get("decision") != "birth":
                self._rollback_electrical(snapshot, onset)
                if result.get("decision") == "end":
                    self._rollback_load_end(onset, result)
                return True
            accepted_source = str(result.get("site", proposal_source))
            if accepted_source != proposal_source:
                old_key, new_key = (4, proposal_source), (4, accepted_source)
                state = self.electrical.active.pop(old_key, None)
                if state is not None and new_key not in self.electrical.active:
                    self.electrical.active[new_key] = state
                self.electrical.transitions[:] = [
                    (t[0], t[1], accepted_source, t[3])
                    if int(t[0]) == onset and int(t[1]) == 4 and str(t[2]) == proposal_source and not bool(t[3])
                    else t for t in self.electrical.transitions]
            proposal = dict(proposal, source=accepted_source,
                            route="joint_predictive_load", amplitude_scale=float(result.get("amplitude", 1.0)))
            if result.get("log_bf") is not None:
                proposal["log_bayes_factor"] = float(result["log_bf"])
            else:
                proposal["decision_reason"] = result.get("reason", "initial_native_acceptance")
        proposal = dict(proposal, published=int(current), detected=int(proposal.get("detected", current)))
        self._append(proposal)
        return True

    def _handle_torque(self, prefix: np.ndarray, current: int, proposal: dict) -> None:
        if int(proposal.get("code", 3)) == 7:
            # JointTorque has already compared the full-window bias and
            # physical hypotheses. Preserve its complete alarm record and
            # seed IntegrityGaussian's state only for a bias still active at
            # publication; otherwise a later short-window end fit would see
            # an instrument state that was already over.
            alarm = dict(proposal, published=int(current),
                         detected=int(proposal.get("detected", current)))
            self._append(alarm)
            input_end = proposal.get("input_end")
            shared_bias_state = self._sync_bias_history(current)
            if not shared_bias_state and (input_end is None or int(input_end) > int(current)):
                pmu_index = proposal.get("pmu_index")
                if pmu_index is not None:
                    self.integrity.accept({
                        "decision": "bias_birth",
                        "pmu_index": int(pmu_index),
                        "pmu": proposal.get("pmu", proposal.get("source")),
                        "onset": _on(proposal),
                    })
            return
        onset = _on(proposal)
        physical_source = str(proposal.get("source", ""))
        associated = [(loss_onset, pmu) for (loss_onset, pmu), resolved in self.losses.items()
                      if not resolved and abs(loss_onset-onset) <= 10]
        alarm = dict(proposal, source=physical_source, detected=int(proposal.get("detected", current)),
                     published=int(current))
        if len(associated) == 1:
            loss_onset, pmu = associated[0]
            alarm.update(code=6, pmu=pmu, onset_est=min(onset, loss_onset),
                         route="joint_physical_with_pmu_loss")
            self.losses[(loss_onset, pmu)] = True
        else:
            alarm["code"] = 3
        self._append(alarm)

    def _publish_resolved_losses(self, current: int) -> None:
        for (start, pmu), resolved in tuple(self.losses.items()):
            if resolved or current < start + LOSS_WAIT_REPORTS:
                continue
            item = {"code": 5, "source": pmu, "pmu": pmu, "onset_est": start,
                    "detected": start, "published": int(current), "route": "joint_availability_loss"}
            self._append(item)
            self.losses[(start, pmu)] = True

    def _step(self, prefix: np.ndarray, *, run_window: bool = True) -> None:
        current = len(prefix) - 1
        self._record_losses(prefix)
        snapshot = {"active": _copy_active(self.electrical.active),
                    "transitions": list(self.electrical.transitions),
                    "last_transition": self.electrical.last_transition}
        switches = self.electrical.update(prefix)
        self._sync_load_closures(self.electrical.transitions[len(snapshot["transitions"]):])
        # Integrity adjudication can roll back an E transition before torque
        # history is updated, so the latter never inherits a false change.
        for proposal in switches:
            self._handle_electrical(prefix, current, proposal, snapshot)
        # Always run joint torque after current electrical transitions, even
        # with no switch proposals; its update is incremental over this prefix.
        set_load_history = getattr(self.torque, "set_load_history", None)
        if run_window and set_load_history is not None:
            set_load_history(self.load.history)
        torque_proposals = (self.torque.update(prefix, self.electrical.transitions)
                            if run_window else [])
        for proposal in torque_proposals:
            self._handle_torque(prefix, current, proposal)
        # Run the integrity model without an E proposal only when the shared
        # cheap >5 curvature pretest fires. Its window remains prefix-causal.
        pretest, onset = self._curvature(prefix)
        if pretest and not any(abs(_on(a)-onset) <= 1 for a in switches) and not any(
                abs(_on(a)-onset) <= 1 for a in torque_proposals):
            snapshot2 = snapshot
            evidence = self._integrity_score(prefix, onset)
            if evidence and evidence.get("decision") == "bias_birth":
                self._rollback_electrical(snapshot2, onset)
        self._publish_resolved_losses(current)

    def predict(self, prefix):
        raw = np.asarray(prefix, dtype=np.float32)
        if raw.ndim != 3 or raw.shape[1:] != (8, 5) or not 1 <= len(raw) <= 720:
            raise ValueError("expected 1 to 720 reports from eight PMUs with five fields")
        if not np.isfinite(raw).all():
            raise ValueError("PMU prefix must be finite")
        if self._last_prefix is not None and (len(raw) < len(self._last_prefix) or
                not np.array_equal(raw[:len(self._last_prefix)], self._last_prefix)):
            self._reset()
        start = self._cursor
        latest_window_only = bool(getattr(self.torque, "latest_window_only", False))
        for end in range(start + 1, len(raw) + 1):
            self._step(raw[:end], run_window=not latest_window_only or end == len(raw))
        self._cursor = len(raw)
        self._last_prefix = raw.copy()
        return [dict(item) for item in self.history]


def build(weights=None):
    """Build the standalone observer with the requested joint weights bundle."""
    return JointObserver(weights)
