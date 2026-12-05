"""Fit the publication policy on the historical threshold-calibration blocks."""
import os
for variable in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[variable] = '1'

from dataclasses import asdict
from itertools import product
import json
from pathlib import Path
import shutil
import sys

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.rival_study import inputs, load, save, sha
from models.asset_decision import Policy, Ledger, extract, pooled_support, proposals, publish
from models.asset_evidence import AssetEvidence
from models.rival_reader import FIRST, CADENCE
from reproducibility import bootstrap

BASE = ROOT/'output/rival_study'
WORK = ROOT/'output/asset_decision'
ARCHIVE = ROOT/'reproducibility/asset_decision'
SOURCES = ('models/asset_evidence.py', 'models/asset_decision.py', 'cli/asset_fit.py',
           'reproducibility/asset_decision/decision_protocol.json')


def metrics(block_counts, confusion):
    events, det, family, exact, extras = map(int, block_counts)
    denom = confusion[1:, :].sum(axis=1)+confusion[:, 1:].sum(axis=0)
    f1 = 2*np.diag(confusion)[1:] / np.maximum(1, denom)
    return dict(events=events, detected=det, family=family, exact=exact, extras=extras,
                macro_f1=float(f1.mean()), worst=float(min(det/events, family/events, exact/events, f1.mean())))


def choose(entries, blocks, budget):
    def rank(entry):
        counts = np.array(entry['counts'])[blocks].sum(axis=0)
        confusion = np.array(entry['confusions'])[blocks].sum(axis=0)
        m = metrics(counts, confusion)
        p = entry['policy']
        return (min(0, budget-m['extras']), m['worst'], m['exact'], m['macro_f1'], -m['extras'],
                -p['minimum_age'], -p['history'], -p['source_gap'], p['family_cut'])
    return max(entries, key=rank)


def prepare_data(folder, model):
    records = np.load(folder/'pmu.npy', mmap_mode='r')
    design = json.loads(load(folder/'design.json'))
    source = AssetEvidence(model)
    pubs = np.arange(FIRST, records.shape[1], CADENCE)
    return design, [extract(model, source, raw, pubs) for raw in records]


def score_entries(design, candidates, policy):
    from bayes_v3.release import _score_reader
    ledgers = []
    for j, cand in enumerate(candidates):
        alarms = publish(cand, policy, Ledger.empty())
        dated = [dict(a, publish_call_end_seconds=a['published']/30.) for a in alarms]
        ledgers.append(dict(record=j, replay=dict(alarms=dated)))
    return _score_reader(design, ledgers, rate_hz=30., deadline_s=1.5,
                         block_count=max(r['block'] for r in design)+1)


def fit():
    bootstrap.activate()
    source_digests = {k:sha(ROOT/k) for k in SOURCES}
    source_weights = BASE/'weights/rival/rival.joblib'
    original = json.loads(load(BASE/'fit_freeze.json'))
    if sha(source_weights) != original['weights']['weights/rival/rival.joblib']:
        raise ValueError('The base fit differs from the previous freeze')
    folder = BASE/'estimation/calibration'
    ids = inputs(folder)
    if ids != json.loads(load(BASE/'estimation/split.json'))['calibration_inputs']:
        raise ValueError('Unexpected threshold-calibration inputs')
    fitted = joblib.load(source_weights)
    design, traces = prepare_data(folder, fitted)
    blocks = sorted({r['block'] for r in design})
    results = []
    for width in (3, 5):
        candidates = [proposals(t, pooled_support(t['support'], width)) for t in traces]
        for cut, gap, age in product(np.arange(.5, 4.1, .5), (0., .5, 2.), (9, 15, 21)):
            policy = Policy(width, float(cut), gap, age)
            score = score_entries(design, candidates, policy)
            results.append(dict(policy=asdict(policy),
                                counts=[np.asarray(score['block_counts'][i]).tolist() for i in blocks],
                                confusions=[np.asarray(score['block_confusion'][i]).tolist() for i in blocks]))
    order = list(range(len(blocks)))
    best = choose(results, order, 7)
    cross = []
    for i, block in enumerate(blocks):
        others = [j for j in order if j != i]
        size = sum(row['block'] != block for row in design)
        picked = choose(results, others, int(7*size/len(design)))
        cross.append(dict(held_block=block, policy=picked['policy'], counts=picked['counts'][i],
                          confusion=picked['confusions'][i]))
    report = dict(selected=best['policy'], selected_calibration=metrics(np.sum(best['counts'],0),
                        np.sum(best['confusions'],0)), leave_one_block_out=cross,
                  pooled_crossfit=metrics(np.sum([r['counts'] for r in cross],0),
                                          np.sum([r['confusion'] for r in cross],0)),
                  trials=len(results), threshold_calibration_inputs=ids, blocks=blocks,
                  family_weights=sha(source_weights), sources=source_digests,
                  frontier=[dict(policy=r['policy'], metrics=metrics(np.sum(r['counts'],0),
                                np.sum(r['confusions'],0))) for r in results])
    if any(sha(ROOT/k) != v for k, v in source_digests.items()):
        raise ValueError('Implementation changed during threshold fitting')
    out = WORK/'fit'
    out.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(source_weights, out/'rival.joblib')
    save(out/'policy.json', best['policy'])
    save(out/'calibration.json', report)
    print(json.dumps({k:report[k] for k in ('selected','selected_calibration','pooled_crossfit')},indent=2))


if __name__ == '__main__':
    fit()
