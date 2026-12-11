"""Independent provenance, tensor and switching-score audit for V2's new test."""
from pathlib import Path
import sys
import zipfile

import numpy as np
from scipy.special import logsumexp
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import seven_successor_trial as trial
from cli import research_site_atlas as atlas
from cli import iekf_trial as base
from models.seven_successor import eligible_onsets


def verify():
    doc=trial.checked()
    dest=trial.DEST
    old=trial.predecessor.checked()
    expected={r['id']:r for r in doc['records']}
    assert not set(expected).intersection(r['id'] for r in old['records'])
    receipt=base.read(dest/'generation.json')
    assert receipt['protocol']==base.digest(dest/'protocol.json')
    assert receipt['observations']==base.digest(dest/'observations.zip')
    assert set(expected)=={r['id'] for r in receipt['records']}
    with zipfile.ZipFile(dest/'observations.zip') as archive:
        observations=dict(atlas.observed(archive))
        assert set(observations)==set(expected)
        for row in receipt['records']:
            if 'failure' in row:
                assert observations[row['id']] is None
            else:
                import hashlib
                assert hashlib.sha256(archive.read('pmu/'+row['id']+'.npy')).hexdigest()==row['sha256']
    pred=base.read(dest/'predictions.json')
    assert pred['protocol']==receipt['protocol'] and pred['observations']==receipt['observations']
    assert set(expected)=={r['id'] for r in pred['records']} and len(pred['records'])==len(expected)
    for row in pred['records']:
        assert set(row['arms'])=={'baseline','integrated','successor'}
        for arm,result in row['arms'].items():
            if observations[row['id']] is None:
                assert result.get('failure')=='generation'
            if arm=='baseline' or 'failure' in result:
                continue
            ledger=result['histories']
            scores=np.array([h['log_weight'] for h in ledger])
            assert np.isfinite(scores).all()
            probability=np.exp(scores-logsumexp(scores))
            np.testing.assert_allclose(np.exp([h['conditional_log_probability'] for h in ledger]),probability)
            assert result['winner']==int(scores.argmax())
            assert result['calls']==ledger[result['winner']]['calls']
            tensors={};mixed={};count=np.zeros(len(result['count_probability']))
            for history,p in zip(ledger,probability,strict=True):
                assert len(history['history'])<=2
                if len(history['history'])==2:
                    assert abs(history['history'][0]['onset']-history['history'][1]['onset'])>=100
                if arm=='successor':
                    for event in history['history']:
                        t=event['onset']-result['first_report']
                        assert eligible_onsets(len(observations[row['id']])-result['first_report'],event['key'][0])[t]
                    for call in history['calls']:
                        if call['code'] in (3,6):
                            assert any(event['key']==[3,call['i'],call['j']] and
                                abs(event['onset']-call['onset'])<=8 for event in history['history'])
                count[len(history['calls'])]+=p
                for i,j,c in {(c['i'],c['j'],c['code']) for c in history['calls']}:
                    assert 1<=i<=39 and 1<=j<=39 and 1<=c<=7
                    key=f'{i},{j},{c}';tensors[key]=tensors.get(key,0.)+float(p)
                for gen,pmu in {(c['i'],c['pmu']) for c in history['calls'] if c['code']==6}:
                    assert pmu in (2,5,6,10,19,22,29,39)
                    key=f'{gen},{pmu}';mixed[key]=mixed.get(key,0.)+float(p)
            assert tensors.keys()==result['tensor'].keys() and mixed.keys()==result['mixed_tensor'].keys()
            for key,value in tensors.items():
                np.testing.assert_allclose(value,result['tensor'][key],atol=1e-12)
            for key,value in mixed.items():
                np.testing.assert_allclose(value,result['mixed_tensor'][key],atol=1e-12)
            np.testing.assert_allclose(count,result['count_probability'],atol=1e-12)
            np.testing.assert_allclose(count.sum(),1.,atol=1e-12)
    results=base.read(dest/'results.json')
    assert results['predictions']==base.digest(dest/'predictions.json')
    saved={(r['id'],r['arm']):r for r in results['records']}
    for row in pred['records']:
        for arm,result in row['arms'].items():
            events,extras=base.score(expected[row['id']]['parent']['truth'],result.get('calls',[]))
            assert events==saved[row['id'],arm]['events'] and extras==saved[row['id'],arm]['extras']
    for arm in ('baseline','integrated','successor'):
        rows=[r for r in results['records'] if r['arm']==arm]
        summary=results['summary'][arm]
        assert summary['events']==sum(len(r['events']) for r in rows)==44
        assert summary['exact']==sum(bool(e['exact']) for r in rows for e in r['events'])
        assert summary['detected']==sum(bool(e['call']) for r in rows for e in r['events'])
        assert summary['correct_class']==sum(bool(e['call']) and e['call']['code']==e['code'] for r in rows for e in r['events'])
        assert summary['extras']==sum(len(r['extras']) for r in rows)
    # One independent full winning-history replay with the corrected covariance.
    trial.init_reader()
    chosen=next(r for r in pred['records'] if 'failure' not in r['arms']['successor'] and
                any(c['code'] in (3,6) for c in r['arms']['successor']['calls']))
    from models.forensic_sweep import inputs
    data=inputs(trial.successor.full.reader,observations[chosen['id']])
    first,y,mask,sd,scale,_=data
    reader=trial.successor.full.reader
    state=(reader.grid.x0.copy(),reader.p0.copy());null=0.;prefix=[(*state,null)]
    for k in range(len(y)):
        state,increment=reader.advance(state,y[k],mask[k],sd,reader.normal,scale[k])
        null+=increment;prefix.append((*state,null))
    result=chosen['arms']['successor']
    selected=result['histories'][result['winner']]
    history=tuple((c['onset']-first,tuple(c['key'])) for c in selected['history'])
    value=trial.successor.full.replay(history,True,data,prefix)-null-len(history)*np.log(len(y)*len(reader.templates))
    np.testing.assert_allclose(value,selected['log_weight'],atol=1e-6,rtol=1e-9)
    print('Verified fresh-record identities, frozen assets, all three arms, tensors/counts, complete onset support, dynamic generator source, joint grading and corrected-Q switching replay.')


if __name__=='__main__':
    with threadpool_limits(limits=1):
        verify()
