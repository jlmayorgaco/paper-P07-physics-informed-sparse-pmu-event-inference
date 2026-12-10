from pathlib import Path
import numpy as np
import pytest

from models import minimax_sites as m
from models.iekf_grid import Grid


@pytest.mark.parametrize("context",["isolated","bus8"])
def test_all_sensitivity_blocks_against_full_nonlinear_replay(context):
    grid=Grid(Path(__file__).resolve().parents[1]/"reproducibility/iekf/grid.json")
    s,B=m.trajectory(grid,12,context)
    rng=np.random.default_rng(31)
    for a,b in [(0,40),(40,51),(51,52),(52,53),(53,55)]:
        z=np.zeros(m.PARAMETERS)
        z[a:b]=rng.normal(size=b-a)
        h=2.e-5
        plus=m.trajectory(grid,12,context,h*z)
        minus=m.trajectory(grid,12,context,-h*z)
        np.testing.assert_allclose((plus-minus)/(2*h), B@z, atol=3.e-6,rtol=1.e-5)
    np.testing.assert_allclose(s,m.trajectory(grid,12,context,np.zeros(m.PARAMETERS)),atol=1.e-9)


@pytest.mark.parametrize("delta,expected",[(9.,6.),(1.,0.)])
def test_primal_dual_distance_matches_known_balls(delta,expected):
    left=m.Body(np.zeros(3),np.eye(3))
    right=m.Body(np.array([delta,0.,0.]),2*np.eye(3))
    sep=m.separator(left,right)
    assert sep["lower"] <= expected+1.e-9 <= sep["upper"]+1.e-8
    assert sep["upper"]-sep["lower"]<1.e-6
    assert sep["action"]==("single" if expected>m.TARGET_DISTANCE else "set")
    if expected:
        np.testing.assert_allclose(sep["threshold"],4.,atol=1.e-6)


def test_radius_matches_calibration_gauge_and_rejects_rank_loss():
    axes=np.diag([2.,.5])
    labels=np.array([[i/10.,0.] for i in range(19)])
    fitted=m.ellipsoid(np.zeros(2),axes,labels@axes.T)
    np.testing.assert_allclose(fitted["radius"],1.8)
    with pytest.raises(ArithmeticError):
        m.ellipsoid(np.zeros(2),axes*[[1,0],[0,0]],labels)
