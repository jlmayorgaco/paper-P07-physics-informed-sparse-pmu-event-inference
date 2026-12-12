"""Guard the prefix boundary, missing-terminal likelihood and frozen reference comparator."""
import numpy as np
import pytest
from threadpoolctl import threadpool_limits

from cli import continuation_panel as panel
from cli import continuation_trial as trial
from cli import continuation_mask_trial as calibrated
from models import continuation_torque as method

m = method.m


@pytest.fixture(scope="module")
def development_case():
    base = panel.plant
    ids = {r["id"] for r in base.read(base.PLAN)["rows"]
           if r["split"]=="train" and r["context"]!="quiet" and r["bus"]==0}
    return next(obs for rid,obs in base.reports("train") if rid in ids and obs is not None)


def test_reference_score_and_postprefix_boundary(development_case):
    with threadpool_limits(limits=1):
        reader, bank = trial.check()
        for report in (development_case, panel.remove_pmu29(development_case)):
            y, mask = m.coordinates(report)
            reference, _ = m.backgrounds(reader.model, y, mask)
            paths, line = method.forecasts(y[:m.START], mask[:m.START], reader.model, bank["space"], bank["time"], bank)
            assert line is not None
            np.testing.assert_allclose(paths[0], reference[0], atol=1e-10)
            with pytest.raises(ValueError, match="prefix"):
                method.forecasts(y, mask, reader.model, bank["space"], bank["time"], bank)
            a = method.read_record(report, reader, bank)["arms"]["references"]
            b = reader.read(report)["arms"]["references"]
            assert a["bus"]==b["bus"] and a["onset"]==b["onset"]
            np.testing.assert_allclose([a["score"],a["detection"]],[b["score"],b["detection"]], atol=1e-8)


def test_masked_values_cannot_influence_the_reader(development_case):
    report = panel.remove_pmu29(development_case)
    dirty = report.copy()
    dirty[:,m.PMUS.index(29),:4] = np.nan
    with threadpool_limits(limits=1):
        reader, bank = trial.check()
        expected = method.read_record(report, reader, bank)
        assert expected["view"]=="absent"
        assert method.read_record(dirty, reader, bank)==expected


def test_startup_padding_does_not_select_a_dropout_threshold(development_case):
    assert not development_case[:45,:,4].any()
    assert calibrated.view(development_case)=="full"
    assert calibrated.view(panel.remove_pmu29(development_case))=="absent"
    gap = development_case.copy()
    gap[320:351,m.PMUS.index(29),:] = 0.
    assert calibrated.view(gap)=="gap"


def test_weights_minimize_the_frozen_development_objective():
    doc = panel.plant.read(panel.METHOD)
    G = np.mean(list(doc["grams"].values()), axis=0)
    for name,n in (("data_weights",2),("physics_weights",4)):
        w = np.array(doc[name])
        np.testing.assert_allclose(w,method.learn_weights(G,n),atol=1e-8)
        grad = 2*(G[:n,:n]@w + .005*(w-np.eye(n)[0]))
        # Directional derivatives toward all vertices characterize a simplex minimum.
        assert np.min(grad-grad@w)>-1e-5
