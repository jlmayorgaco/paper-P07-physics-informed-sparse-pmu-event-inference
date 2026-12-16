"""Materialize the frozen ANDES blind panel with deterministic retries.

This module deliberately delegates event schedules, measurement physics,
noise, scoring design and block serialization to the legacy ``plants`` module
inside the authenticated runtime. It only adds (1) a bounded integration-step
retry that reuses exactly the same record inputs, and (2) recovery of atomic
staging directories left by an interrupted process.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parents[1]
BLAS_KEYS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")
for _key in BLAS_KEYS:
    os.environ[_key] = "1"

_CONVERGENCE_MESSAGE = "ANDES DAE run failed or did not reach 24 seconds"
_WORKER_CACHE: dict[str, Any] = {}


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _bootstrap_module():
    path = REPO / "reproducibility" / "bootstrap.py"
    spec = importlib.util.spec_from_file_location("p07_reproducibility_bootstrap", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load authenticated runtime bootstrap at {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _activate(runtime: Path):
    runtime = runtime.expanduser().resolve()
    if not (runtime / "src" / "andes_paired_torque_dec01.py").is_file():
        raise FileNotFoundError(f"runtime lacks the frozen ANDES simulator: {runtime}")
    root_s, source_s = str(REPO), str(runtime / "src")
    if root_s not in sys.path:
        sys.path.insert(0, root_s)
    if source_s not in sys.path:
        sys.path.insert(0, source_s)
    _bootstrap_module().activate(runtime)
    plants = importlib.import_module("bayes_v2.plants")
    module_path = Path(plants.__file__).resolve()
    try:
        module_path.relative_to(runtime / "src")
    except ValueError as exc:
        raise ImportError(f"loaded plants module is not from active runtime: {module_path}") from exc
    return plants


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    payload = json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _task_worker(task: tuple):
    """Process-pool-safe entry into the packaged deterministic DAE retry solver."""
    runtime = Path(os.environ["P07_BLIND_RUNTIME"])
    cache_key = str(runtime.resolve())
    if cache_key not in _WORKER_CACHE:
        plants = _activate(runtime)
        solver = importlib.import_module("bayes_v3.andes_solver").solve_record
        _WORKER_CACHE[cache_key] = (plants, solver)
    plants, solver = _WORKER_CACHE[cache_key]
    result = solver(task)
    record = np.asarray(result[0])
    if record.shape != (720, 8, 5) or not np.isfinite(record).all():
        raise RuntimeError("packaged ANDES solver returned malformed or nonfinite PMU values")
    return result


def _quarantine(directory: Path, label: str, *, parent: Path | None = None) -> Path:
    parent = parent or directory.parent
    base = f"{directory.name}.quarantine"
    index = 0
    while True:
        suffix = "" if index == 0 else f"_{index:02d}"
        target = parent / f"{base}{suffix}"
        if not target.exists():
            directory.replace(target)
            return target
        index += 1


def _expected_block_seeds(plants, seed: int, blocks: int) -> dict[int, tuple[int, int]]:
    import andes
    case = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    catalog = plants.andes_catalog(case)
    output = {}
    for block in range(blocks):
        rng = np.random.default_rng(np.random.SeedSequence([int(seed), block, 3101]))
        plants.draw_andes_block(catalog, rng, block, reserved=True)
        output[block] = int(rng.integers(1, 2**31 - 1)), int(rng.integers(1, 2**31 - 1))
    return output


def _stage_hashes_valid(directory: Path, seal: dict) -> bool:
    names = seal.get("sha256", {})
    expected = {"pmu.npy", "source_pmu.npy", "design.json"}
    if set(names) != expected:
        return False
    try:
        return all((directory / name).is_file() and _sha(directory / name) == digest
                   for name, digest in names.items())
    except OSError:
        return False


def _recover_interrupted_staging(plants, folder: Path, seed: int, closure_sha256: str, blocks: int) -> None:
    """Promote verifiably sealed block stages; quarantine incomplete stages losslessly."""
    block_root = folder / "blocks"
    block_root.mkdir(parents=True, exist_ok=True)
    expected = _expected_block_seeds(plants, seed, blocks)
    manifest_path = folder / "blocks_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {
        "plant": "andes", "closure_sha256": closure_sha256, "blocks": {}}
    if manifest.get("plant") != "andes" or manifest.get("closure_sha256") != closure_sha256:
        raise RuntimeError("interrupted block manifest has different provenance")
    for stage in sorted(block_root.glob("block_*.building")):
        name = stage.name
        try:
            block = int(name[len("block_"):-len(".building")])
        except ValueError:
            _quarantine(stage, "unexpected-stage")
            continue
        target = block_root / f"block_{block:03d}"
        seal_path = stage / "block_seal.json"
        valid = False
        try:
            seal = json.loads(seal_path.read_text(encoding="utf-8"))
            valid = (block in expected and seal.get("plant") == "andes" and
                     seal.get("block") == block and seal.get("block_seed") == expected[block][0] and
                     seal.get("closure_sha256") == closure_sha256 and _stage_hashes_valid(stage, seal))
            if valid:
                x = np.load(stage / "pmu.npy", mmap_mode="r", allow_pickle=False)
                source = np.load(stage / "source_pmu.npy", mmap_mode="r", allow_pickle=False)
                rows = json.loads((stage / "design.json").read_text(encoding="utf-8"))
                valid = (x.shape == source.shape and x.shape[0] == len(rows) and
                         x.shape[1:] == (720, 8, 5) and np.isfinite(x).all() and
                         np.isin(x[..., 4], (0.0, 1.0)).all())
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            valid = False
        if not valid:
            _quarantine(stage, "incomplete-stage")
            continue
        if target.exists():
            existing = target / "block_seal.json"
            if existing.is_file() and _sha(existing) == _sha(seal_path):
                _quarantine(stage, "duplicate-stage")
                continue
            raise RuntimeError(f"sealed staging block conflicts with existing checkpoint: {target}")
        stage.replace(target)
        seal_hash = _sha(target / "block_seal.json")
        previous = manifest["blocks"].get(str(block))
        if previous is not None and previous != seal_hash:
            raise RuntimeError(f"recovered block conflicts with manifest entry: {block}")
        manifest["blocks"][str(block)] = seal_hash
    _atomic_json(manifest_path, manifest)

    final_stage = folder / ".final_building"
    if final_stage.exists():
        final_seal = final_stage / "data_seal.json"
        safe = False
        if final_seal.is_file():
            try:
                seal = json.loads(final_seal.read_text(encoding="utf-8"))
                safe = (seal.get("plant") == "andes" and seal.get("seed") == int(seed) and
                        seal.get("closure_sha256") == closure_sha256 and _stage_hashes_valid(final_stage, seal))
            except (OSError, ValueError, KeyError, json.JSONDecodeError):
                safe = False
        if not safe:
            _quarantine(final_stage, "staging", parent=block_root)


def _write_audit(directory: Path, runtime: Path, closure_sha256: str, seal: dict) -> dict:
    rows = json.loads((directory / "design.json").read_text(encoding="utf-8"))
    step_counts: dict[str, int] = {}
    receipts = []
    for index, row in enumerate(rows):
        audit = row.get("simulation_audit") or {}
        step = audit.get("integrator_step_s")
        if step is None:
            raise RuntimeError(f"record {index} lacks a reported integrator step")
        key = f"{float(step):.12g}"
        step_counts[key] = step_counts.get(key, 0) + 1
        receipts.append({"record": index, "block": row.get("block"), "arm": row.get("arm"),
                         "truth": row.get("truth", []), "tds_end_s": audit.get("tds_end_s"),
                         "integration_samples": audit.get("integration_samples"),
                         "integrator_step_s": float(step),
                         "faults_cleared": audit.get("faults_cleared"),
                         "branches_reconnected": audit.get("branches_reconnected"),
                         "load_restored": audit.get("load_restored")})
    runtime_receipt = runtime / "runtime_install.json"
    payload = {
        "schema": 1, "plant": "andes", "seed": int(seal["seed"]),
        "closure_sha256": closure_sha256, "runtime": str(runtime.resolve()),
        "runtime_receipt_sha256": _sha(runtime_receipt) if runtime_receipt.is_file() else None,
        "legacy_plant_source_sha256": _sha(runtime / "src" / "bayes_v2" / "plants.py"),
        "simulator_source_sha256": _sha(runtime / "src" / "andes_paired_torque_dec01.py"),
        "retry_solver_source_sha256": _sha(runtime / "src" / "bayes_v3" / "andes_solver.py"),
        "records": int(seal["records"]), "blocks": int(seal["blocks"]),
        "integrator_step_counts": step_counts,
        "retry_policy": {"steps_s": [1 / 128, 1 / 256, 1 / 512],
                         "same_event_seed_and_noise_seed": True, "redraw_on_failure": False,
                         "step_is_reported_per_record": True},
        "records_receipts": receipts,
        "data_sha256": seal["sha256"],
    }
    payload["audit_sha256"] = _canonical_hash(payload)
    audit_dir = directory.with_name(directory.name + "_audit")
    audit_dir.mkdir(parents=True, exist_ok=True)
    target = audit_dir / "generation_audit.json"
    if target.exists():
        previous = json.loads(target.read_text(encoding="utf-8"))
        if previous.get("audit_sha256") != payload["audit_sha256"]:
            raise FileExistsError(f"existing generation audit differs; preserving it: {target}")
    else:
        _atomic_json(target, payload)
    return payload


def generate(runtime: Path, directory: Path, seed: int, closure_sha256: str, workers: int) -> dict:
    """Generate/seal the 30-block ANDES panel using the frozen legacy design.

    ``runtime`` must be installed with ``reproducibility/bootstrap.py`` and
    ``directory`` must be an isolated target. The same top-level seed and closure
    hash resume prior validated blocks; failed records retain their exact design
    and random seeds. This function never opens labels or starts a model fit.
    """
    runtime = Path(runtime).expanduser().resolve()
    directory = Path(directory).expanduser().resolve()
    if not isinstance(seed, (int, np.integer)):
        raise TypeError("seed must be an integer")
    if len(closure_sha256) != 64 or any(ch not in "0123456789abcdef" for ch in closure_sha256.lower()):
        raise ValueError("closure_sha256 must be a 64-character hexadecimal digest")
    if not isinstance(workers, int) or workers < 1 or workers > 8:
        raise ValueError("workers must be an integer from 1 to 8")
    plants = _activate(runtime)
    closure = {"status": "frozen", "closure_sha256": closure_sha256}
    directory.mkdir(parents=True, exist_ok=True)
    os.environ["P07_BLIND_RUNTIME"] = str(runtime)
    _recover_interrupted_staging(plants, directory, int(seed), closure_sha256, blocks=30)
    original_simulator = plants.simulate_andes_record
    original_worker = plants._andes_record_task
    plants.simulate_andes_record = original_simulator
    plants._andes_record_task = _task_worker
    try:
        seal = plants._generate_andes_panel(int(seed), directory, closure, workers=workers, blocks=30)
    finally:
        plants.simulate_andes_record = original_simulator
        plants._andes_record_task = original_worker
    audit = _write_audit(directory, runtime, closure_sha256, seal)
    return {**seal, "generation_audit": audit}


def smoke_record(runtime: Path, output: Path, seed: int = 319732) -> dict:
    """Run a known, non-blind torque record to verify runtime wiring only."""
    runtime = Path(runtime).expanduser().resolve()
    output = Path(output).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    os.environ["P07_BLIND_RUNTIME"] = str(runtime)
    plants = _activate(runtime)
    import andes
    case = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    catalog = plants.andes_catalog(case)
    rng = np.random.default_rng(seed)
    plan = plants.draw_andes_block(catalog, rng, 0, reserved=True)
    truth = next(row for row in plan["physical"] if any(int(e["code"]) == 3 for e in row))
    condition = plan["operating_condition"]
    solver = importlib.import_module("bayes_v3.andes_solver").solve_record
    record, audit = solver((truth, condition, seed + 1, seed + 2))
    if record.shape != (720, 8, 5) or not np.isfinite(record).all():
        raise AssertionError("non-blind runtime smoke produced malformed PMU data")
    result = {"scope": "non-blind smoke only", "seed": seed, "truth": truth, "condition": condition,
              "record_shape": list(record.shape), "record_sha256": hashlib.sha256(record.tobytes()).hexdigest(),
              "audit": audit, "runtime": str(runtime),
              "legacy_plant_source_sha256": _sha(runtime / "src" / "bayes_v2" / "plants.py")}
    _atomic_json(output / "smoke_audit.json", result)
    return result
