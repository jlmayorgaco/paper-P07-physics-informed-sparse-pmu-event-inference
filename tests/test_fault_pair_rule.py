import numpy as np
from cli.fault_pair_read import decide


def test_disagreement_abstention_and_posterior_threshold():
    assert decide(20.,100.,[35,35]) == [35]
    assert decide(-20.,-100.,[23,23]) == [23]
    assert decide(-20.,-100.,[35,35]) == [23,35]
    assert decide(-20.,20.,[35,35]) == [23,35]
    assert decide(1.,100.,[35,35]) == [23,35]
    assert decide(np.log(10.),0.,[35,35]) == [23,35]
    assert decide(20.,20.,[None,35]) == [23,35]
