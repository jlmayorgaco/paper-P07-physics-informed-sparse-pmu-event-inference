#!/usr/bin/env python3
"""Create and verify a self-contained switch_pair reproduction ZIP."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FREEZE = ROOT / "output/switch_pair/fit/freeze.json"
DEFAULT_OUTPUT = ROOT / "output/switch_pair/bundles/switch_pair_reproduction.zip"
RUNTIME_ROOT = "output/reproducibility/runtime"
CACHE_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_repo_path(value: str) -> str:
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"unsafe freeze path: {value!r}")
    return path.as_posix()


def is_runtime_path(relative: str) -> bool:
    return relative == RUNTIME_ROOT or relative.startswith(RUNTIME_ROOT + "/")


def cache_excluded(path: Path) -> bool:
    return any(part in CACHE_DIRS for part in path.parts) or path.suffix == ".pyc"


def collect_files(include_runtime: bool) -> tuple[dict[str, Path], dict[str, str]]:
    if not FREEZE.is_file():
        raise FileNotFoundError(
            f"Cannot package before the final fit freeze exists: {FREEZE.relative_to(ROOT)}"
        )
    freeze = json.loads(FREEZE.read_text(encoding="utf-8"))
    frozen = freeze.get("files")
    if not isinstance(frozen, dict) or not frozen:
        raise ValueError("fit/freeze.json must contain a non-empty 'files' mapping")

    included: dict[str, Path] = {}
    omitted_runtime: dict[str, str] = {}

    def add(relative: str) -> None:
        relative = safe_repo_path(relative)
        path = ROOT.joinpath(*PurePosixPath(relative).parts)
        if not path.is_file():
            raise FileNotFoundError(f"required reproduction file is missing: {relative}")
        included[relative] = path

    for raw, expected in frozen.items():
        relative = safe_repo_path(str(raw))
        path = ROOT.joinpath(*PurePosixPath(relative).parts)
        if is_runtime_path(relative) and not include_runtime:
            if path.is_file():
                actual = sha256(path)
                if actual != expected:
                    raise RuntimeError(f"freeze hash mismatch for {relative}: {actual} != {expected}")
            omitted_runtime[relative] = str(expected)
            continue
        if not path.is_file():
            raise FileNotFoundError(f"frozen file is missing: {relative}")
        actual = sha256(path)
        if actual != expected:
            raise RuntimeError(f"freeze hash mismatch for {relative}: {actual} != {expected}")
        included[relative] = path

    panel_receipt_path = ROOT / "reproducibility/switch_pair/panel_receipt.json"
    panel_protocol_path = ROOT / "reproducibility/switch_pair/panel_protocol.json"
    as_run_generator = ROOT / "output/switch_pair/held/generator_as_run.py"
    panel_receipt = json.loads(panel_receipt_path.read_text(encoding="utf-8"))
    checks = {
        "pmu_sha256": ROOT / "output/switch_pair/held/pmu.npy",
        "design_sha256": ROOT / "output/switch_pair/held/design.json",
        "protocol_sha256": panel_protocol_path,
        "generator_sha256": ROOT / "simulators/switch_pair_panel.py",
        "generation_source_sha256": as_run_generator,
    }
    for key, path in checks.items():
        if not path.is_file() or sha256(path) != panel_receipt.get(key):
            raise RuntimeError(f"panel receipt hash mismatch for {key}: {path.relative_to(ROOT)}")

    required = [
        "output/switch_pair/fit/freeze.json",
        "output/switch_pair/fit/bank.npz",
        "output/switch_pair/fit/policy.json",
        "output/switch_pair/held/pmu.npy",
        "output/switch_pair/held/design.json",
        "output/switch_pair/held/generator_as_run.py",
        "simulators/switch_pair_panel.py",
        "scripts/package_switch_pair.py",
        "scripts/verify_switch_pair.py",
        "scripts/diagnose_switch_pair_agreement.py",
        "docs/switch_pair.md",
        "cli/switch_pair_replay.py",
        "models/switch_pair.py",
        "reproducibility/bootstrap.py",
        "reproducibility/requirements.txt",
        "reproducibility/switch_pair/panel_protocol.json",
        "reproducibility/switch_pair/panel_receipt.json",
        "reproducibility/switch_pair/comparison.json",
        "reproducibility/switch_pair/independent_recount.json",
        "output/switch_pair/replay/label_seal.json",
        "output/switch_pair/replay/comparison.json",
        "output/rival_study/estimation/split.json",
        "output/rival_study/fit_freeze.json",
        "reproducibility/asset_decision/combined_receipt.json",
    ]
    for relative in required:
        add(relative)

    # Preserve every switch_pair receipt, protocol, ledger, freeze, and replay record.
    repro_dir = ROOT / "reproducibility/switch_pair"
    for path in repro_dir.rglob("*"):
        if path.is_file() and not cache_excluded(path):
            add(path.relative_to(ROOT).as_posix())

    # Fit contains the policy, bank and its associated receipts/ledgers. Include all of it.
    fit_dir = ROOT / "output/switch_pair/fit"
    for path in fit_dir.rglob("*"):
        if path.is_file() and not cache_excluded(path):
            add(path.relative_to(ROOT).as_posix())

    # Keep held inputs, as-run provenance, and any adjacent input receipts.
    held_dir = ROOT / "output/switch_pair/held"
    for path in held_dir.rglob("*"):
        if path.is_file() and not cache_excluded(path):
            add(path.relative_to(ROOT).as_posix())

    # Numeric row files contain the actual arrival and return time for each report.
    replay = ROOT / "output/switch_pair/replay"
    for path in replay.rglob("*"):
        if path.is_file() and not cache_excluded(path):
            add(path.relative_to(ROOT).as_posix())
    for method in ("prior", "candidate"):
        folder = replay / "passes" / method
        seal = json.loads((folder / "prediction_seal.json").read_bytes())
        for name, expected in seal["rows_sha256"].items():
            if sha256(folder / name) != expected:
                raise RuntimeError(f"Prediction ledger differs from its seal: {method}/{name}")

    # Add all fit-frozen dependencies, including the predecessor weights, source, and policy.
    if include_runtime:
        runtime = ROOT / RUNTIME_ROOT
        if runtime.is_dir():
            for path in runtime.rglob("*"):
                if path.is_file() and not cache_excluded(path):
                    add(path.relative_to(ROOT).as_posix())
        else:
            missing = [p for p in frozen if is_runtime_path(str(p).replace("\\", "/"))]
            if missing:
                raise FileNotFoundError("--include-runtime requested but runtime tree is absent")

    return dict(sorted(included.items())), dict(sorted(omitted_runtime.items()))


def build_bundle(output: Path, include_runtime: bool) -> dict:
    output = output.resolve()
    try:
        output.relative_to(ROOT)
    except ValueError as exc:
        raise ValueError("ZIP output must be inside the repository") from exc
    if output.exists():
        raise FileExistsError(f"preserving existing bundle: {output}")

    files, omitted_runtime = collect_files(include_runtime)
    hashes = {name: sha256(path) for name, path in files.items()}
    uncompressed_bytes = sum(path.stat().st_size for path in files.values())
    runtime_uncompressed_bytes = sum(
        path.stat().st_size for name, path in files.items() if is_runtime_path(name)
    )
    manifest = {
        "schema": 1,
        "bundle": "switch_pair_reproduction",
        "paths": "repository-relative POSIX paths",
        "files": hashes,
        "uncompressed_bytes": uncompressed_bytes,
        "runtime_uncompressed_bytes": runtime_uncompressed_bytes,
        "omitted_runtime_assets": omitted_runtime,
        "runtime_note": (
            "Runtime omitted by default; install the pinned runtime with "
            "python reproducibility/bootstrap.py install."
            if not include_runtime else "Runtime tree included with cache directories and .pyc files excluded."
        ),
        "index_hash_scope": "all ZIP members except SHA256SUMS.json itself",
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, path in files.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, path.read_bytes())
        info = zipfile.ZipInfo("SHA256SUMS.json", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = (stat.S_IFREG | 0o644) << 16
        archive.writestr(info, manifest_bytes)

    # Verify every packaged member against the index and each input against its source hash.
    manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
    with zipfile.ZipFile(output, "r") as archive:
        archived_manifest = json.loads(archive.read("SHA256SUMS.json"))
        if archived_manifest != manifest:
            raise RuntimeError("embedded SHA index changed during ZIP creation")
        for name, expected in hashes.items():
            actual = hashlib.sha256(archive.read(name)).hexdigest()
            if actual != expected:
                raise RuntimeError(f"ZIP member hash mismatch: {name}")
        if set(archive.namelist()) != set(hashes) | {"SHA256SUMS.json"}:
            raise RuntimeError("ZIP member list differs from the indexed file list")

    return {
        "zip": output.relative_to(ROOT).as_posix(),
        "zip_sha256": sha256(output),
        "index_sha256": manifest_hash,
        "indexed_files": len(hashes),
        "omitted_runtime_assets": len(omitted_runtime),
        "uncompressed_bytes": uncompressed_bytes,
        "runtime_uncompressed_bytes": runtime_uncompressed_bytes,
        "zip_bytes": output.stat().st_size,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--include-runtime", action="store_true",
                        help="include the runtime tree (cache directories and .pyc files are excluded)")
    args = parser.parse_args()
    print(json.dumps(build_bundle(args.output, args.include_runtime), indent=2))


if __name__ == "__main__":
    main()
