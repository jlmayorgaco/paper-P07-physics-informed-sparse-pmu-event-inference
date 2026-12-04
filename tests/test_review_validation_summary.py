"""A sample-clock ledger has no wall-time prefix stamp; do not invent one."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType
import zipfile

import pytest

from reproducibility import bootstrap

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('review_summary', ROOT/'scripts/summarize_review_validation.py')
summary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(summary)


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding='utf-8')


def _fixture(tmp_path, monkeypatch):
    folder = tmp_path/'run'
    folder.mkdir()
    design = tmp_path/'cal/design.json'
    event = dict(code=1, source='BUS6', onset=10)
    alarm = dict(code=1, source='BUS6', detected=10, published=10,
                 publish_call_end_seconds=10/30.)
    _write(design, [dict(block=0, truth=[event])])
    row = dict(record=0, status='complete', method='bank', alarms=[alarm],
               step_timings_seconds=[.001])
    _write(folder/'0000.json', row)
    with zipfile.ZipFile(folder/'source_snapshot.zip', 'w') as archive:
        archive.writestr('snapshot/HASHES.json', '{}')
    scorer = tmp_path/'output/reproducibility/runtime/src/bayes_v3/release.py'
    scorer.parent.mkdir(parents=True)
    scorer.write_text('# scorer bytes\n', encoding='utf-8')
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    manifest = dict(development_only=True, blind=False, method='bank', clock='measurement',
        delivery='coalesced', selected_rows=[0], pmu_sha256='pinned raw bytes',
        development_input_directory=str(design.parent),
        source_snapshot_zip_sha256=digest(folder/'source_snapshot.zip'),
        sources={scorer.relative_to(tmp_path).as_posix(): digest(scorer)})
    _write(folder/'manifest.json', manifest)
    _write(folder/'prediction_seal.json', dict(files={'0000.json': digest(folder/'0000.json')}))
    _write(folder/'label_seal.json', dict(prediction_seal_sha256=digest(folder/'prediction_seal.json'),
                                         design_sha256=digest(design)))
    expected = dict(point_metrics=dict(detection=1., family=1., joint=1., macro_f1=1., extras=0.),
                    by_class={'1': dict(events=1, detected=1, family=1, joint=1)})
    _write(folder/'scores.json', expected)
    package = ModuleType('bayes_v3')
    release = ModuleType('bayes_v3.release')
    release._score_reader = lambda *_args, **_kwargs: expected
    release._event_match = lambda *_args, **_kwargs: ([(event, alarm)], set())
    monkeypatch.setitem(sys.modules, 'bayes_v3', package)
    monkeypatch.setitem(sys.modules, 'bayes_v3.release', release)
    monkeypatch.setattr(bootstrap, 'activate', lambda: tmp_path/'output/reproducibility/runtime')
    monkeypatch.setattr(summary, 'ROOT', tmp_path)
    return folder


def test_sample_clock_does_not_require_or_fabricate_elapsed_latency(tmp_path, monkeypatch):
    folder = _fixture(tmp_path, monkeypatch)
    result = summary.audit(folder)
    assert result['point_metrics']['joint'] == 1.
    assert result['latency_components_by_class']['1']['total_s'] == {'n': 0}
    assert result['clock'] == 'measurement'


def test_changed_score_is_rejected_even_with_intact_prediction_seal(tmp_path, monkeypatch):
    folder = _fixture(tmp_path, monkeypatch)
    path = folder/'scores.json'
    altered = json.loads(path.read_text())
    altered['point_metrics']['joint'] = .2
    _write(path, altered)
    with pytest.raises(ValueError, match='does not reconstruct'):
        summary.audit(folder)


def test_changed_prediction_is_rejected_before_reconstruction(tmp_path, monkeypatch):
    folder = _fixture(tmp_path, monkeypatch)
    path = folder/'0000.json'
    altered = json.loads(path.read_text())
    altered['alarms'][0]['publish_call_end_seconds'] = 0.
    _write(path, altered)
    with pytest.raises(ValueError, match='changed prediction row'):
        summary.audit(folder)
