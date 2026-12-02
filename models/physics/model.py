"""Seven-class causal reader with signed network interventions and torque verification."""
import numpy as np

from fast7_model import FastSuccessorEstimator, _on, _pub, _same_event
from bayes_v3.electrical import ElectricalObserver, PRE, POST
from bayes_v3.fault_line import FaultLine
from bayes_v3.torque_innovation import TorqueInnovation, operators as torque_operators


class NetworkObserver:
    def __init__(self):
        self.previous = FastSuccessorEstimator()
        self.network = ElectricalObserver()
        self.adjudicator = FaultLine()
        self.torques = TorqueInnovation()
        # Precompute the ordinary aperture and each single-PMU dropout from
        # the model alone, before the first timed report.
        for available in (255, *(255 ^ (1 << j) for j in range(8))):
            torque_operators(available, False)
        torque_operators(255, True)
        self.losses = {}
        self.last_length = 0
        self.first = self.last = None
        self.history = []
        self.pending = {}
        self.seen = set()

    def _publish(self, alarm, current):
        item = dict(alarm, published=current)
        if not any(_same_event(item, prior) for prior in self.history):
            self.history.append(item)

    def _handle_candidate(self, raw, alarm):
        code = int(alarm["code"])
        onset = _on(alarm)
        if code in (3,5,6):
            return "resolved", None
        if code in (1, 2, 4):
            # Proposals using overlapping reports can be different readings of
            # one physical transition. A clearing is an internal state update.
            if any(abs(k-onset) < PRE + POST for k, _, _, _ in self.network.transitions):
                return "resolved", None
            if code in (1, 2):
                result = self.adjudicator.classify(raw, dict(alarm, published=len(raw)-1), self.history)
                if result is None and len(raw) <= onset + POST:
                    return "defer", None
                if result is not None and result.get("fault_line",{}).get("restoration_like"):
                    return "resolved", None
                return "resolved", result if result is not None else alarm
        return "resolved", alarm

    def predict(self, prefix):
        raw = np.asarray(prefix)
        if raw.ndim != 3 or raw.shape[1:] != (8, 5) or not 1 <= len(raw) <= 720:
            raise ValueError("expected 1 to 720 reports from eight PMUs with five fields")
        if self.last_length and (len(raw) < self.last_length or
                not np.array_equal(raw[0], self.first) or
                not np.array_equal(raw[self.last_length - 1], self.last)):
            self.__init__()
        previous_length = self.last_length
        self.last_length = len(raw)
        self.first, self.last = raw[0].copy(), raw[-1].copy()
        current = len(raw)-1
        switches = self.network.update(raw)
        torques = self.torques.update(raw,self.network.transitions)
        legacy = self.previous.predict(raw)
        buses = (2,5,6,10,19,22,29,39)
        for k in range(max(1,previous_length),len(raw)):
            for j in np.flatnonzero((raw[k,:,4]<=.5) & (raw[k-1,:,4]>.5)):
                self.losses[k,f"PMU{buses[j]}"] = False
        # Stable identities prevent a rejected incumbent proposal from being
        # retested on later samples after a decision has already been made.
        for alarm in legacy:
            ident = (int(alarm["code"]), str(alarm["source"]), str(alarm.get("pmu", "")),
                     _on(alarm), _pub(alarm))
            if ident not in self.seen:
                self.seen.add(ident)
                self.pending[ident] = dict(alarm)
        for alarm in switches:
            self._publish(alarm, current)
        for alarm in torques:
            onset = _on(alarm)
            lo, hi = max(1, onset-10), min(len(raw),onset+11)
            loss = np.argwhere((raw[lo:hi,:,4]<=.5) & (raw[lo-1:hi-1,:,4]>.5))
            if len(loss)==1:
                j = int(loss[0,1])
                site = buses[j]
                alarm = dict(alarm, code=6,pmu=f"PMU{site}",onset_est=min(onset,lo+int(loss[0,0])))
                self.losses[lo+int(loss[0,0]),f"PMU{site}"] = True
            if not any(int(e["code"]) in (3,6) and abs(_on(e)-onset)<=10 for e in self.history):
                self._publish(alarm,current)
        for (start,site),resolved in tuple(self.losses.items()):
            if resolved or current<start+34:
                continue
            # The missing-channel evidence is exact. Allow time for a
            # concurrent machine input to identify the physical component.
            prior = next((a for a in legacy if int(a["code"])==6 and a.get("pmu")==site
                          and abs(_on(a)-start)<=11),None)
            item = (dict(prior) if prior is not None else
                    dict(code=5,source=site,pmu=site,onset_est=start,detected=start,route="availability"))
            self._publish(item,current)
            self.losses[start,site] = True
        for ident, alarm in sorted(self.pending.copy().items(), key=lambda it: _pub(it[1])):
            status, decision = self._handle_candidate(raw, alarm)
            if status != "defer":
                self.pending.pop(ident)
                if decision is not None:
                    self._publish(decision, current)
        return [dict(a) for a in self.history]


def build(seed=7):
    """All observer parameters are fixed. The seed is reserved for replay compatibility."""
    return NetworkObserver()
