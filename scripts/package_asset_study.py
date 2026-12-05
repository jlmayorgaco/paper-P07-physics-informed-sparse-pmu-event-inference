"""Collect the sealed FIFO replay and the inputs to the source-ranking checks."""
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.asset_replay import sha, verify_bundle


def main():
    work = ROOT / "output/asset_decision"
    replay = work / "replay/verified_bundle.zip"
    verify_bundle(replay)
    inputs = [
        ROOT / "output/rival_study/fit_freeze.json",
        ROOT / "output/rival_study/estimation/split.json",
        work / "historical_recount.json",
        work / "replay/verified_bundle.receipt.json",
        work / "source_evidence_timing.pdf",
        work / "source_evidence_timing.png",
    ]
    for folder in ("output/rival_study/estimation/calibration", "output/rival_study/seven/cal",
                   "output/review_campaign_20261203_changepoint/development_balanced/cal"):
        inputs.extend(ROOT / folder / file for file in ("design.json", "pmu.npy"))
    inputs.extend(sorted((ROOT / "reproducibility/asset_decision").rglob("*.json")))
    # The release receipt includes the final ZIP digest and lives outside that ZIP.
    inputs = [p for p in inputs if p.name != "release.json"]
    target = work / "asset-decisions.zip"
    with ZipFile(replay) as original, ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=2) as archive:
        hashes = json.loads(original.read("bundle/HASHES.json"))
        for name in sorted(hashes):
            archive.writestr(name, original.read(name))
        for path in inputs:
            name = path.relative_to(ROOT).as_posix()
            digest = sha(path)
            if name in hashes:
                if hashes[name] != digest:
                    raise ValueError(f"Two versions of {name}")
                continue
            archive.write(path, name)
            hashes[name] = digest
        archive.writestr("bundle/HASHES.json", json.dumps(hashes, indent=2, sort_keys=True) + "\n")
    print(json.dumps(verify_bundle(target)))


if __name__ == "__main__":
    main()
