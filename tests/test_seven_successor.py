"""Mechanism tests for frozen V2 changes; no synthetic classification assertions."""
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from threadpoolctl import threadpool_limits

from models.seven_successor import (TorqueConsistentReader, SevenSuccessor,
    eligible_onsets, complete_leaders, mechanical_leaders)
from models.seven_recovery import RecoveryGrid, RecoveryReader
from models.forensic_sweep import Forcing
from models.seven_integrated import SevenIntegrated


def test_complete_support_and_asset_proposals():
    keys=[(3,30,30),(3,39,39)]
    group=Forcing(keys,np.empty((0,0,0)),np.empty((0,0,0)))
    table=np.full((720,2),-20.)
    table[718]=1e6  # Incomplete windows must never consume a proposal.
    table[200,0]=20.;table[400,1]=1.
    family=complete_leaders([table],[group],per_family=1)
    assert family[0][1:]==(200,(3,30,30))
    per_asset=mechanical_leaders([table],[group],per_asset=1)
    assert (1.,400,(3,39,39)) in per_asset
    conditional=complete_leaders([table],[group],excluded=(200,keys[0]),per_family=1)
    assert conditional[0][1]==400
    assert eligible_onsets(720,3)[48] and eligible_onsets(720,3)[630]
    assert not eligible_onsets(720,3)[47] and not eligible_onsets(720,3)[631]


def test_generator_dynamic_source_is_not_overwritten():
    call=dict(code=6,i=32,j=32,pmu=29,onset=200)
    fake=call|dict(i=30,j=30,location_ranked_assets=[[30,30],[38,38]])
    reader=SevenSuccessor(SimpleNamespace(),[],np.empty(0),0.)
    with patch.object(SevenIntegrated,'localize_event',return_value=fake):
        result=reader.localize_event(None,call)
    assert (result['i'],result['j'],result['pmu'])==(32,32,29)
    assert result['calibrated_source']==[30,30]


def test_torque_covariance_is_mapped_through_swing_midpoint():
    from cli.research_site_atlas import CASE
    from models.research_corotating_grid import CorotatingGrid
    from models.iekf_grid import DT
    with threadpool_limits(limits=1):
        grid=RecoveryGrid(CorotatingGrid(CASE))
        previous=RecoveryReader(grid)
        reader=TorqueConsistentReader(grid)
        torque=np.zeros((40,10));torque[10:20]=np.diag(1/grid.mass)
        _,jac=grid.physical.flow(grid.physical.x0,reader.normal)
        expected=DT*(np.eye(40)+.5*DT*jac)@torque*reader.torque_sd
        np.testing.assert_allclose(reader.torque_response,expected)
        adjusted=previous.q.copy();adjusted[10:20,10:20]=0.
        adjusted[:40,:40]+=expected@expected.T
        np.testing.assert_allclose(reader.q,adjusted)
        np.testing.assert_array_equal(reader.q[40:,40:],previous.q[40:,40:])
        # A fixed torque now gives a smaller speed deviation for BUS39.
        assert reader.q[19,19]<previous.q[19,19]/100
        assert np.linalg.eigvalsh(reader.q).min()>-1e-20
