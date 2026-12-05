import numpy as np
import pytest

from models.switch_pair import SwitchBank, SwitchReader, edge_vectors, merge_calls


def fixture_bank():
    on = np.zeros((2,8,4))
    on[0,0,0] = -.12
    on[1,1,0] = -.08
    return SwitchBank(dict(codes=[1,2],sites=['BUS32','LINE1-39'],durations=[10,10],
                           on=on,off=-on),np.eye(24))


def fixture_signal(switch=True):
    x = np.zeros((150,8,5))
    x[...,4] = 1
    x[90:100 if switch else len(x),0,0] = -.12
    return x


def test_two_edges_required_and_source_recovered_without_seeing_future():
    bank = fixture_bank()
    pubs = np.arange(75,150,3)
    x = fixture_signal()
    calls = merge_calls([],bank.proposals(x,pubs),8,[])
    assert len(calls)==1
    assert (calls[0]['code'],calls[0]['source'])==(1,'BUS32')
    assert 100 <= calls[0]['published'] <= 105
    assert bank.proposals(fixture_signal(False),pubs)==[]
    assert bank.proposals(x[:100],pubs[pubs<100])==[]
    assert bank.proposals(x,pubs)==[a for p in pubs for a in bank.proposals(x[:p+1],[p])]


def test_unobserved_terminal_cannot_support_a_physical_pair():
    x = fixture_signal()
    x[:,0,4] = 0
    x[:,0,:3] = np.nan
    assert fixture_bank().proposals(x,np.arange(75,150,3))==[]


def test_wrapped_voltage_angle_edge_and_masking():
    x = fixture_signal()
    x[:90,:,1] = np.pi-.001
    x[90:,:,1] = -np.pi+.001
    assert edge_vectors(x)[90,0,1] == pytest.approx(2.)


def test_shared_electrical_episode_emits_once_and_later_event_remains():
    pair = dict(code=1,source='BUS32',onset_est=90,clearance_est=100,published=102,detected=102,pair_score=100.)
    baseline = [dict(code=1,source='BUS32',onset_est=88,published=108,detected=108),
                dict(code=2,source='LINE1-39',onset_est=120,published=132,detected=132)]
    assert [a['published'] for a in merge_calls(baseline,[pair],8,[])]==[102,132]
    early = dict(baseline[0],published=96,detected=96)
    assert merge_calls([early],[pair],8,[])==[early]


def test_incremental_reader_logs_same_decisions_as_batch_and_resets():
    class Quiet:
        def new_stream(self,mode):
            return self
        def predict(self,prefix):
            return []
    reader = SwitchReader(Quiet(),fixture_bank(),8)
    x = fixture_signal()
    expected = reader.predict(x)
    assert expected
    for k in range(1,len(x)+1):
        got = reader.predict(x[:k])
        assert [a['published'] for a in got]==[a['published'] for a in expected if a['published']<k]
