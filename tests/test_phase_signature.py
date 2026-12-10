"""Regression checks for exact phase-amplitude elimination and observed windows."""
import numpy as np
import pytest
from scipy.optimize import nnls

from models.phase_signature import signature,score,positive_projection


def test_split_projection_matches_constrained_least_squares():
    rng=np.random.default_rng(71)
    bank=rng.normal(size=(4,288))
    y=rng.normal(size=288)
    loss,amplitudes=score(bank,y,"split")
    for i,row in enumerate(bank):
        design=np.zeros((288,2))
        design[:96,0]=row[:96]
        design[96:,1]=row[96:]
        solution,residual=nnls(design,y)
        np.testing.assert_allclose(amplitudes[i],solution,atol=1e-12)
        np.testing.assert_allclose(loss[i],residual**2,atol=1e-10)


def test_negative_correlation_uses_zero_amplitude_and_nested_losses():
    bank=np.ones((2,288))
    y=-np.ones(288)
    loss,amplitude=positive_projection(bank,y)
    np.testing.assert_array_equal(amplitude,0.)
    np.testing.assert_allclose(loss,288.)
    y=np.r_[np.ones(96)*2,np.ones(192)*4]
    fixed,_=score(bank,y,"fixed")
    shared,_=score(bank,y,"shared")
    split,_=score(bank,y,"split")
    assert np.all(split<=shared) and np.all(shared<=fixed)
    np.testing.assert_allclose(split,0.,atol=1e-12)


def test_signature_rejects_incomplete_and_empty_phases():
    report=np.ones((120,8,5))
    with pytest.raises(ValueError):
        signature(report,12,12)
    report[15,0,4]=0
    with pytest.raises(ValueError):
        signature(report,12,25)
