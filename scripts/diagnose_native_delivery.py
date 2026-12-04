"""Separate delivered accuracy from a report-clock counterfactual on sealed CAL.

No predictions, timestamps or scores in the original runs are modified. The
report-clock diagnostic is not an elapsed-time result or a new event trial.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def prediction_bytes(folder, name):
    if (folder/name).is_file():
        return (folder/name).read_bytes()
    with zipfile.ZipFile(folder/'prediction_rows.zip') as archive:
        return archive.read(name)


def diagnose(folder, design_path):
    folder = Path(folder)
    manifest = read(folder/'manifest.json')
    seal = read(folder/'prediction_seal.json')
    labels = read(folder/'label_seal.json')
    for name, digest in seal['files'].items():
        if hashlib.sha256(prediction_bytes(folder, name)).hexdigest() != digest:
            raise ValueError(f'changed prediction row {folder/name}')
    if sha(folder/'prediction_seal.json') != labels['prediction_seal_sha256']:
        raise ValueError('changed prediction seal')
    if sha(design_path) != labels['design_sha256']:
        raise ValueError('changed CAL design')
    if sha(folder/'source_snapshot.zip') != manifest['source_snapshot_zip_sha256']:
        raise ValueError('changed source/parameter archive')
    runtime = bootstrap.activate()
    from bayes_v3.release import _score_reader
    scorer = 'output/reproducibility/runtime/src/bayes_v3/release.py'
    if sha(ROOT/scorer) != manifest['sources'][scorer]:
        raise ValueError('scorer differs from the one used for this run')
    design = read(design_path)
    selected = [design[i] for i in manifest['selected_rows']]
    records = [json.loads(prediction_bytes(folder, f'{i:04d}.json')) for i in manifest['selected_rows']]
    actual = [dict(record=j, replay=dict(alarms=r['alarms'])) for j, r in enumerate(records)]
    blocks = max(int(row['block']) for row in selected)+1
    elapsed = _score_reader(selected, actual, rate_hz=30, deadline_s=1.5, block_count=blocks)
    original = read(folder/'scores.json')
    if elapsed['point_metrics'] != original['point_metrics']:
        raise ValueError('elapsed score does not reconstruct the sealed original')
    counterfactual = copy.deepcopy(actual)
    for record in counterfactual:
        for alarm in record['replay']['alarms']:
            report = int(alarm['published'])
            alarm['publish_call_end_seconds'] = report/30.
            alarm['actual_published_report_equivalent'] = report
    report_clock = _score_reader(selected, counterfactual, rate_hz=30, deadline_s=1.5,
                                 block_count=blocks)
    return dict(run=folder.relative_to(ROOT).as_posix(), records=len(records),
        events=sum(len(row['truth']) for row in selected),
        failures=sum(row['status'] != 'complete' for row in records),
        elapsed=elapsed['point_metrics'], report_clock_counterfactual=report_clock['point_metrics'],
        exact_delivered=sum(row['joint'] for row in elapsed['by_class'].values()),
        exact_within_report_deadline=sum(row['joint'] for row in report_clock['by_class'].values()),
        original_scores_sha256=sha(folder/'scores.json'),
        prediction_seal_sha256=sha(folder/'prediction_seal.json'),
        source_snapshot_zip_sha256=manifest['source_snapshot_zip_sha256'],
        changed_original_predictions=False, new_simulation=False, new_predictions=False,
        is_independent_test=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', nargs='+', type=Path, required=True)
    parser.add_argument('--design', type=Path, default=ROOT/
        'output/review_campaign_20261203_changepoint/development_balanced/cal/design.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = dict(scope='selected inspected CAL records; counterfactual timing diagnostic only',
        new_blind_seed_drawn=False, runs=[diagnose(path.resolve(), args.design) for path in args.runs])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
