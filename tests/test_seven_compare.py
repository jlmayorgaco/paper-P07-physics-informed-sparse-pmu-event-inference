"""Contract tests for anonymous inference and the paired comparison."""
import json
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from cli.seven_locate import load_bank, locate
from models.seven_windows import PMUS, phasors, graph, windows, suppress
from models.seven_contrast import decide

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "reproducibility/seven_compare_20261212"


def load(name):
    return json.loads((DEST/name).read_text(encoding="utf-8"))


def test_line_pair_control_and_quiet_never_cross_splits():
    rows = load("design.json")["rows"]
    assert len({r["id"] for r in rows})==len(rows)
    blocks = {}
    for row in rows:
        p = row["parent"]
        blocks.setdefault((row["split"],row["block"]),[]).append(p["native_seed"])
    assert len(blocks)==38
    assert all(len(s)==9 and len(set(s))==1 for s in blocks.values())
    seeds = {s[0] for s in blocks.values()}
    assert len(seeds)==38
    assert not seeds.intersection({s+100000 for s in seeds})


def test_drop_lengths_indistinguishable_and_hidden_values_unused():
    rng = np.random.default_rng(93)
    a = rng.normal(size=(720,8,5))
    a[:,:,4] = 1
    b = a.copy()
    a[157:190,3,4] = 0
    b[157:191,3,4] = 0
    b[157:193,3,:4] = np.nan
    first,second = phasors(a),phasors(b)
    for x,y in zip(first,second):
        np.testing.assert_array_equal(x,y)
    np.testing.assert_array_equal(windows(*first),windows(*second))


def test_no_gap_at_startup_or_constant_missing_sensor():
    a = np.zeros((720,8,5))
    a[45:,:,4] = 1
    a[:,PMUS.index(29),4] = 0
    bank,t = load_bank(DEST)
    with threadpool_limits(limits=1):
        assert locate(a,bank,t)==[]
        a[243:277,1,4] = 0
        assert locate(a,bank,t)==[dict(code=5,i=5,j=5,onset=243)]


def test_reduced_graph_keeps_all_terminals():
    case = json.loads((ROOT/"reproducibility/iekf/grid.json").read_text())
    W = graph(case)
    assert W.shape==(8,8)
    np.testing.assert_allclose(W,W.T,atol=1e-12)
    eigen = np.linalg.eigvalsh(W)
    assert eigen.min()>-1e-12
    np.testing.assert_allclose(eigen.max(),1.,atol=1e-12)


def test_mixed_requires_torque_and_sensor_assignment():
    gaps = [dict(code=5,i=29,j=29,onset=304)]
    mechanical = [dict(code=3,i=35,j=35,onset=300,score=110.)]
    assert decide((gaps,mechanical),120.)==gaps
    assert decide((gaps,mechanical),100.)==[dict(code=6,i=35,j=35,onset=300,pmu=29,score=110.)]
    assert gaps[0]["code"]==5


def test_suppression_is_based_on_score_not_arrival_order():
    rows = [dict(onset=t,score=v) for t,v in [(108,1.),(115,2.),(310,1.5)]]
    assert suppress(rows)==rows[1:]
    assert suppress(rows[::-1])==rows[1:]


def test_masked_weights_ignore_removed_terminal_exactly():
    bank,_ = load_bank(DEST)
    w = bank["weights"].reshape(9,-1,39,8,4)
    assert (bank["v"]>0).all()
    for p in range(8):
        assert not np.any(w[p,:,:,p,:])


def test_amplitude_support_matches_quadrature_and_rejects_negative_modes():
    from scipy.integrate import quad
    from models.seven_support import support_logs
    u = np.array([0.,-5.,11.,31.])
    v = np.array([0.,5.,12.,15.])
    full,inside = support_logs(u,v)
    for a,b,logz,restricted in zip(u,v,full,inside,strict=True):
        def integrand(z):
            return np.exp(a*z-.5*b*z*z-.5*((z-1.)/.3)**2)/(.3*np.sqrt(2*np.pi))
        np.testing.assert_allclose(logz,np.log(quad(integrand,-np.inf,np.inf)[0]),atol=1e-9)
        np.testing.assert_allclose(restricted,np.log(quad(integrand,.45,1.65)[0]),atol=1e-9)
    a,b = support_logs(np.array([-900.,900.]),np.array([800.,800.]))
    assert np.isfinite(b).all()
    assert b[0]-a[0] < -500.
    assert b[1]-a[1] > -.01
