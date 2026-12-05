import numpy as np
from scipy.optimize import lsq_linear

from models.recovery_return import RecoveryReader, ReturnComparison, joint_residual
from models.switch_pair import SwitchBank


def bank():
    on = np.zeros((2,8,4))
    on[0,0,0] = .01
    on[1,1,0] = .01
    return SwitchBank(dict(codes=[1,1],sites=['A','B'],durations=[10,10],
                           on=on,off=-on),np.eye(24))


def alarm(site, onset, pub):
    return dict(code=1,source=site,onset_est=onset,published=pub,detected=pub)


def test_two_cause_bounded_fit_matches_optimizer_even_at_parallel_directions():
    rng = np.random.default_rng(102)
    r = rng.normal(size=24)
    atoms = np.vstack([r,-r,rng.normal(size=24)])
    for y in (r,5*r,-4*r,r+atoms[-1],rng.normal(size=24)):
        for n in atoms:
            result = lsq_linear(np.column_stack([r,n]),y,bounds=(0,2))
            assert np.isclose(joint_residual(y,r,n[None]),2*result.cost,atol=1e-8)


def test_physical_return_preserves_coincident_independent_step():
    raw = np.zeros((75,8,5))
    raw[...,4] = 1
    raw[20:40,0,0] = .01
    compare = ReturnComparison(bank())
    parent, fresh = alarm('A',20,26), alarm('B',40,55)
    fit = compare.compare(raw,parent,fresh,None)
    assert fit['return_advantage']>4 and fit['added_event_gain']<1e-7
    raw[40:,1,0] = .01
    assert compare.compare(raw,parent,fresh,None)['added_event_gain']>8
    assert compare.compare(raw,parent,fresh,28) is None


def test_concurrent_same_family_uses_qualified_site_and_never_changes_previous_alarm():
    class Ref:
        cut = 512
        fitted = type('Fitted',(),{'new_stream':lambda self,mode: None})()
    ref = Ref()
    ref.bank = bank()
    model = RecoveryReader(ref,dict(return_advantage=2.,added_event_gain=4.))
    raw = np.zeros((110,8,5))
    inherited = alarm('A',80,96)
    pair = dict(**alarm('B',81,96),clearance_est=92,pair_score=700.,route='switch_pair')
    model.process(raw,[inherited],[pair])
    assert [(a['source'],a['published']) for a in model.accepted]==[('B',96)]
    model.reset()
    model.process(raw,[inherited],[])
    model.process(raw,[],[dict(pair,published=99,detected=99)])
    assert model.accepted==[inherited]
