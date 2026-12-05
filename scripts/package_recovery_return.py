#!/usr/bin/env python3
"""Build and verify the recovery_return incremental release bundle."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BASE_BUNDLE = ROOT / "output/switch_pair/bundles/switch_pair_reproduction.zip"
BASE_BUNDLE_SHA256 = "f2e101fa4a86e7348199b3352253a66bf6ecd7a9e09df80c9ff6478167575109"
BASE_INDEX_SHA256 = "189d336b3945bcf037d617984078fb8bac7359bb9bfeb31086cf3e5a6bb917ed"
RECOVERY_FREEZE = ROOT / "output/recovery_return/fit/freeze.json"
PREDECESSOR_FREEZE = ROOT / "reproducibility/switch_pair/freeze.json"
RUNTIME_PREFIX = "output/reproducibility/runtime"
OUTPUT = ROOT / "output/recovery_return/bundles/recovery_return_increment.zip"
CACHE_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_relative(value: str) -> str:
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"unsafe repository path: {value!r}")
    return path.as_posix()


def is_runtime(path: str) -> bool:
    return path == RUNTIME_PREFIX or path.startswith(RUNTIME_PREFIX + "/")


def excluded(path: Path) -> bool:
    return any(part in CACHE_PARTS for part in path.parts) or path.suffix == ".pyc"


def read_and_verify_base() -> tuple[dict, bytes, str]:
    if not BASE_BUNDLE.is_file():
        raise FileNotFoundError(f"missing predecessor release: {BASE_BUNDLE.relative_to(ROOT)}")
    archive_sha = sha256_file(BASE_BUNDLE)
    if archive_sha != BASE_BUNDLE_SHA256:
        raise RuntimeError(f"predecessor ZIP SHA mismatch: {archive_sha}")
    with zipfile.ZipFile(BASE_BUNDLE, "r") as archive:
        names = set(archive.namelist())
        if "SHA256SUMS.json" not in names:
            raise RuntimeError("predecessor release has no SHA256SUMS.json")
        index_bytes = archive.read("SHA256SUMS.json")
        index_sha = sha256_bytes(index_bytes)
        if index_sha != BASE_INDEX_SHA256:
            raise RuntimeError(f"predecessor index SHA mismatch: {index_sha}")
        index = json.loads(index_bytes)
        expected = index.get("files")
        if not isinstance(expected, dict) or names != set(expected) | {"SHA256SUMS.json"}:
            raise RuntimeError("predecessor ZIP members differ from its SHA index")
        for name, digest in expected.items():
            if sha256_bytes(archive.read(name)) != digest:
                raise RuntimeError(f"predecessor member failed SHA verification: {name}")
    return index, index_bytes, archive_sha


def gather(output: Path) -> tuple[dict[str, Path], dict, dict, dict]:
    base_index, _, base_sha = read_and_verify_base()
    base_files = base_index["files"]
    if not RECOVERY_FREEZE.is_file():
        raise FileNotFoundError(
            "calibration and freeze must finish first: "
            "output/recovery_return/fit/freeze.json"
        )
    freeze = json.loads(RECOVERY_FREEZE.read_text(encoding="utf-8"))
    frozen_files = freeze.get("files")
    if not isinstance(frozen_files, dict) or not frozen_files:
        raise ValueError("recovery_return fit freeze needs a non-empty files map")
    previous_sha = sha256_file(PREDECESSOR_FREEZE)
    if freeze.get("predecessor_sha256") != previous_sha:
        raise RuntimeError("recovery_return freeze does not bind the inherited switch_pair freeze")
    inherited_freeze_sha = base_files.get("reproducibility/switch_pair/freeze.json")
    if inherited_freeze_sha != previous_sha:
        raise RuntimeError("base ZIP does not contain the exact predecessor freeze")

    included: dict[str, Path] = {}
    inherited: dict[str, str] = {}
    runtime_assets: dict[str, str] = {}

    def add(relative: str) -> None:
        relative = safe_relative(relative)
        path = ROOT.joinpath(*PurePosixPath(relative).parts)
        if not path.is_file():
            raise FileNotFoundError(f"incremental asset missing: {relative}")
        included[relative] = path

    for raw_path, expected in sorted(frozen_files.items()):
        relative = safe_relative(str(raw_path))
        expected = str(expected)
        if is_runtime(relative):
            local = ROOT.joinpath(*PurePosixPath(relative).parts)
            if local.is_file() and sha256_file(local) != expected:
                raise RuntimeError(f"pinned runtime file differs: {relative}")
            runtime_assets[relative] = expected
            continue
        local = ROOT.joinpath(*PurePosixPath(relative).parts)
        if not local.is_file():
            raise FileNotFoundError(f"frozen dependency missing: {relative}")
        actual = sha256_file(local)
        if actual != expected:
            raise RuntimeError(f"recovery freeze SHA mismatch for {relative}")
        if base_files.get(relative) == expected:
            inherited[relative] = expected
        else:
            included[relative] = local

    # Include the complete recovery-return outputs, not only freeze-listed files.
    for relative_dir in (
        "output/recovery_return/fit",
        "output/recovery_return/held",
        "output/recovery_return/replay",
        "reproducibility/recovery_return",
    ):
        folder = ROOT / relative_dir
        if not folder.is_dir():
            raise FileNotFoundError(f"required release directory missing: {relative_dir}")
        for path in folder.rglob("*"):
            if path.is_file() and not excluded(path):
                add(path.relative_to(ROOT).as_posix())

    required = (
        "output/sequential_graph_risk/fault_clearance/bank/site.npy",
        "output/sequential_graph_risk/fault_clearance/freeze.json",
        "simulators/recovery_return_panel.py",
        "models/recovery_return.py",
        "cli/recovery_return_fit.py",
        "cli/recovery_return_replay.py",
        "scripts/verify_recovery_return.py",
        "scripts/recount_recovery_release.py",
        "reproducibility/bootstrap.py",
        "reproducibility/requirements.txt",
        "scripts/package_recovery_return.py",
        "docs/recovery_return.md",
    )
    for relative in required:
        path = ROOT / relative
        if not path.is_file():
            raise FileNotFoundError(f"required new dependency missing: {relative}")
        digest = sha256_file(path)
        if base_files.get(relative) == digest:
            inherited[relative] = digest
        else:
            add(relative)

    # site.npy is a new electrical-bank dependency and must be present in the increment,
    # unless the exact byte hash is already available in the predecessor bundle.
    site_path = "output/sequential_graph_risk/fault_clearance/bank/site.npy"
    site_sha = sha256_file(ROOT / site_path)
    if site_path not in included and base_files.get(site_path) != site_sha:
        raise RuntimeError("the incremental bundle must contain the new frozen bank site.npy")

    # Every declared freeze dependency must be either included, inherited, or runtime-pinned.
    accounted = set(included) | set(inherited) | set(runtime_assets)
    missing = set(safe_relative(str(x)) for x in frozen_files) - accounted
    if missing:
        raise RuntimeError(f"unaccounted frozen dependencies: {sorted(missing)}")

    base_link = {
        "bundle": BASE_BUNDLE.relative_to(ROOT).as_posix(),
        "zip_sha256": base_sha,
        "index_member": "SHA256SUMS.json",
        "index_sha256": BASE_INDEX_SHA256,
        "inherited_freeze": "reproducibility/switch_pair/freeze.json",
        "inherited_freeze_sha256": previous_sha,
        "extract_before": "recovery_return_increment.zip",
    }
    return dict(sorted(included.items())), base_link, dict(sorted(inherited.items())), dict(sorted(runtime_assets.items()))


def create_bundle(output: Path) -> dict:
    output = output.resolve()
    try:
        output.relative_to(ROOT)
    except ValueError as exc:
        raise ValueError("bundle path must stay inside the repository") from exc
    if output.exists():
        raise FileExistsError(f"preserving existing incremental bundle: {output}")
    files, base_link, inherited, runtime_assets = gather(output)
    base_link_bytes = (json.dumps(base_link, indent=2, sort_keys=True) + "\n").encode("utf-8")
    hashes = {name: sha256_file(path) for name, path in files.items()}
    if "BASE_BUNDLE.json" in hashes:
        raise ValueError("reserved ZIP member name collision: BASE_BUNDLE.json")
    hashes["BASE_BUNDLE.json"] = sha256_bytes(base_link_bytes)
    manifest = {
        "schema": 1,
        "bundle": "recovery_return_increment",
        "repository_relative_paths": True,
        "base_bundle": base_link,
        "files": dict(sorted(hashes.items())),
        "inherited_from_base_bundle": inherited,
        "runtime_pinned_external": runtime_assets,
        "included_bytes": sum(path.stat().st_size for path in files.values()) + len(base_link_bytes),
        "ledger_and_seal_files": sorted(
            name for name in hashes if any(term in Path(name).name.lower()
                for term in ("ledger", "seal", "receipt", "freeze", "manifest", "log"))
        ),
        "replay_ledger_paths": sorted(
            name for name in hashes if name.startswith("output/recovery_return/replay/")
        ),
        "recovery_evidence_paths": sorted(
            name for name in hashes if name.startswith("reproducibility/recovery_return/")
        ),
        "index_scope": "all ZIP members except SHA256SUMS.json itself",
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        members = {**files, "BASE_BUNDLE.json": None}
        for name, path in sorted(members.items()):
            data = base_link_bytes if path is None else path.read_bytes()
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, data)
        info = zipfile.ZipInfo("SHA256SUMS.json", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = (stat.S_IFREG | 0o644) << 16
        archive.writestr(info, manifest_bytes)

    index_sha = sha256_bytes(manifest_bytes)
    with zipfile.ZipFile(output, "r") as archive:
        if sha256_bytes(archive.read("SHA256SUMS.json")) != index_sha:
            raise RuntimeError("internal SHA index changed during ZIP creation")
        if set(archive.namelist()) != set(hashes) | {"SHA256SUMS.json"}:
            raise RuntimeError("ZIP entries differ from index")
        for name, expected in hashes.items():
            if sha256_bytes(archive.read(name)) != expected:
                raise RuntimeError(f"increment member SHA mismatch: {name}")
        # Re-open the base link embedded in the increment and verify its exact target.
        embedded_base = json.loads(archive.read("BASE_BUNDLE.json"))
        if embedded_base != base_link or embedded_base["zip_sha256"] != sha256_file(BASE_BUNDLE):
            raise RuntimeError("base release link failed verification")

    return {
        "zip": output.relative_to(ROOT).as_posix(),
        "zip_sha256": sha256_file(output),
        "internal_index_sha256": index_sha,
        "indexed_files": len(hashes),
        "inherited_links": len(inherited),
        "external_runtime_assets": len(runtime_assets),
        "ledger_and_seal_files": len(manifest["ledger_and_seal_files"]),
        "included_bytes": manifest["included_bytes"],
        "zip_bytes": output.stat().st_size,
        "base_bundle_sha256": base_link["zip_sha256"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(json.dumps(create_bundle(args.output), indent=2))


if __name__ == "__main__":
    main()
