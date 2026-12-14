"""Mechanism checks. No true event times may be passed to a source scorer."""
import numpy as np

from cli.shared_fusion import proposals, reversal, VOTERS
from cli.shared_location_audit import library, source, gain, ATLAS, WINDOW, OFFSETS


def empty_votes():
    return {k:[] for k in (*VOTERS,"atlas")}


def test_gain_is_exact_positive_least_squares_improvement():
    x = np.array([2.,4.])
    signals = np.array([[1.,2.],[-1.,-2.],[0.,0.],[3.,0.]])
    np.testing.assert_allclose(gain(x,signals),[20.,0.,0.,4.])


def test_unavailable_terminal_does_not_count_in_mechanical_fit():
    keys,steps,gens,pulse = bank = library(ATLAS)
    assert len(keys)==104 and len(gens)==10
    assert steps.shape==(104,128)
    h = np.flatnonzero(OFFSETS==0)[0]
    y = np.zeros((720,8,4))
    dy = np.zeros_like(y)
    m = np.ones((720,8),bool)
    m[200:221,6] = False
    original = dict(code=6,pmu=29,onset=200,i=36,j=36)
    from models.seven_contrast import SCALE
    y[200+WINDOW] = pulse[2,h].reshape(len(WINDOW),8,4)*SCALE
    expected = dict(original,i=32,j=32)
    assert source(original,y,m,dy,bank,True)==expected
    y[200:221,6] = 1e4
    assert source(original,y,m,dy,bank,True)==expected
    assert source(original,y,m,dy,bank,False)==original


def test_line_reversal_and_no_standalone_torque_from_one_vote():
    dy = np.zeros((720,8,4))
    m = np.ones((720,8),bool)
    dy[130,0,0] = 4.
    raw = empty_votes()
    line = dict(code=2,i=6,j=7,onset=130)
    torque = dict(code=3,i=35,j=35,onset=302)
    raw["atlas"].append(line)
    raw["trees"].append(torque)
    assert not reversal(dy,130)
    assert proposals(raw,m,dy)==[]
    dy[180,0,0] = -3.
    assert proposals(raw,m,dy)==[line]
    raw["tnn"].append(dict(torque,onset=305))
    assert proposals(raw,m,dy)==[line,torque]


def test_gap_alone_and_compound_preserve_sensor():
    dy = np.zeros((720,8,4))
    m = np.ones((720,8),bool)
    m[:45] = False
    m[130:155,6] = False
    raw = empty_votes()
    assert proposals(raw,m,dy)==[dict(code=5,i=29,j=29,onset=130)]
    raw["gnn"].append(dict(code=6,i=35,j=35,pmu=19,onset=128))
    assert proposals(raw,m,dy)==[dict(code=6,i=35,j=35,pmu=29,onset=130)]
