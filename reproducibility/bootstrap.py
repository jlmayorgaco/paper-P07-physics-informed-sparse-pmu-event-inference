"""Fetch, authenticate, and activate the compact ANDES seven-class runtime."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sys
import urllib.request
import zipfile

ARCHIVE_URL = (
    "https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference"
    "/releases/download/andes7-replication-v1/andes7-runtime.zip"
)
# Updated together with the immutable GitHub release asset.
ARCHIVE_SHA256 = "0289828d713fe31491fd522da469150ea183613edea2223a12b8ee85316db0bf"
DEFAULT_RUNTIME = Path(__file__).resolve().parents[1] / "output/reproducibility/runtime"
ARCHIVE_NAME = "andes7-runtime.zip"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _archive(path: Path | None) -> Path:
    if path is not None:
        target = path.expanduser().resolve()
        if not target.is_file():
            raise FileNotFoundError(target)
        return target
    cache = DEFAULT_RUNTIME.parent / "downloads"
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / ARCHIVE_NAME
    if target.is_file() and sha256(target) == ARCHIVE_SHA256:
        return target
    temporary = target.with_suffix(".download")
    try:
        urllib.request.urlretrieve(ARCHIVE_URL, temporary)
        if sha256(temporary) != ARCHIVE_SHA256:
            raise ValueError("downloaded runtime archive SHA-256 does not match the pinned release")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def verify_archive(path: Path | None = None) -> dict:
    archive = _archive(path)
    digest = sha256(archive)
    if digest != ARCHIVE_SHA256:
        raise ValueError(f"runtime archive digest mismatch: {digest}")
    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()
        if len(names) != len(set(names)):
            raise ValueError("runtime archive contains duplicate paths")
        if "runtime_manifest.json" not in names:
            raise ValueError("runtime archive lacks runtime_manifest.json")
        manifest = json.loads(bundle.read("runtime_manifest.json"))
        for name, expected in manifest["files"].items():
            if name not in names:
                raise ValueError(f"runtime archive member missing: {name}")
            if hashlib.sha256(bundle.read(name)).hexdigest() != expected:
                raise ValueError(f"runtime archive member digest mismatch: {name}")
        return {"archive": str(archive), "sha256": digest,
                "members": len(manifest["files"]), "manifest": manifest}


def materialize(path: Path | None = None, runtime: Path | None = None) -> Path:
    verified = verify_archive(path)
    archive = Path(verified["archive"])
    destination = (runtime or DEFAULT_RUNTIME).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        manifest = verified["manifest"]["files"]
        for name, expected in manifest.items():
            relative = PurePosixPath(name)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"unsafe path in runtime manifest: {name}")
            target = destination.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            content = bundle.read(name)
            if target.exists():
                if sha256(target) != expected:
                    raise FileExistsError(f"runtime file differs; preserving it: {target}")
                continue
            temporary = target.with_name(target.name + f".{os.getpid()}.tmp")
            try:
                with temporary.open("xb") as stream:
                    stream.write(content)
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
        manifest_target = destination / "runtime_manifest.json"
        manifest_bytes = bundle.read("runtime_manifest.json")
        if manifest_target.exists():
            if manifest_target.read_bytes() != manifest_bytes:
                raise FileExistsError(f"runtime manifest differs; preserving it: {manifest_target}")
        else:
            manifest_target.write_bytes(manifest_bytes)
    _write_runtime_receipt(destination, verified)
    return destination


def _write_runtime_receipt(runtime: Path, verified: dict) -> None:
    receipt = runtime / "runtime_install.json"
    payload = {"archive_sha256": verified["sha256"],
               "member_count": verified["members"],
               "runtime_manifest_sha256": hashlib.sha256(
                   json.dumps(verified["manifest"], sort_keys=True).encode()).hexdigest()}
    if receipt.exists():
        if json.loads(receipt.read_text(encoding="utf-8")) != payload:
            raise FileExistsError(f"runtime receipt differs; preserving it: {receipt}")
        return
    receipt.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def activate(runtime: Path | str | None = None) -> Path:
    """Add the portable reader tree to imports and bind the small B01 assets.

    Call after installing reproducibility/requirements.txt and before importing
    ``bayes_v3``, ``bayes_v2.plants``, or running an ANDES simulation.
    """
    root = (Path(runtime) if runtime is not None else DEFAULT_RUNTIME).expanduser().resolve()
    if not (root / "src/bayes_v3/model.py").is_file():
        raise FileNotFoundError(f"runtime is not materialized: {root}; run bootstrap.py install")
    source = str(root / "src")
    if source not in sys.path:
        sys.path.insert(0, source)
    calibration = root / "data/andes_reference"
    os.environ["P07_RUNTIME_ROOT"] = str(root)
    os.environ["P07_CALIBRATION_DIR"] = str(calibration)
    os.environ["P07_SCIENCE_ARCHIVE"] = str(root / "data/science")

    # The frozen generator predates portable paths and stores its historic NAS
    # default in a module constant. Rebind only that filesystem location.
    import importlib
    generator = importlib.import_module("andes_paired_torque_dec01")
    generator.REFERENCE = calibration
    return root


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "install", "path"))
    parser.add_argument("--archive", type=Path, help="local archive (default: pinned GitHub release)")
    parser.add_argument("--runtime", type=Path, help="external runtime directory")
    args = parser.parse_args()
    if args.command == "verify":
        result = verify_archive(args.archive)
        print(json.dumps({key: value for key, value in result.items() if key != "manifest"}, indent=2))
    elif args.command == "install":
        target = materialize(args.archive, args.runtime)
        print(target)
    else:
        print((args.runtime or DEFAULT_RUNTIME).expanduser().resolve())


if __name__ == "__main__":
    main()
