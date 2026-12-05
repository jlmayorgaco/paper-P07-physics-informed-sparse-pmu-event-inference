"""Run native or tree/CNN controls on development data, never a blind.

Every selected record receives an immutable prediction row, including worker
failures. Source hashes are checked before replay and after every row is sealed.
Labels are opened only after the complete prediction seal validates.
"""
from __future__ import annotations

import os
for key in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[key] = '1'

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import hashlib
import json
import multiprocessing
from pathlib import Path
import sys
import time
import traceback
import uuid
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def clean(value):
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, np.ndarray):
        return clean(value.tolist())
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    return value


def write(path, value):
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp')
    with temporary.open('x', encoding='utf-8') as f:
        json.dump(clean(value), f, indent=2, sort_keys=True, allow_nan=False)
        f.write('\n')
    try:
        # os.rename fails if the destination exists on Windows, preserving rows.
        os.rename(temporary, path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _source_paths(runtime):
    paths = (sorted((ROOT/'models').rglob('*.py'))
             + sorted((Path(runtime)/'src').rglob('*.py'))
             + sorted((ROOT/'reproducibility').rglob('*.py'))
             + sorted((ROOT/'simulators').rglob('*.py'))
             + sorted((ROOT/'scripts').glob('*.py'))
             + [Path(__file__).resolve()])
    unique = {p.resolve() for p in paths}
    return sorted(unique, key=lambda p: p.as_posix())


def _source_hashes(runtime):
    return {p.relative_to(ROOT).as_posix(): sha(p) for p in _source_paths(runtime)}


def _verify_pinned_runtime(runtime):
    """Verify deferred large assets against the pinned release as well."""
    runtime = Path(runtime)
    expected = json.loads((runtime/'runtime_manifest.json').read_text(encoding='utf-8'))['files']
    for name, digest in expected.items():
        if sha(runtime/name) != digest:
            raise RuntimeError(f'pinned runtime file changed: {name}')
    return len(expected)


def _bundle_hashes(folder):
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(f'control weights directory does not exist: {folder}')
    files = sorted(p for p in folder.rglob('*') if p.is_file())
    if not files:
        raise ValueError(f'control weights directory is empty: {folder}')
    return {p.relative_to(folder).as_posix(): sha(p) for p in files}


def _asset_paths(runtime, weights_path=None, discrepancy_path=None, transition_error_path=None,
                 topology_end_prior_path=None):
    """Enumerate exact runtime assets and reader-specific fit parameters."""
    runtime = Path(runtime).resolve()
    manifest_path = runtime/'runtime_manifest.json'
    if not manifest_path.is_file():
        raise FileNotFoundError(f'runtime manifest is missing: {manifest_path}')
    paths = {manifest_path.relative_to(ROOT).as_posix(): manifest_path}
    runtime_assets = ('src/bayes_v3/native_bank.npz', 'src/bayes_v3/native_bank.json',
                      'data/andes_reference/terminal_mapping.csv',
                      'data/andes_reference/stochastic_model.json')
    for rel in runtime_assets:
        path = runtime.joinpath(*Path(rel).parts)
        if not path.is_file():
            raise FileNotFoundError(f'pinned runtime asset is missing: {path}')
        paths[path.relative_to(ROOT).as_posix()] = path
    # The seven-class bank's parallel route also uses the older swing,
    # integrity and conditional-fill assets. Archive and authenticate these,
    # rather than relying on the four visible physics modules alone.
    for path in sorted((runtime/'src').rglob('*')):
        if path.is_file() and path.suffix in ('.npz', '.npy', '.json', '.joblib', '.pt'):
            paths[path.relative_to(ROOT).as_posix()] = path
    native_params = ROOT/'reproducibility/state_observer_development'
    for name in ('noise_fit.npz', 'noise_fit.json',
                 'operating_point_bank.npz', 'operating_point_bank.json'):
        path = native_params/name
        if not path.is_file():
            raise FileNotFoundError(f'native reader fit parameter is missing: {path}')
        paths[path.relative_to(ROOT).as_posix()] = path
    joint = ROOT/'reproducibility/native_seven_development'
    for name in ('input_priors.npz', 'parameters.json', 'complex_current_fit_receipt.json'):
        path = joint/name
        if not path.is_file():
            raise FileNotFoundError(f'native predictive prior is missing: {path}')
        paths[path.relative_to(ROOT).as_posix()] = path
    if weights_path:
        for path in sorted(Path(weights_path).rglob('*')):
            if path.is_file():
                try:
                    name = path.resolve().relative_to(ROOT).as_posix()
                except ValueError as exc:
                    raise ValueError(f'archived control weights must be under the workspace: {path}') from exc
                paths[name] = path
    if discrepancy_path:
        path = Path(discrepancy_path).resolve()
        try:
            name = path.relative_to(ROOT).as_posix()
        except ValueError as exc:
            raise ValueError(f'archived discrepancy must be under the workspace: {path}') from exc
        paths[name] = path
    if transition_error_path:
        path = Path(transition_error_path).resolve()
        name = path.relative_to(ROOT).as_posix()
        paths[name] = path
    if topology_end_prior_path:
        path = Path(topology_end_prior_path).resolve()
        folder = path if path.is_dir() else path.parent
        for filename in ('end_prior.npz', 'end_prior.json'):
            member = folder/filename
            if not member.is_file():
                raise FileNotFoundError(f'missing topology-end prior member: {member}')
            paths[member.relative_to(ROOT).as_posix()] = member
    for selected in (discrepancy_path, transition_error_path, topology_end_prior_path):
        if selected is None:
            continue
        for filename in ('parameters.json', 'observer_recipe.json', 'context_error_manifest.json',
                         'complex_current_fit_receipt.json'):
            sibling = Path(selected).resolve().parent/filename
            if sibling.is_file():
                paths[sibling.relative_to(ROOT).as_posix()] = sibling
    return paths


def _asset_hashes(runtime, weights_path=None, discrepancy_path=None, transition_error_path=None,
                  topology_end_prior_path=None):
    paths = _asset_paths(runtime, weights_path, discrepancy_path, transition_error_path,
                         topology_end_prior_path)
    hashes = {name: sha(path) for name, path in sorted(paths.items())}
    manifest_path = Path(runtime)/'runtime_manifest.json'
    expected = json.loads(manifest_path.read_text(encoding='utf-8')).get('files', {})
    for rel in ('src/bayes_v3/native_bank.npz', 'src/bayes_v3/native_bank.json',
                'data/andes_reference/terminal_mapping.csv',
                'data/andes_reference/stochastic_model.json'):
        path = Path(runtime).joinpath(*Path(rel).parts)
        actual = hashes[path.relative_to(ROOT).as_posix()]
        if expected.get(rel) != actual:
            raise RuntimeError(f'pinned runtime asset hash mismatch for {rel}: {actual} != {expected.get(rel)}')
    for name, actual in hashes.items():
        path = paths[name]
        if path.is_relative_to(Path(runtime)/'src'):
            rel = path.relative_to(runtime).as_posix()
            if expected.get(rel) != actual:
                raise RuntimeError(f'pinned runtime asset hash mismatch for {rel}')
    return hashes


def _write_source_snapshot(destination, source_hashes, asset_hashes,
                           runtime, weights_path=None, discrepancy_path=None,
                           transition_error_path=None, topology_end_prior_path=None):
    """Archive the exact workspace bytes used by this prediction recipe."""
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    paths = {name: ROOT/name for name in source_hashes}
    paths.update(_asset_paths(runtime, weights_path, discrepancy_path, transition_error_path,
                              topology_end_prior_path))
    archived = {}
    with zipfile.ZipFile(destination, mode='x', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=1) as archive:
        for name, path in sorted(paths.items()):
            digest = sha(path)
            expected = source_hashes.get(name, asset_hashes.get(name))
            if expected is not None and digest != expected:
                raise RuntimeError(f'file changed before source snapshot: {name}')
            archive.write(path, arcname=name)
            archived[name] = digest
        from reproducibility import bootstrap
        manifest_path = Path(runtime)/'runtime_manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        requirement = dict(archive_url=bootstrap.ARCHIVE_URL,
            release_archive_sha256=bootstrap.ARCHIVE_SHA256,
            runtime_manifest_sha256=sha(manifest_path),
            pinned_runtime_asset_hashes=manifest.get('files', {}),
            packed_runtime_assets=sorted(name for name in archived
                if name.startswith(Path(runtime).relative_to(ROOT).as_posix()+'/')))
        packed = {name[len(Path(runtime).relative_to(ROOT).as_posix())+1:]
                  for name in requirement['packed_runtime_assets']}
        requirement['runtime_assets_available_from_pinned_release'] = sorted(
            set(manifest.get('files', {}))-packed)
        archive.writestr('snapshot/HASHES.json', json.dumps(
            dict(schema=1, files=archived), indent=2, sort_keys=True)+'\n')
        archive.writestr('snapshot/RUNTIME_ARCHIVE_REQUIREMENT.json',
                         json.dumps(requirement, indent=2, sort_keys=True)+'\n')
    return sha(destination), archived


def _model_alarms(model):
    alarms = getattr(model, 'alarms', [])
    return list(alarms.values()) if isinstance(alarms, dict) else list(alarms or [])


def _stamped_alarms(alarms):
    return [dict(a) for a in (alarms or []) if isinstance(a, dict)
            and a.get('publish_call_end_seconds') is not None]


def _threadpools():
    try:
        from threadpoolctl import threadpool_info
        return threadpool_info()
    except Exception as exc:
        return [{'inspection_error': f'{type(exc).__name__}: {exc}'}]


def _prediction_task(task):
    """Spawn worker: pin one CPU, import the model, predict one record, seal row."""
    (runtime, data_path, output_path, record, reports, clock, batch_size, cost,
     discrepancy, discrepancy_digest, cpu, sources, method, weights_path,
     weight_hashes, discrepancy_coordinates, delivery, asset_hashes,
     snapshot_zip, snapshot_zip_digest, transition_error, topology_end_prior, topology_end_policy) = task
    started = time.perf_counter()
    model = None
    timings = []
    result = dict(record=int(record), status='running', alarms=[], clock=clock,
                  cpu=int(cpu), pid=os.getpid(), threadpool_info=[],
                  method=method, delivery=delivery, weights_sha256=weight_hashes,
                  assets_sha256=asset_hashes,
                  source_snapshot_zip_sha256=snapshot_zip_digest,
                  loading_seconds_constructor_excluded=None,
                  dynamic_model_initialization_in_step_23_included=(method == 'native'))
    try:
        import psutil
        proc = psutil.Process()
        if cpu not in proc.cpu_affinity():
            raise ValueError(f'requested logical CPU {cpu} is not available to worker')
        proc.cpu_affinity([cpu])
        result['memory_rss_before_constructor_bytes'] = proc.memory_info().rss
        bootstrap.activate(runtime)
        drift = {p: digest for p, digest in sources.items() if sha(ROOT/p) != digest}
        if drift:
            raise RuntimeError(f'source changed before record prediction: {drift}')
        if weights_path and _bundle_hashes(weights_path) != weight_hashes:
            raise RuntimeError('control weights changed before record prediction')
        if _asset_hashes(runtime, weights_path, discrepancy, transition_error, topology_end_prior) != asset_hashes:
            raise RuntimeError('native/runtime/control assets changed before record prediction')
        if sha(snapshot_zip) != snapshot_zip_digest:
            raise RuntimeError('source snapshot archive changed before record prediction')
        if discrepancy and sha(discrepancy) != discrepancy_digest:
            raise RuntimeError('discrepancy file changed before record prediction')
        # Model/runtime import is deliberately inside the spawned task.
        x = np.load(data_path, mmap_mode='r', allow_pickle=False)
        if not 0 <= record < len(x) or not 24 <= reports <= x.shape[1]:
            raise ValueError('record/report selection is outside the development array')
        initialization_started = time.perf_counter()
        if method == 'native':
            from models.autonomous_native_reader import AutonomousNativeReader
            model = AutonomousNativeReader(batch_size=batch_size,
                false_action_cost=cost, discrepancy=discrepancy,
                discrepancy_coordinates=discrepancy_coordinates, transition_error=transition_error,
                topology_end_prior=topology_end_prior, topology_end_policy=topology_end_policy)
        elif method == 'trees':
            from models.review_controls import build
            model = build(weights_path, kind='trees')
        elif method in ('rival-hybrid', 'rival-physical'):
            import joblib
            fitted = joblib.load(Path(weights_path) / 'rival.joblib')
            model = fitted.new_stream(mode=method.split('-', 1)[1])
        elif method == 'cnnf':
            from models.andes_controls import build
            model = build('cnnf', Path(weights_path)/'adapted_cnn')
        elif method in ('bank', 'bank-no-parallel', 'bank-no-projection', 'bank-cached'):
            from models.bank_review_variants import build
            model = build(method)
        else:
            raise ValueError(f'unsupported prediction method: {method}')
        loading_seconds = time.perf_counter()-initialization_started
        result['loading_seconds_constructor_excluded'] = loading_seconds
        result['memory_rss_after_constructor_bytes'] = proc.memory_info().rss
        # Capture pools only after the selected reader has imported its numerical stack.
        result['threadpool_info'] = _threadpools()
        prediction_started = time.perf_counter()
        if clock == 'elapsed':
            if delivery == 'fifo':
                from reproducibility.fifo_replay import replay_fifo
                replay = replay_fifo(model, np.asarray(x[record, :reports]),
                                     record, rate_hz=30)
                result['max_backlog_reports'] = replay['max_backlog_reports']
                result['compute_seconds'] = sum(float(c['call_duration_seconds'])
                                                for c in replay['calls'])
                timings = [float(c['call_duration_seconds']) for c in replay['calls']]
            else:
                from fast7_trial_replay import replay_one
                replay = replay_one(model, np.asarray(x[record, :reports]), [], record, rate_hz=30)
                result['compute_seconds'] = sum(float(c['runtime_seconds']) for c in replay['calls'])
                timings = [float(c['runtime_seconds']) for c in replay['calls']]
            result.update(replay)
            result['alarms'] = replay['alarms']
        else:
            alarms = []
            nis = []
            seen = set()
            if not hasattr(model, 'step'):
                from fast7_trial_replay import _alarm_key, _predict_prefix
            for k in range(reports):
                tick = time.perf_counter()
                if hasattr(model, 'step'):
                    emitted = model.step(np.array(x[record, k], copy=True)) or []
                else:
                    prefix = np.asarray(x[record, :k+1])
                    emitted = _predict_prefix(model, prefix, x[record, k:k+1]) or []
                for alarm in emitted:
                    key = _alarm_key(alarm) if not hasattr(model, 'step') else (
                        int(alarm.get('code', 0)), str(alarm.get('source', '')),
                        str(alarm.get('pmu', '')), alarm.get('onset_est'), alarm.get('detected'))
                    if key not in seen:
                        item = dict(alarm)
                        item['publish_call_end_seconds'] = float(item.get('published', k))/30.
                        item['actual_published_report_equivalent'] = int(item.get('published', k))
                        alarms.append(item); seen.add(key)
                result['alarms'] = alarms
                timings.append(time.perf_counter()-tick)
                decoder = getattr(model, 'decoder', None)
                latest = getattr(decoder, '_latest_row', None) if decoder is not None else None
                if latest is not None:
                    nis.append([k, latest['nis']])
                if k % 120 == 0:
                    print(json.dumps(dict(record=record, cpu=cpu, report=k,
                        seconds=time.perf_counter()-prediction_started,
                        emitted=len(alarms))), flush=True)
            for alarm in alarms:
                alarm['publish_call_end_seconds'] = alarm['published']/30
                alarm['actual_published_report_equivalent'] = alarm['published']
            result.update(alarms=alarms, compute_seconds=sum(timings), nis=nis)
        result['status'] = 'complete'
    except Exception as exc:
        partial = getattr(exc, 'partial', None)
        if isinstance(partial, dict):
            result.update({k: v for k, v in partial.items()
                           if k in ('alarms', 'calls', 'elapsed_seconds', 'max_backlog_reports')})
            result['alarms'] = _stamped_alarms(partial.get('alarms', []))
        result['alarms'] = _stamped_alarms(result.get('alarms', []))
        result.update(status='failed', failure_type=type(exc).__name__, failure=str(exc),
                      traceback=traceback.format_exc())
    finally:
        result['process_seconds'] = time.perf_counter()-started
        result['step_timings_seconds'] = timings
        try:
            memory = proc.memory_info()
            result['memory_rss_after_prediction_bytes'] = memory.rss
            result['process_peak_working_set_bytes'] = getattr(memory, 'peak_wset', None)
        except Exception:
            pass
        if model is not None:
            exact_cache = getattr(model, 'exact_load_cache', None)
            if exact_cache is not None:
                result['exact_load_cache'] = exact_cache.snapshot()
            result.update(scale_fit=getattr(model, 'scale_fit', None),
                           mode_diagnostics=getattr(model, 'mode_diagnostics', []),
                           topology_end_diagnostics=getattr(model, 'topology_end_diagnostics', []),
                           graph_controller_audit=getattr(model, 'graph_controller_audit', None),
                           refinement_diagnostics=getattr(model, 'refinement_diagnostics', []),
                           nominal_warmup_seconds=getattr(model, 'nominal_warmup_seconds', None))
            decoder = getattr(model, 'decoder', None)
            if decoder is not None:
                for attr, key in (('history', 'input_declarations'),
                                  ('ends', 'input_ends'),
                                  ('decisions', 'input_decisions')):
                    if hasattr(decoder, attr):
                        result[key] = getattr(decoder, attr)
            close = getattr(model, 'close', None)
            if close is not None:
                close()
        write(output_path, result)
    return dict(record=int(record), status=result['status'], filename=Path(output_path).name,
                seconds=result['process_seconds'], alarms=len(result['alarms']),
                cpu=int(cpu), failure=result.get('failure'))


def _failed_row(task, exc):
    (_runtime, _data, output_path, record, _reports, clock, _batch, _cost,
     _disc, _disc_digest, cpu, _sources, method, _weights_path,
     weight_hashes, _coordinates, delivery, asset_hashes,
     _snapshot_zip, snapshot_zip_digest, _transition_error, _topology_end_prior, _topology_end_policy) = task
    if Path(output_path).exists():
        return
    row = dict(record=int(record), status='failed', failure_type=type(exc).__name__,
               failure=str(exc), traceback=traceback.format_exc(), alarms=[], clock=clock,
               cpu=int(cpu), pid=os.getpid(), threadpool_info=[], method=method,
               delivery=delivery, assets_sha256=asset_hashes,
               source_snapshot_zip_sha256=snapshot_zip_digest,
               weights_sha256=weight_hashes,
               loading_seconds_constructor_excluded=None,
               dynamic_model_initialization_in_step_23_included=(method == 'native'),
               process_seconds=0., step_timings_seconds=[])
    write(output_path, row)


def _lane(tasks):
    """Keep a process pinned to one lane CPU and recreate its pool per 4 rows."""
    reports = []
    ctx = multiprocessing.get_context('spawn')
    for first in range(0, len(tasks), 4):
        batch = tasks[first:first+4]
        with ProcessPoolExecutor(max_workers=1, mp_context=ctx) as executor:
            for task in batch:
                try:
                    summary = executor.submit(_prediction_task, task).result()
                except Exception as exc:
                    _failed_row(task, exc)
                    summary = dict(record=int(task[3]), status='failed',
                                   filename=Path(task[2]).name, cpu=int(task[10]),
                                   failure=f'{type(exc).__name__}: {exc}')
                reports.append(summary)
                print(json.dumps(summary), flush=True)
    return reports


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--split', choices=('train', 'cal'), default='cal')
    p.add_argument('--development-dir', type=Path,
                   default=ROOT/'output/review_campaign_20261203_changepoint/development_balanced',
                   help='parent directory containing TRAIN/CAL development only; never a final test')
    p.add_argument('--rows', default='all')
    p.add_argument('--reports', type=int, default=720)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--clock', choices=('measurement', 'elapsed'), default='measurement')
    p.add_argument('--delivery', choices=('fifo', 'coalesced'), default='coalesced',
                   help='elapsed replay scheduler; FIFO is one report per call')
    p.add_argument('--batch-size', type=int, default=3)
    p.add_argument('--cost', type=float, default=1000.)
    p.add_argument('--discrepancy', type=Path,
                   default=ROOT/'reproducibility/native_seven_development/complex_current_discrepancy.npz')
    p.add_argument('--discrepancy-coordinates', choices=('polar', 'cartesian'), default='cartesian')
    p.add_argument('--transition-error', type=Path,
                   help='TRAIN-fitted native physical transition covariance; omitted means deterministic dynamics')
    p.add_argument('--topology-end-prior', type=Path,
                   help='TRAIN duration prior for an explicitly selected experimental clearance policy')
    p.add_argument('--topology-end-policy', choices=('template', 'instant', 'native_replay'),
                   help='clearance policy; native_replay uses causal replay and TRAIN end-time priors')
    p.add_argument('--workers', type=int, default=1,
                   help='fixed CPU lanes (1-4); each lane owns a spawned worker')
    p.add_argument('--cpus', default=None,
                   help='optional comma-separated logical CPU IDs, one per worker')
    p.add_argument('--method', choices=('native', 'trees', 'cnnf', 'rival-hybrid', 'rival-physical', 'bank', 'bank-no-parallel',
                                       'bank-no-projection', 'bank-cached'), default='native')
    p.add_argument('--control-weights', type=Path,
                   default=ROOT/'output/review_campaign_20261203_changepoint/weights')
    a = p.parse_args()
    if not 1 <= a.workers <= 4:
        p.error('--workers must be between 1 and 4')
    if a.delivery == 'fifo' and a.clock != 'elapsed':
        p.error('--delivery fifo requires --clock elapsed')
    if a.output.exists():
        raise FileExistsError('preserving prior development output; choose a new destination')
    runtime = bootstrap.DEFAULT_RUNTIME
    bootstrap.activate(runtime)
    pinned_runtime_file_count = _verify_pinned_runtime(runtime)
    folder = a.development_dir.resolve()/a.split
    pmu_path, design_path = folder/'pmu.npy', folder/'design.json'
    raw = np.load(pmu_path, mmap_mode='r', allow_pickle=False)
    rows = list(range(len(raw))) if a.rows == 'all' else [int(v) for v in a.rows.split(',')]
    if len(rows) != len(set(rows)) or any(i < 0 or i >= len(raw) for i in rows):
        raise ValueError('rows must be distinct valid development indices')
    if not 24 <= a.reports <= raw.shape[1]:
        raise ValueError('report count must include startup and remain within the record')
    import psutil
    allowed_cpus = psutil.Process().cpu_affinity()
    if a.cpus is not None:
        try:
            cpus = [int(v.strip()) for v in a.cpus.split(',')]
        except ValueError:
            p.error('--cpus must be comma-separated integer CPU IDs')
        if len(cpus) != a.workers:
            p.error('--cpus must contain exactly one CPU per worker')
        if len(cpus) != len(set(cpus)):
            p.error('--cpus values must be distinct')
        if any(cpu not in allowed_cpus for cpu in cpus):
            p.error(f'--cpus must be a subset of the current process affinity: {allowed_cpus}')
    else:
        # Prefer distinct measured performance cores on this development host;
        # retain a portable deterministic fallback on other systems.
        preferred = [13, 18, 17, 14]
        cpus = [cpu for cpu in preferred if cpu in allowed_cpus][:a.workers]
        if len(cpus) < a.workers:
            cpus.extend(cpu for cpu in allowed_cpus if cpu not in cpus)
            cpus = cpus[:a.workers]
    if len(cpus) != a.workers:
        raise ValueError('requested CPU lanes are unavailable under the current affinity')
    weights_path = None
    weight_hashes = {}
    if a.method in ('trees', 'cnnf', 'rival-hybrid', 'rival-physical'):
        weights_path = a.control_weights.resolve()
        weight_hashes = _bundle_hashes(weights_path)
    a.output.mkdir(parents=True)
    sources = _source_hashes(runtime)
    pmu_digest = sha(pmu_path)
    discrepancy_path = str(a.discrepancy.resolve()) if a.discrepancy and a.method == 'native' else None
    transition_error_path = str(a.transition_error.resolve()) if a.transition_error and a.method == 'native' else None
    topology_end_prior_path = str(a.topology_end_prior.resolve()) if a.topology_end_prior and a.method == 'native' else None
    if topology_end_prior_path is not None and a.topology_end_policy is None:
        p.error('--topology-end-prior requires an explicit --topology-end-policy; experimental variants failed CAL')
    topology_end_policy = a.topology_end_policy or 'template'
    if topology_end_policy != 'template' and topology_end_prior_path is None:
        p.error('native clearance policies require --topology-end-prior')
    discrepancy_digest = sha(discrepancy_path) if discrepancy_path else None
    assets = _asset_hashes(runtime, weights_path, discrepancy_path, transition_error_path, topology_end_prior_path)
    snapshot_zip = a.output/'source_snapshot.zip'
    snapshot_zip_digest, archived_hashes = _write_source_snapshot(snapshot_zip,
        sources, assets, runtime, weights_path, discrepancy_path, transition_error_path, topology_end_prior_path)
    write(a.output/'manifest.json', dict(development_only=True, blind=False,
        diagnostic_subset=a.rows != 'all' or a.reports != raw.shape[1],
        full_population_records=len(raw), selected_rows=rows, reports=a.reports,
        clock=a.clock, delivery=a.delivery, method=a.method, batch_size=a.batch_size,
        false_action_cost=a.cost,
        workers=a.workers, cpu_lanes=cpus,
        control_weights_path=str(weights_path) if weights_path else None,
        control_weights_sha256=weight_hashes,
        pmu_sha256=pmu_digest, design_file='design.json',
        sources=sources, assets_sha256=assets,
        source_snapshot_zip='source_snapshot.zip',
        source_snapshot_zip_sha256=snapshot_zip_digest,
        source_snapshot_member_count=len(archived_hashes),
        pinned_runtime_files_verified_before_prediction=pinned_runtime_file_count,
        discrepancy_sha256=discrepancy_digest,
        discrepancy_coordinates=a.discrepancy_coordinates,
        transition_error_path=transition_error_path,
        topology_end_prior_path=topology_end_prior_path,
        topology_end_policy=topology_end_policy,
        constructor_time_excluded=True,
        dynamic_initialization_in_step_23_included=(a.method == 'native'),
        startup_assumes_24_nominal_reports=(a.method == 'native'),
        development_input_directory=str(folder),
        ablation_gates_recalibrated=False,
        exact_initialize_cache=(a.method == 'bank-cached'),
        exact_cache_limits=(dict(max_entries=1024, max_bytes=128*1024*1024)
                            if a.method == 'bank-cached' else None),
        operating_scale_is_plugin=(a.method == 'native'),
        global_nonlinear_optimality_claim=False))
    tasks_by_lane = {cpu: [] for cpu in cpus}
    for n, i in enumerate(rows):
        cpu = cpus[n % a.workers]
        output_path = a.output/f'{i:04d}.json'
        tasks_by_lane[cpu].append((str(runtime), str(pmu_path), str(output_path), i,
            a.reports, a.clock, a.batch_size, a.cost,
            discrepancy_path, discrepancy_digest, cpu, sources,
            a.method, str(weights_path) if weights_path else None, weight_hashes,
            a.discrepancy_coordinates, a.delivery, assets,
            str(snapshot_zip), snapshot_zip_digest, transition_error_path, topology_end_prior_path,
            topology_end_policy))
    lane_failures = []
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        futures = [pool.submit(_lane, lane) for lane in tasks_by_lane.values() if lane]
        for future in futures:
            try:
                future.result()
            except Exception as exc:
                lane_failures.append(f'{type(exc).__name__}: {exc}')

    # Fail closed to a complete immutable ledger before reading any design row.
    for task in (task for lane in tasks_by_lane.values() for task in lane):
        if not Path(task[2]).exists():
            detail = '; '.join(lane_failures) or 'worker returned without writing a prediction row'
            _failed_row(task, RuntimeError(detail))
    files = {f'{i:04d}.json': sha(a.output/f'{i:04d}.json') for i in rows}
    drift = {p: digest for p, digest in sources.items() if sha(ROOT/p) != digest}
    try:
        asset_drift = _asset_hashes(runtime, weights_path, discrepancy_path, transition_error_path, topology_end_prior_path) != assets
        asset_error = None
    except Exception as exc:
        asset_drift = True
        asset_error = f'{type(exc).__name__}: {exc}'
    weight_drift = bool(weights_path and _bundle_hashes(weights_path) != weight_hashes)
    discrepancy_drift = bool(discrepancy_path and sha(discrepancy_path) != discrepancy_digest)
    snapshot_drift = sha(snapshot_zip) != snapshot_zip_digest
    seal = dict(files=files, sources=sources, source_drift=drift,
                method=a.method, delivery=a.delivery, assets_sha256=assets,
                assets_drift=asset_drift, assets_error=asset_error,
                source_snapshot_zip_sha256=snapshot_zip_digest,
                source_snapshot_zip_drift=snapshot_drift,
                control_weights_sha256=weight_hashes,
                control_weights_drift=weight_drift,
                discrepancy_drift=discrepancy_drift,
                eligible_for_blind_claim=False)
    write(a.output/'prediction_seal.json', seal)
    if drift or asset_drift or weight_drift or discrepancy_drift or snapshot_drift:
        raise RuntimeError(f'source/input changed during prediction; label scoring stopped: {drift}, asset_drift={asset_drift}, asset_error={asset_error}, weight_drift={weight_drift}, discrepancy_drift={discrepancy_drift}, snapshot_drift={snapshot_drift}')
    _verify_pinned_runtime(runtime)
    # Verify the complete prediction ledger and source seal before labels are opened.
    if any(sha(a.output/name) != digest for name, digest in files.items()):
        raise RuntimeError('prediction row changed before label scoring')
    if _source_hashes(runtime) != sources:
        raise RuntimeError('source hash changed after prediction sealing; label scoring stopped')
    if weights_path and _bundle_hashes(weights_path) != weight_hashes:
        raise RuntimeError('control weights changed after prediction sealing; label scoring stopped')
    if _asset_hashes(runtime, weights_path, discrepancy_path, transition_error_path, topology_end_prior_path) != assets:
        raise RuntimeError('runtime/reader assets changed after prediction sealing; label scoring stopped')
    if sha(snapshot_zip) != snapshot_zip_digest:
        raise RuntimeError('source snapshot archive changed after prediction sealing; label scoring stopped')
    if sha(pmu_path) != pmu_digest:
        raise RuntimeError('development PMU input changed after prediction; label scoring stopped')
    # Validate every immutable row's JSON identity before opening design labels.
    for i in rows:
        row = json.loads((a.output/f'{i:04d}.json').read_text(encoding='utf-8'))
        if row.get('record') != i or row.get('status') not in ('complete', 'failed'):
            raise RuntimeError(f'invalid prediction row {i}; label scoring stopped')
    # Only now touch the design labels; record their immutable evaluation seal.
    design_digest = sha(design_path)
    write(a.output/'label_seal.json', dict(filename='design.json',
        design_sha256=design_digest, delivery=a.delivery,
        source_snapshot_zip_sha256=snapshot_zip_digest,
        prediction_seal_sha256=sha(a.output/'prediction_seal.json')))
    design = json.loads(design_path.read_text(encoding='utf-8'))
    selected = [design[i] for i in rows]
    ledgers = [json.loads((a.output/f'{i:04d}.json').read_text(encoding='utf-8')) for i in rows]
    from bayes_v3.release import _score_reader
    scored = _score_reader(selected, [dict(record=j, replay=dict(alarms=r['alarms']))
        for j, r in enumerate(ledgers)], rate_hz=30, deadline_s=1.5,
        block_count=max(int(row['block']) for row in selected)+1)
    scored.update(development_only=True, method=a.method, delivery=a.delivery,
                  diagnostic_subset=a.rows != 'all' or a.reports != raw.shape[1],
                  failures=sum(r['status'] != 'complete' for r in ledgers),
                  eligible_for_blind_claim=False, source_drift=drift,
                  design_sha256=design_digest)
    write(a.output/'scores.json', scored)
    print(json.dumps(clean({k: v for k, v in scored.items()
                            if k in ('point_metrics', 'by_class', 'failures')})))


if __name__ == '__main__':
    main()
