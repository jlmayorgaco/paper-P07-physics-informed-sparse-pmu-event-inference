"""Trace exact candidates to sealed declarations without changing the fitted reader."""
import os
for variable in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[variable] = '1'

import argparse
import json
from itertools import groupby
from pathlib import Path
import sys

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.rival_study import WORK, inputs, load, save, sha
from models.rival_reader import CADENCE, FIRST, PERSIST, _extract, publish_from_scores
from reproducibility import bootstrap


def longest(flags):
    return max((sum(1 for _ in run) for value, run in groupby(flags) if value), default=0)


def identity(alarm):
    return tuple(alarm.get(k) for k in ('code', 'source', 'pmu', 'detected', 'published', 'onset_est'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, default=WORK)
    parser.add_argument('--output', type=Path, default=ROOT/'reproducibility/rival_study/observer/publication_audit.json')
    args = parser.parse_args()
    bootstrap.activate()
    from bayes_v3.release import _event_match, _source_exact
    from scripts.summarize_review_validation import audit

    work = args.work.resolve()
    folder = work/'elapsed/rival-hybrid'
    audited = audit(folder)
    freeze = json.loads(load(work/'fit_freeze.json'))
    weights = 'weights/rival/rival.joblib'
    if (sha(work/weights) != freeze['weights'][weights] or
            inputs(work/'seven/cal') != freeze['held_development_inputs'] or
            any(sha(ROOT/k) != v for k, v in freeze['sources'].items())):
        raise ValueError('The inputs, implementation or fitted parameters differ from the frozen replay')
    model = joblib.load(work/weights)
    threshold = model.thresholds['hybrid']
    raw = np.load(work/'seven/cal/pmu.npy', mmap_mode='r')
    design = json.loads(load(work/'seven/cal/design.json'))
    details = []
    n_exact = 0
    for i, (record, row) in enumerate(zip(raw, design, strict=True)):
        pubs = np.arange(FIRST, len(record), CADENCE)
        features, sites, onsets = _extract(model.evidence, record, pubs, model.channels)
        scores = model._score_features(features, 'hybrid')
        scores[sites == ''] = -np.inf
        winners = 1 + scores[:, 1:].argmax(axis=1)
        alarms = json.loads(load(folder/f'{i:04d}.json'))['alarms']
        state = None
        reconstructed = []
        waiting_for_rearm = np.zeros(len(pubs), dtype=bool)
        for j, winner in enumerate(winners):
            fresh, state = publish_from_scores(pubs[j:j+1], scores[j:j+1], sites[j:j+1],
                                              onsets[j:j+1], threshold=threshold, state=state)
            reconstructed.extend(fresh)
            waiting_for_rearm[j] = (not fresh and state['active'][int(winner)] and
                                    state['run_code'] >= PERSIST and scores[j,winner] >= threshold)
        if list(map(identity, reconstructed)) != list(map(identity, alarms)):
            raise ValueError(f'Reconstruction of causal alarms differs on record {i}')

        matches, _ = _event_match(row['truth'], alarms, 30., 1.5)
        for event, alarm in matches:
            code, start = int(event['code']), int(event['onset'])
            if alarm is not None and alarm['code'] == code and _source_exact(event, alarm):
                n_exact += 1
                continue
            eligible = (pubs >= start) & (pubs <= start+45)
            family = (winners == code) & (scores[:, code] >= threshold)
            site = sites[:, code] == event['source']
            if code == 6:
                site &= sites[:, 5] == event['pmu']
            details.append(dict(record=i, arm=row['arm'], source=event['source'], family=code,
                true_onset=start, matched_alarm=identity(alarm) if alarm is not None else None,
                longest_consecutive_family_wins=int(longest(family[eligible])),
                longest_consecutive_family_and_site_wins=int(longest((family & site)[eligible])),
                eligible_winning_reports_blocked_by_active_family=int(np.sum(eligible & family & waiting_for_rearm)),
                exact_winning_reports_relative=(pubs[eligible & family & site]-start).tolist(),
                family_winning_reports_relative=(pubs[eligible & family]-start).tolist()))
    save(args.output, dict(scope='Post-hoc trace of unsuccessful locations. True onset only defines the scoring window; identical alarm identities required on every stream.',
         records=audited['records'], events=audited['events'], verified_alarm_identity=True,
         required_family_wins=PERSIST, cadence_reports=CADENCE, delivered_exact=n_exact, unresolved=details))
    print(json.dumps([(r['record'],r['longest_consecutive_family_wins'],r['longest_consecutive_family_and_site_wins']) for r in details]))


if __name__ == '__main__':
    main()
