"""Independent FIFO recount and audit of repeated prehistories in the new panel."""
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli.rival_study import sha, save
from scripts.recount_asset_decisions import recount


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def false_positive_sites(rows):
    """Count unmatched ledger alarms by source and full route, using recount's matcher."""
    by_site, by_route, quiet_by_site = Counter(), Counter(), Counter()
    for condition, prediction in rows:
        alarms = prediction.get('alarms', [])
        unused = set(range(len(alarms)))
        for event in sorted(condition.get('truth', []), key=lambda e: (e['onset'], e['code'])):
            onset = int(event['onset'])
            eligible = []
            for j in unused:
                alarm = alarms[j]
                detected = alarm.get('detected')
                published = alarm.get('publish_call_end_seconds')
                if detected is None or published is None:
                    continue
                detected, published = int(detected), float(published)
                if (onset <= detected <= onset+45 and detected/30. <= published
                        <= onset/30.+1.5):
                    eligible.append((detected, published, j))
            if eligible:
                unused.remove(min(eligible)[2])
        for j in unused:
            alarm = alarms[j]
            site = str(alarm.get('source', alarm.get('site', '<missing>')))
            code = str(alarm.get('code', '<missing>'))
            pmu = str(alarm.get('pmu', ''))
            by_site[site] += 1
            by_route[f'{code}:{site}:{pmu}'] += 1
            if not condition.get('truth', []):
                quiet_by_site[site] += 1
    return {"false_alarms_by_site": dict(sorted(by_site.items())),
            "false_alarms_by_code_site_pmu": dict(sorted(by_route.items())),
            "quiet_false_alarms_by_site": dict(sorted(quiet_by_site.items()))}


def main():
    work = ROOT/'output/switch_pair'
    evidence = ROOT/'reproducibility/switch_pair'
    run = work/'replay'
    manifest,seal = read(run/'manifest.json'),read(run/'label_seal.json')
    assert seal['opened_after_both_prediction_seals'] and not manifest['diagnostic_subset']
    assert sha(work/'fit/freeze.json')==manifest['freeze_sha256']
    assert sha(work/'held/design.json')==seal['design_sha256']
    assert sha(work/'held/pmu.npy')==read(evidence/'panel_receipt.json')['pmu_sha256']
    for f,h in read(work/'fit/freeze.json')['files'].items():
        assert sha(ROOT/f)==h, f
    design = read(work/'held/design.json')
    # The official replay groups by global_block_index; prefer it when both aliases exist.
    design = [dict(row, block=int(row.get('global_block_index', row.get('block', -1)))) for row in design]
    pmu = np.load(work/'held/pmu.npy',mmap_mode='r')
    official = read(evidence/'comparison.json')
    stats, deliveries = {}, {}
    for method in ('prior','candidate'):
        directory = run/'passes'/method
        assert sha(directory/'prediction_seal.json')==seal['prediction_seals'][method]
        hashes = read(directory/'prediction_seal.json')['rows_sha256']
        assert len(hashes)==len(design)
        rows = []
        for i,condition in enumerate(design):
            path = directory/f'{i:04}.json'
            assert sha(path)==hashes[path.name]
            item = read(path)
            assert item['record']==i and item['method']==method
            if item['status']=='complete':
                assert len(item['calls'])==720
            for j,c in enumerate(item.get('calls',[])):
                assert c['report_index']==j and c['prefix_reports']==j+1
                assert c['call_end_seconds']>=c['call_start_seconds']>=j/30.-1e-8
            for a in item['alarms']:
                assert a['detected']<=a['observed_at_prefix']
                assert a['publish_call_end_seconds']==item['calls'][a['observed_at_prefix']]['call_end_seconds']
            rows.append((condition,item))
        s,_ = recount(rows)
        summary = official['paired_comparison']['summaries'][method]
        for a,b in [('events','events'),('detected','detected'),('family','family_correct'),
                    ('joint','exact_source'),('extras','extras'),('quiet_extras','quiet_extras')]:
            assert s['counts'][a]==summary[b]
        deliveries[method]=s.pop('deliveries')
        s['failed_records']=sum(i['status']!='complete' for _,i in rows)
        s['false_positive_site_diagnostic']=false_positive_sites(rows)
        stats[method]=s

    paired = []
    event_positions = Counter()
    for before,after in zip(deliveries['prior'],deliveries['candidate'],strict=True):
        i,t,c = (before[k] for k in ('record','onset','code'))
        event_position=event_positions[i]
        event_positions[i]+=1
        assert all(before[k]==after[k] for k in ('record','onset','code','source','pmu'))
        condition = design[i]
        ordered_truth=sorted(condition['truth'],key=lambda e:(e['onset'],e['code']))
        e=ordered_truth[event_position]
        assert e['code']==c and e['onset']==t and e['source']==before['source']
        # Hash the prefix through the final report that the scorer could accept.
        # Equal prefixes are repeated observation histories, even in distinct runs.
        h=hashlib.sha256(pmu[i,:t+46].tobytes()).hexdigest()
        paired.append(dict(record=i,event_index=event_position,block=condition['block'],code=c,site=e['source'],onset=t,
            duration=e.get('end',t)-t,observation_prefix_sha256=h,
            prior_detected=before['delivered_code'] is not None,candidate_detected=after['delivered_code'] is not None,
            prior_exact=before['exact'],candidate_exact=after['exact']))
    def summarize(group):
        result = {'events':len(group)}
        for metric in ('detected','exact'):
            gains=[r for r in group if r['candidate_'+metric] and not r['prior_'+metric]]
            losses=[r for r in group if r['prior_'+metric] and not r['candidate_'+metric]]
            result[metric] = dict(prior=sum(r['prior_'+metric] for r in group),
                candidate=sum(r['candidate_'+metric] for r in group),gained=len(gains),lost=len(losses),
                distinct_gain_prefixes=len({r['observation_prefix_sha256'] for r in gains}),
                distinct_loss_prefixes=len({r['observation_prefix_sha256'] for r in losses}))
        return result
    audit=dict(methods=stats,all_events=summarize(paired),short_electrical=summarize(
        [r for r in paired if r['code'] in (1,2) and 6<=r['duration']<=18]),
        per_block={b:summarize([r for r in paired if r['block']==b]) for b in sorted({r['block'] for r in paired})},
        episode_definitions={
            'detected':'One alarm is assigned to the event if detected report is onset through onset+45 inclusive and publication is no earlier than detection and no later than onset+1.5 seconds; alarm code may differ.',
            'family':'Assigned alarm code equals truth event code.',
            'exact':'Assigned alarm has the correct code and source; class 6 also requires the correct PMU.'},
        paired=paired,freeze_sha256=sha(work/'fit/freeze.json'),label_seal_sha256=sha(run/'label_seal.json'))
    target = evidence/'independent_recount.json'
    if target.is_file():
        assert read(target) == json.loads(json.dumps(audit)), 'Published recount differs from the reconstructed ledger'
    else:
        save(target,audit)
    print(json.dumps(dict(all=audit['all_events'],short=audit['short_electrical'],
        counts={k:v['counts'] for k,v in stats.items()})))


if __name__=='__main__':
    main()
