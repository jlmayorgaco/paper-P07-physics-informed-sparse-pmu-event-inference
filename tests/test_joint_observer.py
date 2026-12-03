import builtins

import numpy as np

from models.joint_observer import JointObserver


class _Electrical:
    def __init__(self, events=()):
        self.events = list(events)
        self.emitted = set()
        self.active = {}
        self.transitions = []
        self.last_transition = -11

    def update(self, raw):
        fresh = []
        for i, event in enumerate(self.events):
            if len(raw) >= event["at"] and i not in self.emitted:
                self.emitted.add(i)
                t = int(event.get("onset", event.get("onset_est")))
                alarm = {k: v for k, v in event.items() if k not in {"at"}}
                alarm.setdefault("detected", len(raw)-1)
                alarm.setdefault("published", len(raw)-1)
                closing = bool(alarm.get("closing", False))
                self.transitions.append((t, int(alarm["code"]), str(alarm["source"]), closing))
                if closing:
                    self.active.pop((int(alarm["code"]), str(alarm["source"])), None)
                else:
                    self.active[(int(alarm["code"]), str(alarm["source"]))] = (t, np.ones(8))
                    fresh.append(alarm)
                self.last_transition = t
        return fresh


class _Torque:
    def __init__(self, events=()):
        self.events = list(events)
        self.emitted = set()
        self.pulses = []

    def update(self, raw, transitions=()):
        fresh = []
        for i, e in enumerate(self.events):
            if len(raw) >= e["at"] and i not in self.emitted:
                self.emitted.add(i)
                code = int(e.get("code", 3))
                if code == 3:
                    pulse = {"site": e["source"], "onset": e["onset"], "end": None,
                             "site_index": 0, "scale": 1.0}
                    self.pulses.append(pulse)
                alarm = {k: v for k, v in e.items() if k not in {"at", "onset"}}
                alarm.setdefault("code", code)
                alarm.setdefault("source", e.get("source", ""))
                alarm.setdefault("onset_est", e["onset"])
                alarm.setdefault("detected", len(raw)-1)
                alarm.setdefault("published", len(raw)-1)
                fresh.append(alarm)
        return fresh


class _Load:
    def __init__(self): self.history = []
    def accept(self, raw, onset, proposal_site):
        self.history.append({"onset": onset, "site": proposal_site, "end": None})
        return {"decision": "birth", "site": proposal_site, "amplitude": 1.0, "log_bf": 1.2}


class _Integrity:
    def __init__(self, callback=None):
        self.callback = callback or (lambda raw, onset, torque, load: {"decision": "continue", "usable": True})
        self.calls = []
        self.accepted = []
    def score(self, raw, onset, torque_history=(), load_history=()):
        self.calls.append((len(raw), onset))
        return self.callback(raw, onset, torque_history, load_history)
    def accept(self, result): self.accepted.append(dict(result))


class _Faultline:
    def __init__(self, result=None): self.calls = 0; self.result = result
    def classify(self, raw, proposal, history):
        self.calls += 1
        return self.result


def _components(*, electrical=(), torque=(), integrity=None, faultline=None):
    faultline = faultline or _Faultline()
    return {"electrical": _Electrical(electrical), "torque": _Torque(torque), "load": _Load(),
            "integrity": integrity or _Integrity(), "faultline": faultline,
            "faultline_factory": lambda: faultline}


def _raw(n=250):
    x = np.zeros((n, 8, 5), np.float32)
    x[..., 2] = 100.
    x[..., 4] = 1.
    return x


def test_build_path_never_imports_or_instantiates_legacy_chain(monkeypatch):
    original_import = builtins.__import__
    forbidden = {"fast7_model", "bayes_v3.model"}
    def guarded(name, *args, **kwargs):
        if name in forbidden:
            raise AssertionError(f"legacy module imported: {name}")
        return original_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", guarded)
    reader = JointObserver(_components=_components())
    assert reader.predict(_raw(60)) == []


def test_joint_physical_map_reclassifies_e_step_without_faultline(monkeypatch):
    electrical = [{"at": 40, "code": 1, "source": "BUS10", "onset_est": 36}]
    integrity = _Integrity(lambda raw, onset, torque, load: {
        "decision": "physical", "usable": True, "family": "line", "site": "LINE6-11",
        "source": "LINE6-11", "logBayes": 2.5})
    fl = _Faultline()
    reader = JointObserver(_components=_components(electrical=electrical, integrity=integrity, faultline=fl))
    alarms = reader.predict(_raw(60))
    assert len(alarms) == 1
    assert alarms[0]["code"] == 2
    assert alarms[0]["source"] == "LINE6-11"
    assert fl.calls == 0


def test_insufficient_joint_window_uses_faultline_fallback_only_for_12():
    electrical = [{"at": 40, "code": 1, "source": "BUS10", "onset_est": 36}]
    integrity = _Integrity(lambda raw, onset, torque, load: {
        "decision": "continue", "usable": False, "reason": "insufficient_available_pmus"})
    fl = _Faultline({"code": 1, "source": "BUS10", "onset_est": 36, "detected": 39})
    reader = JointObserver(_components=_components(electrical=electrical, integrity=integrity, faultline=fl))
    alarms = reader.predict(_raw(60))
    assert len(alarms) == 1
    assert fl.calls == 1


def test_first_load_keeps_frozen_acceptance_without_integrity_gaussian():
    electrical = [{"at": 40, "code": 4, "source": "BUS25", "onset_est": 36}]
    integrity = _Integrity()
    reader = JointObserver(_components=_components(electrical=electrical, integrity=integrity))
    alarms = reader.predict(_raw(60))
    assert len(alarms) == 1 and alarms[0]["code"] == 4
    assert alarms[0]["source"] == "BUS25"
    assert integrity.calls == []
    assert len(reader.load.history) == 1


def test_electrical_load_clear_updates_joint_load_history_end():
    electrical = [{"at": 40, "code": 4, "source": "BUS25", "onset_est": 36},
                  {"at": 70, "code": 4, "source": "BUS25", "onset_est": 66, "closing": True}]
    reader = JointObserver(_components=_components(electrical=electrical))
    alarms = reader.predict(_raw(80))
    assert len(alarms) == 1 and alarms[0]["code"] == 4
    assert reader.load.history[0]["end"] == 66


def test_early_curvature_before_integrity_aperture_is_safe():
    class NeedsFullWindow(_Integrity):
        def score(self, raw, onset, torque_history=(), load_history=()):
            raise AssertionError("IntegrityGaussian called without a complete 24+4 window")

    integrity = NeedsFullWindow()
    reader = JointObserver(_components=_components(integrity=integrity))
    x = _raw(11)
    x[7:, 0, 0] += .02  # E-bank >5 curvature at report 11; onset estimate is report 7.
    assert reader.predict(x) == []
    assert integrity.calls == []


def test_loss_without_torque_publishes_once_after_preregistered_horizon_and_recovery_is_silent():
    x = _raw(180)
    x[100:140, 3, :] = 0
    reader = JointObserver(_components=_components())
    alarms = reader.predict(x[:137])
    assert alarms == []  # wait through the preregistered T/E association horizon
    alarms = reader.predict(x[:139])
    assert len(alarms) == 1
    assert alarms[0]["code"] == 5 and alarms[0]["source"] == alarms[0]["pmu"] == "PMU10"
    assert alarms[0]["published"] == 138
    assert reader.predict(x) == alarms


def test_mixed_torque_and_one_loss_publish_one_code6_with_separate_source_and_pmu():
    x = _raw(150)
    x[78:, 4, :] = 0
    torque = [{"at": 104, "onset": 75, "source": "BUS37"}]
    integrity = _Integrity(lambda raw, onset, history, loads: {
        "decision": "physical", "usable": True, "family": "torque", "site": "BUS37"})
    reader = JointObserver(_components=_components(torque=torque, integrity=integrity))
    alarms = reader.predict(x)
    assert len(alarms) == 1
    assert alarms[0]["code"] == 6
    assert alarms[0]["source"] == "BUS37"
    assert alarms[0]["pmu"] == "PMU19"
    assert reader.losses[(78, "PMU19")] is True


def test_alarm_is_immutable_after_publication_even_if_torque_arrives_late():
    x = _raw(180)
    x[100:145, 3, :] = 0
    torque = [{"at": 145, "onset": 102, "source": "BUS37"}]
    integrity = _Integrity(lambda raw, onset, history, loads: {
        "decision": "physical", "usable": True, "family": "torque", "site": "BUS37"})
    reader = JointObserver(_components=_components(torque=torque, integrity=integrity))
    first = reader.predict(x[:139])
    frozen = [dict(item) for item in first]
    assert len(frozen) == 1 and frozen[0]["code"] == 5
    later = reader.predict(x)
    assert first == frozen
    assert any(item["code"] == 5 for item in later)
    assert any(item["code"] == 3 for item in later)


def test_short_bias_birth_rolls_back_electrical_step_without_alarm_or_state_commit():
    x = _raw(180)
    x[100:150, 1, 0] += .015
    x[100:150, 1, 2] += 25.
    electrical = [{"at": 104, "code": 1, "source": "BUS12", "onset_est": 100}]
    def score(raw, onset, torque, load):
        if onset == 100 and len(raw) >= 104:
            return {"decision": "bias_birth", "usable": True, "family": "bias", "pmu": "PMU5",
                    "onset": 100, "amplitude": 1.0, "logBayes": 3.2}
        return {"decision": "continue", "usable": True}
    integrity = _Integrity(score)
    reader = JointObserver(_components=_components(electrical=electrical, integrity=integrity))
    alarms = reader.predict(x)
    assert alarms == []
    assert reader.electrical.transitions == []
    assert integrity.accepted == []


def test_short_bias_veto_does_not_veto_full_window_torque_at_24_post():
    electrical = [{"at": 40, "code": 1, "source": "BUS12", "onset_est": 36}]
    torque = [{"at": 60, "onset": 36, "source": "BUS37"}]
    integrity = _Integrity(lambda raw, onset, torque, load: {
        "decision": "bias_birth", "usable": True, "family": "bias", "pmu": "PMU5",
        "onset": onset, "amplitude": .2})
    reader = JointObserver(_components=_components(electrical=electrical, torque=torque,
                                                    integrity=integrity))
    alarms = reader.predict(_raw(70))
    assert len(alarms) == 1 and alarms[0]["code"] == 3
    assert alarms[0]["source"] == "BUS37"
    assert reader.electrical.transitions == []
    assert integrity.accepted == []


def test_full_window_bias_publishes_full_proposal_and_seeds_open_bias_state():
    torque = [{"at": 60, "onset": 36, "code": 7, "source": "PMU5", "pmu": "PMU5",
               "pmu_index": 1, "input_end": None, "route": "joint_predictive_bias",
               "log_bayes_factor": 5.2, "amplitude_scale": .8}]
    integrity = _Integrity()
    reader = JointObserver(_components=_components(torque=torque, integrity=integrity))
    alarms = reader.predict(_raw(70))
    assert len(alarms) == 1
    assert alarms[0]["code"] == 7 and alarms[0]["source"] == "PMU5"
    assert alarms[0]["pmu_index"] == 1 and alarms[0]["route"] == "joint_predictive_bias"
    assert alarms[0]["published"] == 59
    assert integrity.accepted == [{"decision": "bias_birth", "pmu_index": 1,
                                   "pmu": "PMU5", "onset": 36}]


def test_full_window_bias_ending_before_publication_does_not_seed_active_state():
    torque = [{"at": 60, "onset": 36, "code": 7, "source": "PMU5", "pmu": "PMU5",
               "pmu_index": 1, "input_end": 55, "route": "joint_predictive_bias"}]
    integrity = _Integrity()
    reader = JointObserver(_components=_components(torque=torque, integrity=integrity))
    alarms = reader.predict(_raw(70))
    assert len(alarms) == 1 and alarms[0]["code"] == 7
    assert alarms[0]["input_end"] == 55
    assert integrity.accepted == []


def test_bias_end_vetoes_electrical_load_birth_without_creating_a_load_alarm():
    electrical = [{"at": 40, "code": 4, "source": "BUS25", "onset_est": 36}]
    integrity = _Integrity(lambda raw, onset, torque, load: {
        "decision": "bias_end", "usable": True, "family": "bias", "pmu": "PMU5", "onset": onset})
    components = _components(electrical=electrical, integrity=integrity)
    components["load"].history.append({"onset": 5, "site": "BUS25", "end": 20})
    reader = JointObserver(_components=components)
    alarms = reader.predict(_raw(60))
    assert alarms == []
    assert len(reader.load.history) == 1
    assert reader.electrical.transitions == []
    assert integrity.accepted[0]["decision"] == "bias_end"


def test_joint_physical_relabel_updates_electrical_active_state_and_transition():
    electrical = [{"at": 40, "code": 1, "source": "BUS10", "onset_est": 36}]
    integrity = _Integrity(lambda raw, onset, torque, load: {
        "decision": "physical", "usable": True, "family": "line", "site": "LINE6-11",
        "source": "LINE6-11"})
    reader = JointObserver(_components=_components(electrical=electrical, integrity=integrity))
    alarms = reader.predict(_raw(60))
    assert alarms[0]["code"] == 2 and alarms[0]["source"] == "LINE6-11"
    assert list(reader.electrical.active) == [(2, "LINE6-11")]
    assert reader.electrical.transitions == [(36, 2, "LINE6-11", False)]


def test_electrical_torque_misidentification_rolls_back_without_early_torque_alarm():
    electrical = [{"at": 40, "code": 1, "source": "BUS10", "onset_est": 36}]
    integrity = _Integrity(lambda raw, onset, torque, load: {
        "decision": "physical", "usable": True, "family": 3, "site": "BUS12"})
    reader = JointObserver(_components=_components(electrical=electrical, integrity=integrity))
    assert reader.predict(_raw(60)) == []
    assert reader.electrical.transitions == []
    assert reader.electrical.active == {}
    assert reader.load.history == []


def test_integrity_torque_site_does_not_replace_joint_torque_source():
    torque = [{"at": 80, "onset": 40, "source": "BUS37"}]
    integrity = _Integrity(lambda raw, onset, history, loads: {
        "decision": "physical", "usable": True, "family": 3, "site": "BUS4"})
    reader = JointObserver(_components=_components(torque=torque, integrity=integrity))
    alarms = reader.predict(_raw(90))
    assert len(alarms) == 1
    assert alarms[0]["code"] == 3
    assert alarms[0]["source"] == "BUS37"
    assert alarms[0]["published"] == 79


def test_chunked_prefixes_idempotence_and_second_torque_pulse():
    torque = [{"at": 80, "onset": 40, "source": "BUS37"},
              {"at": 210, "onset": 170, "source": "BUS37"}]
    integrity = _Integrity(lambda raw, onset, history, loads: {
        "decision": "physical", "usable": True, "family": "torque", "site": "BUS37"})
    reader = JointObserver(_components=_components(torque=torque, integrity=integrity))
    x = _raw(240)
    outputs = []
    for end in (17, 89, 90, 160, 239):
        outputs = reader.predict(x[:end])
    assert reader.predict(x[:239]) == outputs
    assert [a["onset_est"] for a in outputs] == [40, 170]
    assert all(a["code"] == 3 for a in outputs)


def test_common_window_decoder_runs_latest_prefix_without_losing_electrical_reports():
    components = _components(electrical=[{"at": 40, "code": 4, "source": "BUS25", "onset_est": 36}])
    calls = []
    torque = components["torque"]
    torque.latest_window_only = True
    torque.update = lambda raw, transitions=(): calls.append(len(raw)) or []
    reader = JointObserver(_components=components)
    x = _raw(120)
    first = reader.predict(x[:80])
    assert calls == [80]
    assert len(first) == 1 and first[0]["published"] == 39
    assert reader.predict(x[:80]) == first
    assert calls == [80]
    reader.predict(x)
    assert calls == [80, 120]
    assert reader._cursor == 120


def test_restoration_and_new_bias_share_one_ledger_without_duplicate_acceptance():
    components = _components()
    torque = components["torque"]
    torque.biases = [{"pmu_index": 7, "onset": 30, "end": 50}]
    integrity = components["integrity"]
    integrity.active_biases = {7: 30}  # stale independent state from first bias
    reader = JointObserver(_components=components)
    assert reader._sync_bias_history(60)
    assert integrity.active_biases == {}
    torque.biases.append({"pmu_index": 7, "onset": 80, "end": None})
    proposal = {"code": 7, "source": "PMU39", "pmu": "PMU39", "pmu_index": 7,
                "onset_est": 80, "detected": 85, "published": 85}
    reader._handle_torque(_raw(86), 85, proposal)
    assert integrity.active_biases == {7: 80}
    assert integrity.accepted == []  # no second commit to an independent ledger
    assert len(reader.history) == 1


def test_short_bias_end_cannot_violate_long_decoder_duration_prior():
    components = _components()
    components["torque"].biases = [{"pmu_index": 1, "onset": 30, "end": None}]
    components["torque"].bias_duration_bounds = (20, 60)
    integrity = components["integrity"]
    integrity.active_biases = {1: 30}
    integrity.callback = lambda raw, onset, torque, load: {
        "decision": "bias_end", "pmu_index": 1, "onset": onset, "usable": True}
    reader = JointObserver(_components=components)
    rejected = reader._integrity_score(_raw(80), 40)
    assert rejected["decision"] == "continue"
    assert components["torque"].biases[0]["end"] is None
    assert integrity.accepted == []
    accepted = reader._integrity_score(_raw(80), 55)
    assert accepted["decision"] == "bias_end"
    assert components["torque"].biases[0]["end"] == 55
