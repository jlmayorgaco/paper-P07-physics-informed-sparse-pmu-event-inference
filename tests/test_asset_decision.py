import numpy as np

from models.asset_decision import AssetReader, Ledger, Policy, family_support, pooled_support, proposals, publish


def trace(pubs, sites, onsets, codes):
    n = len(pubs)
    support = np.full((n,8), -8.)
    names = np.full((n,8), '', dtype='<U14')
    start = np.zeros((n,8), dtype=int)
    for i, code in enumerate(codes):
        if code:
            support[i,code] = 9.
            names[i,code] = sites[i]
            start[i,code] = onsets[i]
    return dict(pubs=np.asarray(pubs), support=support, sites=names, onsets=start,
                pmus=np.full_like(names,''), margin=np.full((n,8),5.))


def test_successive_line_has_its_own_asset_identity():
    pubs = np.arange(75,243,3)
    sites = ['LINE1-2' if p<164 else 'LINE1-39' for p in pubs]
    onsets = [70 if p<164 else 164 for p in pubs]
    data = trace(pubs, sites, onsets, np.full(len(pubs),2))
    policy = Policy(3,1.,.5,9)
    alarms = publish(proposals(data,pooled_support(data['support'],3)),policy,Ledger.empty())
    assert [a['source'] for a in alarms] == ['LINE1-2','LINE1-39']


def test_uncertain_site_waits_and_no_backdating():
    pubs = np.arange(75,117,3)
    data = trace(pubs, ['BUS35']*len(pubs), [72]*len(pubs), [3]*len(pubs))
    data['margin'][:7,3] = .15
    policy = Policy(3,1.,.5,9)
    alarms = publish(proposals(data,pooled_support(data['support'],3)),policy,Ledger.empty())
    assert len(alarms) == 1
    assert alarms[0]['published'] == alarms[0]['detected'] == pubs[7]
    assert alarms[0]['onset_est'] == 72


def test_family_competes_with_quiet_and_other_labels():
    scores = np.full((2,8),-2.)
    scores[:,2] = 4.
    scores[1,4] = 5.
    support = family_support(scores, np.ones_like(scores, bool))
    assert support[0,2] > 2. and support[1,2] < 0.


def test_single_and_batch_reader_agree_and_reset(monkeypatch):
    pubs = np.arange(75,150,3)
    data = trace(pubs,['BUS35']*len(pubs),[73]*len(pubs),[3]*len(pubs))
    def extract_mock(fitted, model, raw, times):
        assert max(times) < len(raw)
        indices = (times-75)//3
        return {key: arr[indices] for key,arr in data.items()}
    monkeypatch.setattr('models.asset_decision.extract',extract_mock)
    policy = Policy(5,2.,.5,9)
    full = AssetReader(None,None,policy).predict(np.zeros(150))
    reader = AssetReader(None,None,policy)
    for k in range(151):
        result = reader.predict(np.zeros(k))
    assert full == result and len(full) == 1
    assert reader.predict(np.zeros(50)) == []
    assert reader.predict(np.zeros(150)) == full
