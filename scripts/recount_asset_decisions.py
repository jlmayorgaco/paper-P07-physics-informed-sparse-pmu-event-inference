"""Recount 1.5 s outcomes from sealed rows, independently of the runtime scorer."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
METHODS = ('prior', 'proposed', 'refitted_trees')


def read(p): return json.loads(p.read_text(encoding='utf-8'))


def sha(p):
    with p.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def recount(rows):
    conf = np.zeros((8,8),int)
    exact = np.zeros(8,int)
    quiet = 0
    latencies = []
    outcomes = {}
    unmatched_by_family = Counter()
    unmatched_by_phase = Counter()
    admitted = []
    for ix, (r, prediction) in enumerate(rows):
        alarms = prediction['alarms']
        unused = set(range(len(alarms)))
        for e in sorted(r['truth'],key=lambda e:(e['onset'],e['code'])):
            code, t = e['code'],e['onset']
            usable = [(alarms[j]['detected'],alarms[j]['publish_call_end_seconds'],j) for j in unused
                      if t <= alarms[j]['detected'] <= t+45 and alarms[j]['detected']/30 <=
                      alarms[j]['publish_call_end_seconds'] <= t/30+1.5]
            correct = False
            if usable:
                _, when, j = min(usable)
                unused.remove(j)
                a = alarms[j]
                conf[code,a['code']] += 1
                correct = a['code']==code and a['source']==e['source'] and (code!=6 or a.get('pmu')==e.get('pmu'))
                exact[code] += int(correct)
                latencies.append(when-t/30)
                admitted.append(dict(record=ix, code=code, onset=t, source=e['source'], pmu=e.get('pmu'),
                    delivered_code=a['code'], delivered_source=a['source'], delivered_pmu=a.get('pmu'),
                    elapsed_seconds=when-t/30, exact=correct))
            else:
                conf[code,0] += 1
                admitted.append(dict(record=ix, code=code, onset=t, source=e['source'], pmu=e.get('pmu'),
                    delivered_code=None, delivered_source=None, delivered_pmu=None, elapsed_seconds=None, exact=False))
            outcomes[(ix,t,code)] = correct
        quiet += len(unused) if not r['truth'] else 0
        for j in unused:
            a = alarms[j]
            conf[0,a['code']] += 1
            unmatched_by_family[a['code']] += 1
            report = a['detected']
            if not r['truth']:
                phase = 'wholly_quiet'
            elif report < min(e['onset'] for e in r['truth']):
                phase = 'before_first_onset'
            elif any(e['onset'] <= report < e.get('end', e['onset']+1) for e in r['truth']):
                phase = 'during_intervention'
            elif report >= max(e.get('end', e['onset']+1) for e in r['truth']):
                phase = 'after_last_end'
            else:
                phase = 'between_interventions'
            unmatched_by_phase[phase] += 1
    events = int(conf[1:].sum())
    tp = conf.diagonal()[1:]
    f1 = 2*tp / np.maximum(1,conf[1:].sum(axis=1)+conf[:,1:].sum(axis=0))
    result = dict(events=events,detected=events-int(conf[1:,0].sum()),family=int(tp.sum()),
                  joint=int(exact.sum()),extras=int(conf[0].sum()),quiet_extras=quiet)
    return dict(counts=result,macro_f1=float(f1.mean()),by_class={c:dict(events=int(conf[c].sum()),
            detected=int(conf[c,1:].sum()),family=int(conf[c,c]),joint=int(exact[c]),
            f1=float(f1[c-1])) for c in range(1,8)},confusion=conf.tolist(),
            deliveries=admitted, unmatched_by_family=dict(unmatched_by_family), unmatched_by_phase=dict(unmatched_by_phase),
            eligible_latency_p95=float(np.quantile(latencies,.95)) if latencies else None),outcomes


def verify_common_histories(rows, matches):
    index = {(r['matched_family_id'], r['arm']): pred for r,pred in rows}
    def signatures(pred, stop):
        return [(a['observed_at_prefix'], a['detected'], a['code'], a['source'], a.get('pmu'),
                 a.get('onset_est')) for a in pred['alarms'] if a['observed_at_prefix'] < stop]
    same = 0
    for m in matches:
        parent = m['stratum']+':'+m['family']
        limit = m['through_report_exclusive']
        same += signatures(index[parent,'no_second'],limit) == signatures(index[parent,m['arm']],limit)
    return dict(comparisons=len(matches), identical_preintervention_alarm_histories=same)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work',type=Path,default=ROOT/'output/asset_decision')
    parser.add_argument('--output',type=Path,default=ROOT/'reproducibility/asset_decision/held_comparison.json')
    args = parser.parse_args()
    run=args.work/'replay'
    panel=args.work/'combined/seven/cal'
    labels = [dict(r, block=int(r['global_block_index'])) for r in read(panel/'design.json')]
    manifest = read(run/'manifest.json')
    truth = read(run/'label_seal.json')
    matches = read(ROOT/'reproducibility/asset_decision/combined_receipt.json')['presecond_pair_deltas']
    assert sha(panel/'design.json')==truth['design_sha256']==manifest['assets_sha256']['design_sha256']
    assert sha(panel/'pmu.npy')==manifest['pmu_sha256'] and manifest['reports']==720 and manifest['hz']==30
    stats, paired = {}, {}
    for method in METHODS:
        d=run/'passes'/method
        assert sha(d/'prediction_seal.json')==truth['prediction_seals'][method]
        seal=read(d/'prediction_seal.json')
        assert not seal['assets_drift'] and not any(seal['source_drift'].values())
        assert len(seal['rows_sha256'])==len(labels)
        rows=[]
        for i,r in enumerate(labels):
            path=d/f'{i:04d}.json'
            assert sha(path)==seal['rows_sha256'][path.name]
            item=read(path)
            assert item['record']==i and item['method']==method
            if item['status'] == 'complete':
                assert len(item['calls'])==manifest['reports']
                assert all(c['report_index']==j and c['prefix_reports']==j+1 and
                           c['call_end_seconds']>=c['call_start_seconds']>=j/30.-1e-8
                           for j,c in enumerate(item['calls']))
                assert all(a['detected']<=a['observed_at_prefix'] and
                           a['publish_call_end_seconds']==item['calls'][a['observed_at_prefix']]['call_end_seconds']
                           for a in item['alarms'])
            rows.append((r,item))
        s,outcome = recount(rows)
        scored=read(d/'scores.json')
        assert s['counts']==scored['counts']==scored['full_release_score']['counts']
        assert s['macro_f1']==scored['metrics_from_aggregate_counts']['macro_f1']
        assert np.isclose(s['macro_f1'],scored['full_release_score']['point_metrics']['macro_f1'])
        assert s['confusion']==scored['confusion']
        s['failed_records']=sum(i['status']!='complete' for _,i in rows)
        s['by_block']={str(b):recount([row for row in rows if row[0]['block']==b])[0]['counts']
                       for b in sorted({r['block'] for r in labels})}
        s['records']=len(rows)
        s['paired_causality_check']=verify_common_histories(rows, matches)
        stats[method]=s
        paired[method]=outcome
    delta={name:sum(bool(a) and not bool(paired[other][k]) for k,a in paired[this].items())
           for name,this,other in [('gained','proposed','prior'),('lost','prior','proposed')]}
    c=stats['proposed']['counts']
    passed=(min(c[k]/c['events'] for k in ('detected','family','joint'))>=.96 and
            stats['proposed']['macro_f1']>=.96 and c['extras']<=7 and stats['proposed']['failed_records']==0)
    with args.output.open('x',encoding='utf-8') as f:
        json.dump(dict(scope='Held development; unknown onset, known asset catalogue',methods=stats,
                       exact_gains_and_losses=delta,meets_target=passed,manifest_sha256=sha(run/'manifest.json'),
                       label_seal_sha256=sha(run/'label_seal.json')),f,indent=2)
        f.write('\n')
    print({m:(v['counts'],v['macro_f1']) for m,v in stats.items()},delta)


if __name__=='__main__':
    main()
