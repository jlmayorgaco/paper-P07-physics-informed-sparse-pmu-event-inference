"""Off-panel checks. Reuse only the earlier published plant panel."""
from copy import deepcopy
import io
import json
import zipfile
import numpy as np
import pytest
from threadpoolctl import threadpool_limits
from cli import split_read
from models import split_recovery as split

PARENT = split_read.ROOT/"reproducibility/prefix_shift"


def test_four_way_compatibility():
    with zipfile.ZipFile(PARENT/"joint.zip") as z:
        x = np.load(io.BytesIO(z.read("pmu.npy")),allow_pickle=False)
    old = json.loads((PARENT/"calls.json").read_text(encoding="utf8"))["calls"]
    with threadpool_limits(1):
        engine = split_read.reader()
        changed = 0
        for a,saved in zip(x,old,strict=True):
            out = split.read(a,engine,True)
            assert out["AA"]==saved["prefix"]
            assert out["FF"]==saved["pooled"]
            assert split.events(out["AF"])==split.events(out["AA"])
            assert split.events(out["FA"])==split.events(out["FF"])
            if out["AF"]!=out["AA"]:
                changed += 1
                assert split.read(a,engine)==out["AF"]
        assert changed>0


def test_ranking_may_only_change_generator():
    calls = [dict(onset=225,code=6,pmu=22,i=35,j=35),
             dict(onset=350,code=2,pmu=0,i=21,j=22)]
    def altered(idx,**change):
        v = deepcopy(calls)
        v[idx].update(change)
        return split.events(v)
    expected = split.events(calls)
    assert altered(0,i=36,j=36)==expected
    assert altered(1,i=35)!=expected
    assert altered(0,pmu=19)!=expected
    assert altered(0,onset=224)!=expected
    assert altered(0,code=3)!=expected
    assert split.events(calls[1:])!=expected


def test_bad_masks_and_incomplete_arrays():
    with pytest.raises(ValueError):
        split.read(np.zeros((719,8,5)),None)
    x = np.ones((720,8,5))
    x[61,2,4] = 2
    with pytest.raises(ValueError):
        split.read(x,None)
    x[:,:,4] = 0
    with pytest.raises(ValueError):
        split.read(x,None)


def test_localization_covariance_uses_correct_support():
    with threadpool_limits(1):
        e = split_read.reader()
        for k in (0,1):
            bank = split.pre.tr.transfer(dict(e.fixed,cov=e.covs[k]),e.fixed["signals"])
            for absent in range(8):
                keep = np.tile(np.arange(7)!=absent,len(split.pre.pb.TAU))
                w = bank["weights"][absent]
                assert np.all(w[:,~keep]==0)
                np.testing.assert_allclose(w[:,keep]@e.covs[k][np.ix_(keep,keep)],
                                            e.fixed["signals"][:,keep],atol=1.e-8)
