"""Collect immutable, development-only summaries of native preflight runs.

This reader intentionally consumes manifests, seals, row ledgers, and scores
only. It never opens design files or accesses the underlying truth labels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
import os


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT/'output/native_seven_20261204'
DEFAULT_OUTPUT = ROOT/'reproducibility/native_seven_development/preflight_audit.json'
ROW_NAME = re.compile(r'^\d+\.json$')


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except Exception as exc:
        return {'_read_error': f'{type(exc).__name__}: {exc}'}


def _number(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def _quantiles(values):
    clean = sorted(float(value) for value in values if _number(value))
    if not clean:
        return None
    def q(p):
        index = (len(clean)-1)*p
        lo, hi = math.floor(index), math.ceil(index)
        return clean[lo] if lo == hi else clean[lo]*(hi-index)+clean[hi]*(index-lo)
    return {'count': len(clean), 'median': q(.5), 'p95': q(.95), 'max': clean[-1]}


def _row_summary(path: Path):
    row = read_json(path)
    if '_read_error' in row:
        return {'file': path.name, 'status': 'unreadable', 'error': row['_read_error'],
                'sha256': sha256(path)}
    steps = row.get('step_timings_seconds', [])
    calls = row.get('calls', [])
    alarms = row.get('alarms', [])
    return {
        'file': path.name,
        'sha256': sha256(path),
        'record': row.get('record'),
        'status': row.get('status', 'status_missing'),
        'failure_type': row.get('failure_type'),
        'failure': row.get('failure'),
        'alarm_count': len(alarms) if isinstance(alarms, list) else None,
        'reports': row.get('reports'),
        'cpu': row.get('cpu'),
        'compute_seconds': row.get('compute_seconds'),
        'process_seconds': row.get('process_seconds'),
        'loading_seconds_constructor_excluded': row.get('loading_seconds_constructor_excluded'),
        'step_timing_seconds': _quantiles(steps) if isinstance(steps, list) else None,
        'call_duration_seconds': _quantiles(
            [call.get('call_duration_seconds') for call in calls if isinstance(call, dict)]),
        'max_backlog_reports': row.get('max_backlog_reports'),
        'threadpool_info': row.get('threadpool_info'),
    }


def _matched_deadlines(scores, deadline_s):
    """Summarize only already-matched score events; never copy truth fields."""
    slacks = []
    matched = 0
    compact = scores.get('compact_ledger', [])
    if not isinstance(compact, list):
        return {'matched_events': None, 'stamped_events': 0, 'deadline_s': deadline_s,
                'deadline_slack_seconds': None}
    for record in compact:
        for event in record.get('events', []) if isinstance(record, dict) else []:
            if not isinstance(event, dict) or event.get('alarm') is None:
                continue
            matched += 1
            alarm, truth = event.get('alarm'), event.get('truth') or {}
            stamp, onset = alarm.get('publish_call_end_seconds'), truth.get('onset')
            if _number(stamp) and _number(onset):
                # Use score-file matches only; emit aggregate deadline timing,
                # not the event's truth, source, or label.
                slacks.append(float(onset)/30.+float(deadline_s)-float(stamp))
    return {'matched_events': matched, 'stamped_events': len(slacks),
            'deadline_s': deadline_s,
            'deadline_slack_seconds': _quantiles(slacks)}


def summarize_run(folder: Path):
    manifest_path = folder/'manifest.json'
    manifest = read_json(manifest_path)
    if '_read_error' in manifest:
        return {'run': folder.name, 'status': 'unreadable_manifest',
                'manifest_error': manifest['_read_error']}
    seal_path = folder/'prediction_seal.json'
    seal = read_json(seal_path) if seal_path.exists() else None
    scores_path = folder/'scores.json'
    scores = read_json(scores_path) if scores_path.exists() else None
    scores_error = scores.get('_read_error') if isinstance(scores, dict) else None
    if scores_error:
        scores = None
    row_paths = sorted(path for path in folder.glob('*.json')
                       if ROW_NAME.match(path.name))
    rows = [_row_summary(path) for path in row_paths]
    failures = scores.get('failures') if isinstance(scores, dict) else None
    if failures is None:
        failures = sum(row.get('status') != 'complete' for row in rows)
    drift = {
        'manifest_source_drift': manifest.get('source_drift'),
        'prediction_seal_source_drift': seal.get('source_drift') if isinstance(seal, dict) else None,
        'prediction_seal_assets_drift': seal.get('assets_drift') if isinstance(seal, dict) else None,
        'scores_source_drift': scores.get('source_drift') if isinstance(scores, dict) else None,
    }
    archive_path = folder/'source_snapshot.zip'
    archive_manifest_hash = manifest.get('source_snapshot_zip_sha256')
    archive_actual_hash = sha256(archive_path) if archive_path.is_file() else None
    archive_drift = (archive_actual_hash is None or archive_manifest_hash != archive_actual_hash
                     if archive_manifest_hash is not None else None)
    drift_active = archive_drift is True or any(bool(value) for value in drift.values())
    if scores_error:
        status = 'unreadable_scores'
    elif scores is None:
        status = ('source_drift_no_scores' if drift_active else
                  'sealed_no_scores' if seal is not None else 'no_scores_no_seal')
    elif failures and drift_active:
        status = 'scored_with_failures_and_drift'
    elif failures:
        status = 'scored_with_failures'
    elif drift_active:
        status = 'scored_with_drift'
    else:
        status = 'scored'
    point = scores.get('point_metrics', {}) if isinstance(scores, dict) else {}
    compact = scores if isinstance(scores, dict) else {}
    deadline_s = manifest.get('deadline_s', 1.5)
    return {
        'run': folder.name,
        'status': status,
        'development_only': True,
        'diagnostic_subset': manifest.get('diagnostic_subset'),
        'eligible_for_primary_replacement': False,
        'recipe': {
            'selected_rows': manifest.get('selected_rows'),
            'reports': manifest.get('reports'),
            'clock': manifest.get('clock'),
            'delivery': manifest.get('delivery'),
            'method': manifest.get('method'),
            'workers': manifest.get('workers'),
            'cpu_lanes': manifest.get('cpu_lanes'),
            'discrepancy_sha256': manifest.get('discrepancy_sha256'),
        },
        'source_snapshot_zip': {
            'declared_sha256': archive_manifest_hash,
            'actual_sha256': archive_actual_hash,
            'drift': archive_drift,
        },
        'seal': {
            'present': isinstance(seal, dict),
            'source_drift': drift['prediction_seal_source_drift'],
            'assets_drift': drift['prediction_seal_assets_drift'],
            'discrepancy_drift': seal.get('discrepancy_drift') if isinstance(seal, dict) else None,
            'eligible_for_blind_claim': seal.get('eligible_for_blind_claim') if isinstance(seal, dict) else None,
        },
        'scores': None if scores is None else {
            'sha256': sha256(scores_path),
            'metrics': {key: point.get(key) for key in
                        ('detection', 'family', 'joint', 'macro_f1')},
            'extras': point.get('extras', scores.get('counts', {}).get('extras')),
            'failures': failures,
            'matched_event_deadlines': _matched_deadlines(compact, deadline_s),
        },
        'scores_error': scores_error,
        'rows': rows,
        'row_status_counts': {
            status: sum(row.get('status') == status for row in rows)
            for status in sorted({row.get('status') for row in rows})
        },
        'source_drift': drift,
    }


def collect(source: Path):
    source = Path(source)
    runs = []
    for folder in sorted((p for p in source.iterdir() if p.is_dir()),
                         key=lambda p: p.name):
        if (folder/'manifest.json').is_file():
            runs.append(summarize_run(folder))
    return {
        'schema': 1,
        'purpose': 'lossless inventory of available native development preflights',
        'development_only': True,
        'diagnostic_subset': any(run.get('diagnostic_subset') is True for run in runs),
        'eligible_for_primary_replacement': False,
        'truth_access': 'no design files opened; only score-file match summaries are aggregated',
        'source_directory': source.relative_to(ROOT).as_posix() if source.is_relative_to(ROOT) else str(source),
        'run_count': len(runs),
        'runs': runs,
    }


def write_protected(path: Path, payload: dict):
    path = Path(path)
    encoded = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False)+'\n'
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding='utf-8'))
        except Exception as exc:
            raise FileExistsError(f'preserving unreadable existing report: {path}') from exc
        if old == payload:
            return False
        raise FileExistsError(f'preserving different existing report: {path}; choose a new --output')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    try:
        with temporary.open('x', encoding='utf-8') as stream:
            stream.write(encoded)
        os.rename(temporary, path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    if not args.source.is_dir():
        parser.error(f'preflight source directory does not exist: {args.source}')
    report = collect(args.source.resolve())
    created = write_protected(args.output, report)
    print(json.dumps({'output': str(args.output), 'run_count': report['run_count'],
                      'created': created}, indent=2))


if __name__ == '__main__':
    main()
