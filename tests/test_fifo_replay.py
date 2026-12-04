import numpy as np
import pytest

from reproducibility.fifo_replay import ReplayFailure, replay_fifo


class FakeClock:
    def __init__(self):
        self.now = 0.

    def __call__(self):
        return self.now

    def sleep(self, duration):
        self.now += duration


def _raw(T):
    x = np.zeros((T,8,5), dtype=float)
    x[:, :, 4] = 1.
    if T:
        x[0,0,2] = np.nan  # allowed missing field; the reader owns masking
    return x


class StatefulFake:
    def __init__(self, clock, latency=0.):
        self.clock=clock
        self.latency=latency
        self.seen=[]
        self.stored_alarm=None

    def step(self, frame):
        assert frame.base is None
        self.seen.append(frame.copy())
        self.clock.now += self.latency
        if len(self.seen)==2:
            self.stored_alarm={"code":3,"source":"BUS2","onset_est":1,
                               "detected":1,"nested":{"v":np.array([4.])}}
            return [self.stored_alarm]
        return []


def test_fifo_calls_one_owned_frame_at_arrival_and_stamps_immediate_publication():
    c=FakeClock(); model=StatefulFake(c,latency=.15)
    result=replay_fifo(model,_raw(4),"r1",rate_hz=10,clock=c,sleep=c.sleep)
    assert len(model.seen)==4
    assert result["reports"]==4
    assert [call["prefix_reports"] for call in result["calls"]]==[1,2,3,4]
    assert result["max_backlog_reports"]==2
    assert len(result["alarms"])==1
    alarm=result["alarms"][0]
    assert alarm["publish_call_end_seconds"]==pytest.approx(.30)
    assert alarm["actual_published_report_equivalent"]==3
    assert alarm["observed_at_prefix"]==1
    assert alarm["truth_event"] is None and alarm["truth_code"] is None
    assert alarm["truth_source"] is None and alarm["truth_onset"] is None
    model.stored_alarm["source"]="MUTATED"
    model.stored_alarm["nested"]["v"][0]=999.
    assert alarm["source"]=="BUS2"
    assert alarm["nested"]["v"][0]==4.


def test_stateless_predictor_receives_owned_prefix_only_no_future_reports():
    c=FakeClock()

    class PrefixModel:
        def __init__(self): self.lengths=[]
        def predict(self,prefix):
            assert prefix.base is None
            self.lengths.append(len(prefix))
            assert len(prefix)==len(self.lengths)
            # Distinguish future reports and verify they were not supplied.
            assert np.all(prefix[:,1:,4]==1.)
            return None

    model=PrefixModel()
    raw=_raw(5); raw[1:,0,0]=np.arange(1,5)*77
    result=replay_fifo(model,raw,7,rate_hz=30,clock=c,sleep=c.sleep)
    assert model.lengths==[1,2,3,4,5]
    assert len(result["calls"])==5
    assert result["max_backlog_reports"]==0


def test_cumulative_model_outputs_are_deduplicated_by_first_alarm_key():
    c=FakeClock()

    class Cumulative:
        def __init__(self): self.alarms=[]
        def step(self,frame):
            if len(self.alarms)==0:
                self.alarms.append({"code":5,"source":"PMU6","pmu":"PMU6",
                                    "onset":0,"detected":0})
            return {"alarms":self.alarms}

    result=replay_fifo(Cumulative(),_raw(3),0,clock=c,sleep=c.sleep)
    assert len(result["alarms"])==1
    assert result["alarms"][0]["observed_at_prefix"]==0


def test_future_detection_is_rejected_and_failure_contains_prior_published_only():
    c=FakeClock()

    class Failing:
        def __init__(self): self.count=0
        def step(self,frame):
            self.count+=1
            if self.count==1:
                return [{"code":1,"source":"BUS3","onset_est":0,"detected":0}]
            raise RuntimeError("step failed")

    with pytest.raises(ReplayFailure) as caught:
        replay_fifo(Failing(),_raw(3),"bad",clock=c,sleep=c.sleep)
    partial=caught.value.partial
    assert len(partial["alarms"])==1
    assert partial["alarms"][0]["publish_call_end_seconds"]==0.
    assert len(partial["calls"])==1

    class Lookahead:
        def step(self,frame): return [{"code":2,"source":"LINE","detected":1}]
    with pytest.raises(ReplayFailure,match="after the available prefix") as future:
        replay_fifo(Lookahead(),_raw(1),"future",clock=FakeClock(),sleep=lambda _:None)
    assert future.value.partial["alarms"]==[]
