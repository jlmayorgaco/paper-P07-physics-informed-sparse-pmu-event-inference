"""Create frozen M2/M3 robustness cohorts from a reviewed campaign.

This CLI only materializes measurement-observer variants from the same saved
physical source records, or re-simulates the same frozen design under one
parameter regime at a time. It never adapts readers or scores a cohort.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import time
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MEASUREMENT_VARIANTS = {
    "noise_0p1": {"name": "noise_0p1", "tve_rms": 0.001,
                   "angular_noise_rms_rad": 0.0, "correlation": 0.65, "filter_alpha": 1.0},
    "noise_1p0": {"name": "noise_1p0", "tve_rms": 0.01,
                   "angular_noise_rms_rad": 0.0, "correlation": 0.65, "filter_alpha": 1.0},
    "filter_only": {"name": "filter_only", "tve_rms": 0.0,
                    "angular_noise_rms_rad": 0.0, "correlation": 0.65, "filter_alpha": 0.65},
}

PARAMETER_VARIANTS = {
    "inertia_080": {"inertia_scale": 0.80},
    "inertia_120": {"inertia_scale": 1.20},
    "control_times_080": {"governor_exciter_time_scale": 0.80},
    "control_times_120": {"governor_exciter_time_scale": 1.20},
    "control_gains_080": {"governor_exciter_gain_scale": 0.80},
    "control_gains_120": {"governor_exciter_gain_scale": 1.20},
    "load_z030": {"zip_constant_impedance_fraction": 0.30},
}
NOMINAL_STRESS = {"inertia_scale": 1.0, "governor_exciter_time_scale": 1.0,
                 "governor_exciter_gain_scale": 1.0,
                 "zip_constant_impedance_fraction": 0.0}
PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
REPORTS = 720


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _sha(path: Path) -> str:
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _write_json_immutable(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        previous = json.loads(path.read_text(encoding="utf-8"))
        if previous != value:
            raise FileExistsError(f"conflicting immutable robustness evidence: {path}")
        return
    tmp = path.with_name(path.name + f".{os.getpid()}.partial")
    try:
        tmp.write_bytes(json.dumps(value, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n")
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _replace_json(path: Path, value: Any) -> None:
    """Atomically write an artifact in a private staging directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.partial")
    try:
        tmp.write_bytes(json.dumps(value, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _campaign_cli():
    path = ROOT / "cli/review_campaign.py"
    spec = importlib.util.spec_from_file_location("p07_review_campaign_cli", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load review campaign freeze verifier: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frozen_identity(run: Path) -> tuple[str, dict, dict]:
    run = Path(run).expanduser().resolve()
    campaign = _campaign_cli()
    freeze_sha = campaign.check_freeze(run)
    frozen = campaign.load(run / "freeze.json")
    source = frozen.get("material", {}).get("source", {})
    own_name = "cli/review_robustness.py"
    own_sha = _sha(Path(__file__).resolve())
    if source.get(own_name) != own_sha:
        raise ValueError("review_robustness.py is not covered by the existing freeze source hash")
    draw_path = run / "draw.json"
    if not draw_path.is_file():
        raise FileNotFoundError("evaluation draw.json must exist after freeze")
    draw = json.loads(draw_path.read_text(encoding="utf-8"))
    if draw.get("freeze") != freeze_sha:
        raise ValueError("evaluation draw does not reference this freeze")
    return freeze_sha, draw, {"freeze_sha256": freeze_sha, "draw_sha256": _sha(draw_path),
                              "robustness_cli_sha256": own_sha,
                              "campaign_cli_sha256": _sha(ROOT / "cli/review_campaign.py"),
                              "simulator_sha256": _sha(ROOT / "simulators/review_campaign.py")}


def _blind_inputs(run: Path) -> tuple[Path, Path, Path, dict, list[dict], int]:
    folder = run / "blind"
    config_path, manifest_path = folder / "campaign_config.json", folder / "manifest.json"
    source_path, design_path, full_path = folder / "source_pmu.npy", folder / "design.json", folder / "design_full.json"
    for path in (config_path, manifest_path, source_path, design_path, full_path):
        if not path.is_file():
            raise FileNotFoundError(f"complete blind source artifact required: {path}")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("records_failed") != 0 or manifest.get("failed_parents") != 0:
        raise ValueError("robustness cohorts require a complete, failure-free blind source")
    design = json.loads(design_path.read_text(encoding="utf-8"))
    full = json.loads(full_path.read_text(encoding="utf-8"))
    for path, key in ((source_path, "source_pmu_sha256"), (design_path, "design_sha256"),
                      (full_path, "full_design_sha256"), (folder / "pmu.npy", "pmu_sha256")):
        if _sha(path) != manifest.get(key):
            raise ValueError(f"blind source checksum mismatch: {path.name}")
    x = np.load(source_path, mmap_mode="r", allow_pickle=False)
    if x.shape != (len(design), REPORTS, len(PMUS), 5) or len(full) != len(design):
        raise ValueError("blind source arrays and design must align on the same records")
    if len(design) != 210:
        raise ValueError(f"expected the frozen 210-record blind source, found {len(design)}")
    if manifest.get("records_succeeded") != 210:
        raise ValueError("blind manifest does not report 210 successful source records")
    return source_path, design_path, full_path, config, full, int(config["blocks"])


def _draw_variant_seed(freeze_sha: str, draw_sha: str, variant_name: str) -> int:
    payload = f"p07-observer-v1\0{freeze_sha}\0{draw_sha}\0{variant_name}".encode()
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")


def _class_counts(rows: list[dict]) -> dict[str, int]:
    return {str(code): sum(1 for row in rows for event in row.get("truth", [])
                           if int(event["code"]) == code) for code in range(1, 8)}


def _observer_variant_manifest(folder: Path, *, variant: str, config: dict, seed: int,
                               evidence: dict, design_rows: list[dict]) -> dict:
    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.update({"schema": 1, "variant": variant, "split": "blind",
        "seed": int(seed), "observer_config": config, "records_planned": len(design_rows),
        "records_succeeded": len(design_rows), "records_failed": 0, "failed_parents": 0,
        "population": {"planned": len(design_rows), "succeeded": len(design_rows), "failed": 0,
                       "events_by_class": _class_counts(design_rows)},
        "source_pmu_file_sha256": evidence["blind_source_pmu_sha256"],
        "source_design_sha256": evidence["blind_design_sha256"],
        "source_campaign_uid": evidence["source_campaign_uid"],
        "freeze_sha256": evidence["freeze_sha256"], "robustness_evidence_sha256": evidence["evidence_sha256"],
        "scope": "post-measurement robustness cohort; no primary P/M compliance claim or scoring"})
    _replace_json(manifest_path, manifest)
    return manifest


def make_measurement_variants(run: Path, names: list[str]) -> dict:
    """Materialize measurement variants from the exact same 210 saved blind raws."""
    run = Path(run).expanduser().resolve()
    names = list(names)
    if not names or len(set(names)) != len(names):
        raise ValueError("provide one or more unique measurement variant names")
    unknown = set(names) - set(MEASUREMENT_VARIANTS)
    if unknown:
        raise ValueError(f"unknown measurement variants: {sorted(unknown)}")
    freeze_sha, draw, source_hashes = _frozen_identity(run)
    source_path, design_path, full_path, campaign_config, full_design, blocks = _blind_inputs(run)
    design = json.loads(design_path.read_text(encoding="utf-8"))
    draw_sha = source_hashes["draw_sha256"]
    seeds = {name: _draw_variant_seed(freeze_sha, draw_sha, name) for name in names}
    evidence_core = {"schema": 1, "kind": "measurement_variants", "freeze_sha256": freeze_sha,
        "draw_sha256": draw_sha, "source_campaign_uid": campaign_config.get("campaign_uid"),
        "source_records": 210, "source_blocks": blocks,
        "source_files": {"source_pmu.npy": _sha(source_path), "design.json": _sha(design_path),
                         "design_full.json": _sha(full_path), "campaign_config.json": _sha(run/"blind/campaign_config.json"),
                         "manifest.json": _sha(run/"blind/manifest.json")},
        "source_code": source_hashes,
        "variants": {name: {"config": MEASUREMENT_VARIANTS[name], "seed": seeds[name]} for name in names},
        "seed_derivation": "SHA256(freeze_sha256 || draw_file_sha256 || variant_name), first 64 bits; no outcomes used"}
    evidence_core["evidence_sha256"] = hashlib.sha256(_canonical(evidence_core)).hexdigest()
    evidence_path = run / "robustness/evidence/measurement_variants.json"
    _write_json_immutable(evidence_path, evidence_core)  # evidence precedes any variant array generation

    from simulators.review_campaign import render_observer_variants
    result = {}
    base = run / "robustness/measurement"
    for name in names:
        final = base / name
        expected_config = MEASUREMENT_VARIANTS[name]
        if final.is_dir():
            manifest = json.loads((final / "manifest.json").read_text(encoding="utf-8"))
            if (manifest.get("freeze_sha256") != freeze_sha or manifest.get("seed") != seeds[name]
                or manifest.get("observer_config") != expected_config or manifest.get("records_failed") != 0
                or _sha(final/"pmu.npy") != manifest.get("pmu_sha256")
                or _sha(final/"design.json") != manifest.get("design_sha256")):
                raise RuntimeError(f"existing measurement variant conflicts with frozen evidence: {final}")
            result[name] = manifest
            continue
        temp_root = base / f".{name}.building"
        if temp_root.exists():
            raise FileExistsError(f"incomplete measurement staging directory preserved: {temp_root}")
        render_observer_variants(source_path, design_path, {name: expected_config},
                                 output=temp_root, seed=seeds[name])
        staged = temp_root / name
        manifest = _observer_variant_manifest(staged, variant=name, config=expected_config,
                                              seed=seeds[name], evidence=evidence_core,
                                              design_rows=design)
        # The helper has already produced checksummed pmu/design files. Move only
        # the new derivative into its variant destination; source blind files stay intact.
        final.parent.mkdir(parents=True, exist_ok=True)
        staged.replace(final)
        temp_root.rmdir()
        result[name] = manifest
    return {"evidence": str(evidence_path), "variants": result}


def apply_parameter_regime(rows: list[dict], name: str) -> list[dict]:
    """Deep-copy a nominal plan and change only its per-row stress mapping."""
    if name not in PARAMETER_VARIANTS:
        raise ValueError(f"unknown parameter regime: {name}")
    result = copy.deepcopy(rows)
    override = PARAMETER_VARIANTS[name]
    for row in result:
        stress = row.get("stress")
        if stress != NOMINAL_STRESS:
            raise ValueError(f"source row is not nominal; refusing paired parameter variant: {row.get('parent')}")
        row["stress"] = {**NOMINAL_STRESS, **override}
    return result


def _assert_only_stress_changed(nominal: list[dict], variant: list[dict]) -> None:
    if len(nominal) != len(variant):
        raise AssertionError("parameter variant changed row count")
    for left, right in zip(nominal, variant):
        a, b = copy.deepcopy(left), copy.deepcopy(right)
        a.pop("stress", None); b.pop("stress", None)
        if a != b:
            raise AssertionError(f"paired parameter variant changed non-stress metadata: {left.get('parent')}")


def _save_npy_atomic(path: Path, arr: np.ndarray) -> None:
    tmp = path.with_name(path.name + f".{os.getpid()}.partial")
    try:
        with tmp.open("xb") as stream:
            np.save(stream, arr, allow_pickle=False)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def make_parameter_variant(runtime: Path, run: Path, name: str,
                            blocks: int | None = None) -> dict:
    """Simulate a parameter-only variant of the frozen nominal blind design.

    A requested ``blocks=6`` is the explicitly exploratory prefix; ``30`` is
    the normative cohort. ``None`` uses all blocks present in the nominal draw.
    A failed parent is cached and fails closed; no partial dataset is published.
    """
    if name not in PARAMETER_VARIANTS:
        raise ValueError(f"unknown parameter regime: {name}")
    run = Path(run).expanduser().resolve()
    runtime = Path(runtime).expanduser().resolve()
    freeze_sha, draw, source_hashes = _frozen_identity(run)
    source_path, source_design_path, full_path, campaign_config, source_full, source_blocks = _blind_inputs(run)
    if source_blocks != 30 or draw.get("blocks") != 30:
        raise ValueError("parameter robustness requires the frozen normative 30-block nominal blind source")
    if blocks is None:
        blocks = source_blocks
    if blocks not in (6, 30):
        raise ValueError("choose blocks=6 (exploratory prefix) or blocks=30 (normative cohort)")
    planned = [row for row in source_full if int(row["block"]) < blocks]
    if len(planned) != blocks * 7:
        raise ValueError("blind source design is not the expected seven-record compact7 schedule")
    variant_rows = apply_parameter_regime(planned, name)
    _assert_only_stress_changed(planned, variant_rows)
    input_hashes = {"source_pmu_sha256": _sha(source_path), "source_design_sha256": _sha(source_design_path),
                    "source_full_design_sha256": _sha(full_path),
                    "source_campaign_config_sha256": _sha(run/"blind/campaign_config.json"),
                    "source_manifest_sha256": _sha(run/"blind/manifest.json")}
    evidence = {"schema":1,"kind":"parameter_variant","variant":name,"override":PARAMETER_VARIANTS[name],
        "blocks":blocks,"scope":"exploratory_prefix" if blocks==6 else "normative_30_block",
        "freeze_sha256":freeze_sha,"draw_sha256":source_hashes["draw_sha256"],
        "source_campaign_uid":campaign_config.get("campaign_uid"),"source_hashes":input_hashes,
        "source_code":source_hashes,"planned_rows":len(planned),"planned_parents":len({r["parent"] for r in planned}),
        "design_full_sha256":hashlib.sha256(_canonical(variant_rows)).hexdigest(),
        "primary_score_claimed":False}
    evidence["evidence_sha256"] = hashlib.sha256(_canonical(evidence)).hexdigest()
    evidence_path = run / "robustness/evidence" / f"parameter_{name}_{blocks:02d}.json"
    _write_json_immutable(evidence_path, evidence)  # seal the exact paired plan before simulation

    final = run / "robustness/parameters" / name / f"blocks_{blocks:02d}"
    if final.is_dir():
        manifest = json.loads((final/"manifest.json").read_text(encoding="utf-8"))
        if (manifest.get("evidence_sha256") != evidence["evidence_sha256"] or
            _sha(final/"pmu.npy") != manifest.get("pmu_sha256") or
            _sha(final/"design.json") != manifest.get("design_sha256")):
            raise RuntimeError(f"existing parameter variant differs from its frozen evidence: {final}")
        return manifest
    stage = final.with_name(final.name + ".building")
    stage.mkdir(parents=True, exist_ok=True)
    stage_config = {"schema":1,"evidence_sha256":evidence["evidence_sha256"],
                    "campaign_uid":campaign_config.get("campaign_uid"),"variant":name,"blocks":blocks,
                    "observer_config":campaign_config.get("observer_config"),"stress_override":PARAMETER_VARIANTS[name]}
    config_path = stage / "variant_config.json"
    _write_json_immutable(config_path, stage_config)
    full_path_stage = stage / "design_full.json"
    _write_json_immutable(full_path_stage, variant_rows)

    from simulators import review_campaign as generator
    plants = generator._plants(runtime)
    groups: dict[str,list[int]] = {}
    for index,row in enumerate(variant_rows): groups.setdefault(row["parent"],[]).append(index)
    parent_order=list(groups)
    completed_records: list[list[np.ndarray] | None] = [None]*len(variant_rows)
    completed_sources: list[list[np.ndarray] | None] = [None]*len(variant_rows)
    successful_rows: list[dict | None] = [None]*len(variant_rows)
    audits={}
    base_seed=int(campaign_config["seed"])
    observer_config=campaign_config.get("observer_config")
    for parent_index,parent in enumerate(parent_order):
        indices=groups[parent]; parent_row=variant_rows[indices[0]]
        cache=stage/"parents"/f"parent_{parent_index:04d}.npz"
        receipt_path=stage/"parents"/f"parent_{parent_index:04d}.json"
        cache.parent.mkdir(parents=True,exist_ok=True)
        if cache.exists() != receipt_path.exists():
            raise RuntimeError(f"incomplete paired-parent checkpoint preserved: {cache}")
        if receipt_path.exists():
            receipt=json.loads(receipt_path.read_text(encoding="utf-8"))
            if receipt.get("parent")!=parent or receipt.get("evidence_sha256")!=evidence["evidence_sha256"]:
                raise RuntimeError(f"paired-parent checkpoint provenance mismatch: {parent}")
            if receipt.get("status")=="failed":
                raise RuntimeError(f"parameter cohort failed closed at cached parent {parent}: {receipt['failure']}")
            if _sha(cache)!=receipt.get("npz_sha256"):
                raise RuntimeError(f"paired-parent checksum mismatch: {cache}")
            with np.load(cache,allow_pickle=False) as saved:
                raw,observed=saved["source"],saved["observed"]
            audit,observer_audit=receipt["simulation_audit"],receipt["observer_audit"]
        else:
            started=time.perf_counter()
            try:
                raw,audit=generator._simulate_one(plants,parent_row,stress=True)
                rng=np.random.default_rng(np.random.SeedSequence([base_seed,int(parent_row["block"]),parent_index,778]))
                observed,observer_audit=generator._observer_from_config(raw,rng,observer_config)
                tmp=cache.with_name(cache.name+".partial")
                with tmp.open("xb") as stream: np.savez(stream,source=raw,observed=observed)
                os.replace(tmp,cache)
                _write_json_immutable(receipt_path,{"status":"complete","parent":parent,
                    "evidence_sha256":evidence["evidence_sha256"],"seed":parent_row["seed"],
                    "noise_seed":parent_row["noise_seed"],"elapsed_seconds":time.perf_counter()-started,
                    "npz_sha256":_sha(cache),"simulation_audit":audit,"observer_audit":observer_audit})
            except Exception as exc:
                failure={"parent":parent,"error_type":type(exc).__name__,"error":str(exc),
                         "elapsed_seconds":time.perf_counter()-started,
                         "retry_attempts":getattr(exc,"retry_attempts",[]),"design_rows":[variant_rows[i] for i in indices]}
                _write_json_immutable(receipt_path,{"status":"failed","parent":parent,
                    "evidence_sha256":evidence["evidence_sha256"],"seed":parent_row["seed"],
                    "noise_seed":parent_row["noise_seed"],"failure":failure})
                raise RuntimeError(f"parameter variant fails closed; parent receipt preserved at {receipt_path}") from exc
        audits[parent]={"simulation_audit":audit,"observer_audit":observer_audit}
        for index in indices:
            row=variant_rows[index]
            record=observed if row["arm"] in ("physical","quiet") else generator._apply_overlay(observed,row["overlay"])
            completed_records[index]=record
            completed_sources[index]=raw
            successful_rows[index]=row
    if any(x is None for x in completed_records+completed_sources+successful_rows):
        raise RuntimeError("paired parameter cohort is incomplete; no output dataset published")
    pmu=np.stack(completed_records).astype(np.float32)
    source=np.stack(completed_sources).astype(np.float32)
    design=successful_rows
    _save_npy_atomic(stage/"pmu.npy",pmu)
    _save_npy_atomic(stage/"source_pmu.npy",source)
    _write_json_immutable(stage/"design.json",design)
    _write_json_immutable(stage/"simulation_audits.json",audits)
    manifest={"schema":1,"split":"blind","variant":name,"campaign_uid":campaign_config.get("campaign_uid"),
        "evidence_sha256":evidence["evidence_sha256"],"freeze_sha256":freeze_sha,"draw_sha256":source_hashes["draw_sha256"],
        "records_planned":len(variant_rows),"records_succeeded":len(pmu),"records_failed":0,"failed_parents":0,
        "blocks":blocks,"population":{"planned":len(variant_rows),"succeeded":len(pmu),"failed":0,
          "events_by_class":_class_counts(design)},"observer_config":observer_config,
        "stress_override":PARAMETER_VARIANTS[name],"primary_score_claimed":False,
        "design_sha256":_sha(stage/"design.json"),"full_design_sha256":_sha(full_path_stage),
        "pmu_sha256":_sha(stage/"pmu.npy"),"source_pmu_sha256":_sha(stage/"source_pmu.npy"),
        "status":"complete; paired nominal event/noise seeds; one physical parameter factor only"}
    _write_json_immutable(stage/"manifest.json",manifest)
    final.parent.mkdir(parents=True,exist_ok=True)
    stage.replace(final)
    return manifest


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    measurement=sub.add_parser("measurement",help="render observers from saved blind physical sources")
    measurement.add_argument("--run-dir",type=Path,required=True)
    measurement.add_argument("--variants",nargs="+",choices=tuple(MEASUREMENT_VARIANTS),required=True)
    parameter=sub.add_parser("parameter",help="simulate a single-factor paired physical regime")
    parameter.add_argument("--run-dir",type=Path,required=True)
    parameter.add_argument("--runtime",type=Path,required=True)
    parameter.add_argument("--variant",choices=tuple(PARAMETER_VARIANTS),required=True)
    parameter.add_argument("--blocks",type=int,choices=(6,30),default=None)
    args=parser.parse_args()
    if args.command=="measurement": result=make_measurement_variants(args.run_dir,args.variants)
    else: result=make_parameter_variant(args.runtime,args.run_dir,args.variant,args.blocks)
    print(json.dumps(result,indent=2,sort_keys=True),flush=True)


if __name__=="__main__":
    main()
