"""No test labels for the identities or the source-mask checks."""
import json
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits
from models import transfer_36 as m
from cli.paired_read import load

OUT = Path(__file__).resolve().parents[1]/"reproducibility/transfer_36"


def test_no_36_in_either_site_list():
    doc = json.loads((OUT/"protocol.json").read_text())
    for data in ("fit","calibration"):
        sites = doc[data]["sites"]
        assert sites["3"]==sites["6"]==["BUS32","BUS35","BUS38"]
        assert all("36" not in s for row in sites.values() for s in row)


def test_mechanical_response_is_discrete_rectangular_input():
    eq = dict(np.load(OUT/"equilibria.npz"))
    old,_ = load()
    with threadpool_limits(1):
        obs = m.dictionary(eq)
        bank = m.physical(old,obs,(2,0.))
        for j in [5,6]:
            d = 43
            v = np.zeros(eq["F"].shape[-1])
            x = [eq["H"][2]@v]
            for k in range(75):
                v = eq["F"][2]@v+.1*eq["Gamma"][2,:,j]*(k<d)
                x.append(eq["H"][2]@v)
            inc = np.diff(x,axis=0,prepend=np.zeros((1,7)))
            np.testing.assert_allclose(inc[m.pb.TAU.clip(min=0)].ravel(),bank["signals"][j],atol=1.e-10)
            np.testing.assert_allclose(inc[d+m.pb.TAU].ravel(),bank["off"][d-25,:,j],atol=1.e-10)


def test_masked_projection_precedes_covariance_inversion():
    eq = dict(np.load(OUT/"equilibria.npz"))
    old,_ = load()
    with threadpool_limits(1):
        bank = m.physical(old,m.dictionary(eq),(2,0.))
        for p in range(7):
            keep = np.tile(np.arange(7)!=p,25)
            w = bank["weights"][p]
            assert not w[:,~keep].any()
            np.testing.assert_allclose(w[:,keep]@bank["cov"][np.ix_(keep,keep)],
                                       bank["signals"][:,keep],atol=1.e-8)


def test_condition_has_no_access_to_future_or_unavailable_values():
    eq = dict(np.load(OUT/"equilibria.npz"))
    x = np.ones((720,8,5))
    x[:45,:,2] = .65*eq["current"][3]+.35*eq["current"][4]
    x[:45,6,4] = 0
    x[:45,6,2] = np.nan
    x[45:] = np.nan
    np.testing.assert_allclose(m.operating_point(x,eq),[3,.35],atol=1.e-10)
