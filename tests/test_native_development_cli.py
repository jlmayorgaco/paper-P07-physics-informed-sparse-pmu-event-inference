from __future__ import annotations

import hashlib
import json
from pathlib import Path
import zipfile

from cli import native_development as cli


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_source_snapshot_archives_exact_sources_and_runtime_release_manifest(tmp_path, monkeypatch):
    root = tmp_path/'workspace'
    runtime = root/'output/reproducibility/runtime'
    source = root/'reproducibility/fifo_replay.py'
    native_bank = runtime/'src/bayes_v3/native_bank.npz'
    manifest_path = runtime/'runtime_manifest.json'
    for path in (source, native_bank, manifest_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b'fifo helper bytes')
    native_bank.write_bytes(b'native bank bytes')
    release_hash = _sha(native_bank)
    manifest_path.write_text(json.dumps({'files': {
        'src/bayes_v3/native_bank.npz': release_hash,
        'unused/large_bank.npy': 'f'*64}}), encoding='utf-8')
    monkeypatch.setattr(cli, 'ROOT', root)
    monkeypatch.setattr(cli, '_asset_paths', lambda *_args, **_kwargs: {
        manifest_path.relative_to(root).as_posix(): manifest_path,
        native_bank.relative_to(root).as_posix(): native_bank})
    sources = {source.relative_to(root).as_posix(): _sha(source)}
    assets = {manifest_path.relative_to(root).as_posix(): _sha(manifest_path),
              native_bank.relative_to(root).as_posix(): release_hash}

    archive_path = tmp_path/'source_snapshot.zip'
    digest, archived = cli._write_source_snapshot(archive_path, sources, assets,
                                                   runtime)

    assert digest == _sha(archive_path)
    assert set(archived) == set(sources) | set(assets)
    with zipfile.ZipFile(archive_path) as archive:
        hashes = json.loads(archive.read('snapshot/HASHES.json'))
        requirement = json.loads(archive.read('snapshot/RUNTIME_ARCHIVE_REQUIREMENT.json'))
        assert hashes['files'] == archived
        assert archive.read(source.relative_to(root).as_posix()) == source.read_bytes()
        assert archive.read(native_bank.relative_to(root).as_posix()) == native_bank.read_bytes()
    assert requirement['release_archive_sha256']
    assert requirement['pinned_runtime_asset_hashes']['unused/large_bank.npy'] == 'f'*64
    assert 'unused/large_bank.npy' in requirement['runtime_assets_available_from_pinned_release']


def test_partial_failure_ledgers_keep_only_stamped_alarms():
    alarms = [
        {'code': 3, 'published': 10, 'publish_call_end_seconds': .34},
        {'code': 4, 'published': 12},
    ]
    assert cli._stamped_alarms(alarms) == [alarms[0]]
