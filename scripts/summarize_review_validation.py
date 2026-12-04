"""Generate revision tables from sealed development predictions, not memory.

Development comparisons remain exploratory. This script checks exact input,
source and prediction receipts; it does not refit, replay, or issue a test seed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def quantiles(values):
    return ({'n': len(values), 'median': float(np.median(values)),
             'p95': float(np.quantile(values, .95)), 'max': float(np.max(values))}
            if len(values) else {'n': 0})


def audit(folder):
    manifest, seal, labels, score = [read(folder/name) for name in
        ('manifest.json', 'prediction_seal.json', 'label_seal.json', 'scores.json')]
    if not manifest['development_only'] or manifest.get('blind'):
        raise ValueError('this table accepts development only')
    if (seal.get('source_drift') or seal.get('assets_drift') or seal.get('assets_error')
        or seal.get('control_weights_drift') or seal.get('source_snapshot_zip_drift')
        or seal.get('discrepancy_drift')):
        raise ValueError('drift invalidates development comparison')
    if sha(folder/'prediction_seal.json') != labels['prediction_seal_sha256']:
        raise ValueError('changed prediction seal')
    if sha(folder/'source_snapshot.zip') != manifest['source_snapshot_zip_sha256']:
        raise ValueError('changed source snapshot')
    rows = []
    packed = zipfile.ZipFile(folder/'prediction_rows.zip') if (folder/'prediction_rows.zip').exists() else None
    try:
        for i in manifest['selected_rows']:
            name = f'{i:04d}.json'
            raw = (folder/name).read_bytes() if (folder/name).is_file() else packed.read(name)
            if hashlib.sha256(raw).hexdigest() != seal['files'][name]:
                raise ValueError(f'changed prediction row {name}')
            row = json.loads(raw)
            if row['record'] != i or row['method'] != manifest['method']:
                raise ValueError('wrong row identity')
            rows.append(row)
    finally:
        if packed is not None:
            packed.close()
    # A released ledger can carry its hash-checked labels locally; it need
    # not recreate the original workstation's absolute directory tree.
    design_path = folder/'design.json'
    if not design_path.is_file():
        design_path = Path(manifest['development_input_directory'])/'design.json'
    if sha(design_path) != labels['design_sha256']:
        raise ValueError('changed development labels')
    design = read(design_path)
    selected = [design[i] for i in manifest['selected_rows']]
    from reproducibility import bootstrap
    bootstrap.activate()
    from bayes_v3.release import _score_reader, _event_match
    scorer = 'output/reproducibility/runtime/src/bayes_v3/release.py'
    if sha(ROOT/scorer) != manifest['sources'][scorer]:
        raise ValueError('scorer source changed')
    verified = _score_reader(selected, [dict(record=i, replay=dict(alarms=row['alarms']))
        for i, row in enumerate(rows)], rate_hz=30, deadline_s=1.5,
        block_count=max(int(r['block']) for r in selected)+1)
    if verified['point_metrics'] != score['point_metrics'] or verified['by_class'] != score['by_class']:
        raise ValueError('score does not reconstruct from sealed predictions')
    components = {str(c): {'data_window_s': [], 'queue_s': [], 'call_compute_s': [], 'total_s': []}
                  for c in range(1, 8)}
    origin = {}
    for row, condition in zip(rows, selected):
        for alarm in row['alarms']:
            route = str(alarm.get('route', 'parallel/unspecified'))
            origin[route] = origin.get(route, 0)+1
        # A diagnostic on sample timestamps has no elapsed publication stamp
        # or call schedule. Do not infer wall-clock components from it.
        if manifest['clock'] != 'elapsed':
            continue
        matches, _ = _event_match(condition['truth'], row['alarms'], 30, 1.5)
        for event, alarm in matches:
            if alarm is None:
                continue
            k = int(alarm['observed_at_prefix'])
            calls = row.get('calls', [])
            call = next((c for c in calls if int(c['prefix_reports'])-1 == k), None)
            if call is None:
                continue
            start = float(call.get('call_start_seconds', call.get('started_seconds')))
            end = float(call.get('call_end_seconds', call.get('ended_seconds')))
            arrival = k/30
            target = components[str(int(event['code']))]
            target['data_window_s'].append(arrival-int(event['onset'])/30)
            target['queue_s'].append(start-arrival)
            target['call_compute_s'].append(end-start)
            target['total_s'].append(float(alarm['publish_call_end_seconds'])-int(event['onset'])/30)
    timings = [t for row in rows for t in row.get('step_timings_seconds', [])]
    rss = [row['memory_rss_after_prediction_bytes'] for row in rows if row.get('memory_rss_after_prediction_bytes')]
    peaks = [row['process_peak_working_set_bytes'] for row in rows if row.get('process_peak_working_set_bytes')]
    constructors = [row['loading_seconds_constructor_excluded'] for row in rows
                    if row.get('loading_seconds_constructor_excluded') is not None]
    computes = [row['compute_seconds'] for row in rows if row.get('compute_seconds') is not None]
    backlogs = [row['max_backlog_reports'] for row in rows if row.get('max_backlog_reports') is not None]
    return dict(method=manifest['method'], clock=manifest['clock'], delivery=manifest['delivery'],
        cpu_lanes=manifest.get('cpu_lanes'),
        records=len(rows), events=sum(len(r['truth']) for r in selected),
        failures=sum(r['status'] != 'complete' for r in rows), point_metrics=verified['point_metrics'],
        by_class=verified['by_class'], emitted_by_route=origin,
        latency_components_by_class={c: {key: quantiles(values) for key, values in groups.items()}
                                     for c, groups in components.items()},
        call_seconds=quantiles(timings), rss_after_record_bytes=quantiles(rss),
        constructor_seconds=quantiles(constructors), aggregate_compute_seconds=quantiles(computes),
        backlog_reports=quantiles(backlogs),
        maximum_process_peak_working_set_bytes=max(peaks) if peaks else None,
        memory_scope='constructor/record boundaries and OS process peak; workers retire after four records',
        inputs=dict(pmu=manifest['pmu_sha256'], design=labels['design_sha256'], rows=manifest['selected_rows']),
        source_snapshot_zip_sha256=manifest['source_snapshot_zip_sha256'],
        scores_sha256=sha(folder/'scores.json'), path=folder.relative_to(ROOT).as_posix())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', nargs='+', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    runs = [audit(p.resolve()) for p in args.runs]
    args.output.mkdir(parents=True, exist_ok=True)
    result = dict(development_only=True, new_independent_test=False,
                  no_test_seed_issued=True, runs=runs)
    with (args.output/'summary.json').open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write('\n')
    names = {'bank': 'Response bank', 'trees': 'Expanded ExtraTrees', 'cnnf': 'Expanded CNN-F',
             'bank-no-parallel': 'No parallel route', 'bank-no-projection': 'No recovery projection'}
    lines = [r'\begin{tabular}{@{}lrrrrr@{}}\toprule',
             r'Method & Det. & Family & Exact & F1 & Extra\\\midrule']
    for run in runs:
        point = run['point_metrics']
        lines.append(f"{names.get(run['method'], run['method'])} & {point['detection']:.3f} & "
                     f"{point['family']:.3f} & {point['joint']:.3f} & {point['macro_f1']:.3f} & "
                     f"{int(point['extras'])}"+r'\\')
    lines.append(r'\bottomrule\end{tabular}')
    with (args.output/'comparison.tex').open('x', encoding='utf-8') as stream:
        stream.write('\n'.join(lines)+'\n')
    print(json.dumps({r['path']: r['point_metrics'] for r in runs}, indent=2))


if __name__ == '__main__':
    main()
