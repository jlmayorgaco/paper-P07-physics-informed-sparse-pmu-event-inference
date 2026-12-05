"""Inspect conflicting site decisions at the same report after sealed evaluation."""
import os
for key in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[key] = '1'

import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.rival_study import sha, save
from models.switch_pair import build, overlaps
from reproducibility import bootstrap


def main():
    evidence = ROOT / 'reproducibility/switch_pair'
    work = ROOT / 'output/switch_pair'
    comparison = json.loads((evidence / 'comparison.json').read_bytes())
    assert comparison['all_predictions_sealed_before_truth']
    bootstrap.activate()
    model = build()
    raw = np.load(work / 'held/pmu.npy', mmap_mode='r')
    conflicts = []
    for row in comparison['paired_comparison']['per_record']['candidate']:
        for event in row['events']:
            alarm = event['alarm']
            if not alarm or alarm.get('route') == 'switch_pair' or alarm['code'] not in (1, 2):
                continue
            t = alarm['published']
            proposals = model.bank.proposals(raw[row['record'], :t+1], np.array([t]))
            qualified = [p for p in proposals if p['pair_score'] >= model.cut and overlaps(p, alarm)]
            if not qualified:
                continue
            best = max(qualified, key=lambda p: p['pair_score'])
            if (best['code'],best['source']) != (alarm['code'],alarm['source']):
                conflicts.append(dict(record=row['record'], report=t, truth=event['truth_source'],
                    published_source=alarm['source'], pair_source=best['source'],
                    pair_score=best['pair_score'], asset_gap=best['asset_gap']))
    result = dict(scope='Post-evaluation audit of all matched inherited electrical calls. Predictions unchanged.',
        comparison_sha256=sha(evidence / 'comparison.json'), threshold=model.cut, conflicts=conflicts)
    target = evidence / 'same_report_conflicts.json'
    if target.exists():
        assert json.loads(target.read_bytes()) == result
    else:
        save(target, result)
    print(json.dumps(conflicts))


if __name__ == '__main__':
    main()
