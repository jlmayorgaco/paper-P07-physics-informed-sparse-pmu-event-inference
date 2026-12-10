"""Regression checks for the profiled physical estimator's elimination and state derivatives."""
import numpy as np
import pytest
from threadpoolctl import threadpool_limits

from cli import research_joint_discrepancy as previous
from cli import research_site_atlas as atlas
from models.physical_profile import PhysicalProfile, observed, schur_step
from models.research_corotating_grid import CorotatingGrid


def test_schur_step_matches_full_normal_equations():
    rng=np.random.default_rng(17)
    jac=rng.normal(size=(288,52))
    residual=rng.normal(size=288)*.01
    step,information,h,gradient=schur_step(jac,residual,np.zeros(52))
    np.testing.assert_allclose(step,np.linalg.solve(h,-gradient),atol=1e-12)
    assert np.linalg.eigvalsh(information).min()>0


def test_arrival_and_clearance_derivatives_follow_the_nonlinear_trajectory():
    with threadpool_limits(limits=1),np.load(previous.DEST/"models.npz",allow_pickle=False) as bank:
        reader=PhysicalProfile(CorotatingGrid(atlas.CASE),bank)
        parameters=np.zeros(52)
        _,derivative=reader.trajectory(12,13,parameters)
        for column in (0,10,40):
            offset=np.zeros(52)
            offset[2+column]=1e-5
            numeric=(reader.trajectory(12,13,parameters+offset,False)[0]
                     -reader.trajectory(12,13,parameters-offset,False)[0])/2e-5
            np.testing.assert_allclose(numeric,derivative[:,column],rtol=1e-3,atol=1e-5)


def test_incomplete_phase_is_rejected_before_any_fit():
    report=np.ones((100,8,5))
    with pytest.raises(ValueError):
        observed(report,12,12)
    report[15,0,4]=0
    with pytest.raises(ValueError):
        observed(report,12,25)
