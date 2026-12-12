"""Safety checks for the enlarged forensic benchmark."""
import numpy as np

from cli.panel7030 import base,PLAN
from cli.score7030 import compare, raw_labels, summarize
from cli.trial7030 import simultaneous
from models.transfer7030 import chunks, stitch, sequences


def test_all_views_stay_in_block():
    rows = base.read(PLAN)["rows"]
    assert len(rows)==720==len({r["id"] for r in rows})
    for split,count in (("train",46),("cal",10),("test",24)):
        part = [r for r in rows if r["split"]==split]
        assert len(part)==9*count
        assert len({r["block"] for r in part})==count
        if split!="train":
            assert all(r["origin"]=="new" for r in part)
    seeds = set()
    for b in range(80):
        part = [r for r in rows if r["block"]==b]
        assert len({r["split"] for r in part})==1
        assert len({r["family"] for r in part})==9
        assert sum(len(r["parent"]["truth"]) for r in part)==13
        s = {r["parent"][k] for r in part for k in ("native_seed","added_noise_seed")}
        assert len(s)==2 and not s.intersection(seeds)
        seeds.update(s)


def test_each_report_kept_once_and_context_never_wraps():
    x = np.arange(161379*2).reshape(-1,1,2)
    parts = list(chunks(x))
    restored = np.concatenate([v[120:600] for _,v in parts])
    np.testing.assert_array_equal(restored[:len(x)],x)
    calls = {"0":[dict(code=3,i=35,onset=599),dict(code=3,i=35,onset=601)],
             "480":[dict(code=3,i=35,onset=121),dict(code=4,i=8,onset=150)]}
    assert [c["onset"] for c in stitch(calls,len(x))]==[479,510]


def test_abc_rotation_and_negative_sequence():
    a = np.exp(2j*np.pi/3)
    zero,positive,negative = sequences(np.array([[1,a*a,a],[1,a,a*a]]))
    np.testing.assert_allclose(zero,0.,atol=1e-12)
    np.testing.assert_allclose(positive,[1,0],atol=1e-12)
    np.testing.assert_allclose(negative,[0,1],atol=1e-12)


def test_compound_convention_without_labels():
    x = np.ones((720,8,5))
    c = dict(code=3,i=36,j=36,onset=300)
    assert simultaneous([c],x)==[c]
    x[200:330,6,4] = 0
    calls = simultaneous([c],x)
    assert calls==[c,dict(c,code=6,pmu=29)]


def test_separate_plant_failure_no_prediction_and_extra():
    e = dict(code=3,i=35,j=35,onset=180,call={},exact=False)
    a = dict(family="line35",events=[e],extra=[],failed=True)
    b = dict(a,failed=False)
    c = dict(family="quiet",events=[],extra=[dict(code=1)],failed=False)
    r = summarize([a,b,c])
    assert (r["scheduled"],r["usable"],r["failed_events"],r["missed"],r["extra"])==(2,1,1,1,1)
    assert r["confusion"][3][0]==r["confusion"][0][1]==1


def test_archive_mixed_field_has_generator_and_lost_terminal():
    from cli.score7030 import population
    from cli.trial7030 import PANEL
    if not (PANEL/"design.json").exists():
        import pytest
        pytest.skip("requires local andes7 historical archive")
    events = [e for r in population("andes555").values() for e in r["truth"] if e["code"]==6]
    assert len(events)==30
    assert all(e["source"]==f'BUS{e["bus"]}' and e["pmu"].startswith("PMU") for e in events)


def test_reader_replays_an_example_from_each_family():
    from cli.locate7030 import read_inputs,locate
    from cli.panel7030 import DEST,data
    from threadpoolctl import threadpool_limits
    expected = base.read(DEST/"calls_test.json")["rows"]
    families = {r["id"]:r["family"] for r in base.read(PLAN)["rows"] if r["split"]=="test"}
    with threadpool_limits(limits=1):
        for arm in ("p07","atlas"):
            inputs = read_inputs(arm=="atlas")
            seen = set()
            for rid,x in data("test"):
                if families[rid] not in seen and x is not None:
                    assert locate(x,*inputs)==expected[rid][arm]
                    seen.add(families[rid])
            assert len(seen)==9


def test_sign_test_skips_ties_and_adjusts():
    b = {"p07":[2]*8,"previous":[2]*8,"tnn":[1]*8,"gnn":[0]*8,"trees":[0]+[2]*7}
    s = compare(b)
    assert s["previous"]["holm_p"]==1 and s["previous"]["ties"]==8
    assert s["tnn"]["sign_p"]==2/256
    assert s["gnn"]["holm_p"]==8/256
