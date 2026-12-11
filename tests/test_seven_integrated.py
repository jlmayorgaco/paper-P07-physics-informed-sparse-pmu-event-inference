"""Checks for normalized amplitude evidence, tails and seven-class composition."""
import numpy as np
from scipy.integrate import quad
from scipy.special import log_ndtr

from models.seven_integrated import amplitude_evidence
from models.iekf_reader import episodes


def test_single_amplitude_evidence_matches_direct_integral():
    for u,v in ((0.,0.),(5.,3.),(-50.,4.)):
        value,_=amplitude_evidence(np.array([u]),np.array([[v]]))
        integral=quad(lambda a:np.exp(a*u-.5*v*a*a-2*(a-1)**2)
                      *2/np.sqrt(2*np.pi)/np.exp(log_ndtr(2.)),0.,np.inf)[0]
        np.testing.assert_allclose(value,np.log(integral),atol=1e-9)


def test_independent_pair_factorizes_even_in_extreme_negative_tail():
    u=np.array([-500.,-100.])
    gram=np.diag([4.,7.])
    pair,_=amplitude_evidence(u,gram)
    singles=sum(amplitude_evidence(u[i:i+1],gram[i:i+1,i:i+1])[0] for i in range(2))
    np.testing.assert_allclose(pair,singles,atol=1e-8)


def test_no_information_has_unit_bayes_factor():
    value,_=amplitude_evidence(np.zeros(2),np.zeros((2,2)))
    np.testing.assert_allclose(value,0.,atol=1e-12)


def test_mixed_requires_both_torque_and_measured_gap():
    gap=dict(code=5,i=19,j=19,onset=104,end=137)
    rows=[dict(key=[3,35,35],onset=100)]
    mixed=episodes(rows,[gap])
    assert len(mixed)==1 and mixed[0]["code"]==6
    assert mixed[0]["i"]==35 and mixed[0]["pmu"]==19
    assert episodes(rows,[])[0]["code"]==3


def test_augmented_ou_step_matches_finite_difference():
    from threadpoolctl import threadpool_limits
    from cli.research_site_atlas import CASE
    from models.research_corotating_grid import CorotatingGrid
    from models.seven_recovery import RecoveryGrid
    with threadpool_limits(limits=1):
        grid=RecoveryGrid(CorotatingGrid(CASE))
        state=grid.x0.copy()
        state[40:]=[.001,-.002,.003,.001]
        mode=grid.mode((0,0,0))
        _,jac=grid.step(state,mode)
        for col in (0,10,40,43):
            offset=np.zeros(44);offset[col]=1e-6
            actual=(grid.step(state+offset,mode)[0]-grid.step(state-offset,mode)[0])/2e-6
            np.testing.assert_allclose(actual,jac[:,col],atol=1e-7,rtol=1e-5)
