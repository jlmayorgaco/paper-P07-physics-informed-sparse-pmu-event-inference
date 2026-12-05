"""Compare source ranking at fixed published decisions on a specified panel."""
import os
for variable in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[variable] = '1'

import argparse
import json
from pathlib import Path
import sys

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli.asset_fit import WORK, BASE, load, save, sha
from cli.rival_study import inputs
from models.asset_evidence import AssetEvidence
from models.asset_decision import Policy, Ledger, family_support, pooled_support, proposals, publish
from models.rival_reader import CADENCE, FIRST, publish_from_scores
from reproducibility import bootstrap


def paired_sites(alarms, pubs, sites, pmus):
    output = []
    for item in alarms:
        alarm = item.copy()
        j = np.searchsorted(pubs, alarm['published'])
        c = alarm['code']
        if c in (3, 6):
            alarm['source'] = str(sites[j,c])
            if c == 6:
                alarm['pmu'] = str(pmus[j])
        output.append(alarm)
    return output


def sampled_source_support(curves, truth, pubs, old_sites, new, support, pooled, policy):
    """Look back at a scheduled offset, without giving onset or source to the reader."""
    for event in truth:
        c = int(event['code'])
        if c not in (3, 6):
            continue
        for offset in (9, 15, 21, 27, 33, 39, 45):
            j = int(np.searchsorted(pubs, int(event['onset'])+offset, side='right'))-1
            row = curves.setdefault((c,offset), dict(events=0, old_exact=0, new_exact=0,
                proposed_site_available=0, correct_source_with_margin=0,
                correct_source_with_family_and_age=0))
            row['events'] += 1
            if j < 0 or pubs[j] < event['onset']:
                continue
            old = old_sites[j,c] == event['source'] and (c == 3 or old_sites[j,5] == event['pmu'])
            fresh = new['sites'][j,c] == event['source'] and (c == 3 or new['pmus'][j,c] == event['pmu'])
            usable = (new['sites'][j,1:] != '') & (support[j,1:] > 0)
            winner = 1+np.argmax(np.where(usable, pooled[j,1:], -np.inf))
            margin = new['margin'][j,c] >= policy.source_gap
            row['old_exact'] += int(old)
            row['new_exact'] += int(fresh)
            row['proposed_site_available'] += int(bool(new['sites'][j,c]))
            row['correct_source_with_margin'] += int(fresh and margin)
            row['correct_source_with_family_and_age'] += int(fresh and margin and usable[c-1] and
                winner == c and pooled[j,c] >= policy.family_cut and pubs[j]-new['onsets'][j,c] >= policy.minimum_age)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('panel',choices=['historical','expanded','new'])
    p.add_argument('--output',type=Path,required=True)
    args = p.parse_args()
    bootstrap.activate()
    from bayes_v3.release import _score_reader
    new = args.panel=='new'
    if new and not (WORK/'replay/report.json').is_file():
        raise ValueError('Wait for the three new-panel prediction seals and complete elapsed scores')
    panel = {'new': WORK/'combined/seven/cal', 'historical': BASE/'seven/cal',
             'expanded':ROOT/'output/review_campaign_20261203_changepoint/development_balanced/cal'}[args.panel]
    frozen = WORK/'fit'
    model = joblib.load(frozen/'rival.joblib')
    estimator = AssetEvidence(model)
    policy = Policy(**json.loads(load(frozen/'policy.json')))
    records = np.load(panel/'pmu.npy',mmap_mode='r')
    design = json.loads(load(panel/'design.json'))
    if new:
        design = [dict(r, block=int(r['global_block_index'])) for r in design]
    results = {name:[] for name in ('old_stop_old_source','old_stop_new_source',
                                     'new_stop_old_source','new_stop_new_source')}
    example = None
    curves = {}
    for i,raw in enumerate(records):
        pubs = np.arange(FIRST,len(raw),CADENCE)
        feat,sites,onsets,candidates = estimator.evaluate(raw,pubs)
        logits=model._score_features(np.asarray(feat,np.float32),'hybrid')
        logits[sites=='']=-np.inf
        prev,_=publish_from_scores(pubs,logits,sites,onsets,threshold=model.thresholds['hybrid'])
        support=family_support(logits,sites!='')
        pooled=pooled_support(support,policy.history)
        sampled_source_support(curves,design[i]['truth'],pubs,sites,candidates,support,pooled,policy)
        data=dict(pubs=pubs,support=support,sites=candidates['sites'],onsets=candidates['onsets'],
                  margin=candidates['margin'],pmus=candidates['pmus'])
        prop=publish(proposals(data,pooled),policy,Ledger.empty())
        variants = [prev,paired_sites(prev,pubs,candidates['sites'],candidates['pmus'][:,6]),
                    paired_sites(prop,pubs,sites,sites[:,5]),prop]
        for mapper,alarms in zip(results.values(),variants,strict=True):
            mapper.append(dict(record=i,replay=dict(alarms=[dict(a,publish_call_end_seconds=a['published']/30.) for a in alarms])))
        mixed = next((e for e in design[i]['truth'] if int(e['code'])==6),None)
        if mixed and example is None:
            t=int(mixed['onset'])
            rows=np.flatnonzero((pubs>=t-5) & (pubs<=t+45))
            example=dict(rule='First mixed record in stored order',record=i,truth=mixed,
                         prior_calls=prev,proposed_calls=prop,reports=[
                         dict(offset=int(pubs[j]-t), family_support=float(pooled[j,6]),
                              leader=str(candidates['sites'][j,6]), gap=float(candidates['margin'][j,6]),
                              pmu=str(candidates['pmus'][j,6])) for j in rows])
    scores = {}
    for key, ledgers in results.items():
        s = _score_reader(design,ledgers,rate_hz=30.,deadline_s=1.5,block_count=1+max(r['block'] for r in design))
        scores[key]={k:s[k] for k in ('counts','point_metrics','by_class','block_counts','confusion')}
    def plain(value):
        if isinstance(value,dict): return {str(k):plain(v) for k,v in value.items()}
        if isinstance(value,(list,tuple)): return [plain(v) for v in value]
        if isinstance(value,np.ndarray): return plain(value.tolist())
        if isinstance(value,np.generic): return value.item()
        return value
    if args.output.exists():
        raise FileExistsError(args.output)
    save(args.output,dict(scope='Report-clock diagnostic. Each stop row keeps identical family declarations and publication times when swapping source rankers. New-panel elapsed endpoints are scored separately.',
         panel=args.panel,inputs=inputs(panel),policy_sha256=sha(frozen/'policy.json'),example=example,
         scheduled_offset_diagnostic=[dict(code=c,offset_reports=offset,**r) for (c,offset),r in sorted(curves.items())],
         scores=plain(scores)))
    print({k:(v['counts']['joint'],v['counts']['extras']) for k,v in scores.items()})


if __name__=='__main__':
    main()
