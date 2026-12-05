"""Apply the seven-class study's existing instrument model to paired ANDES parents."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap


def build(source, destination):
    bootstrap.activate()
    from bayes_v2.plants import _integrity_record
    snapshots = {}
    all_parents = {}
    for split_id, split in enumerate(("train", "cal")):
        folder = source / split
        raw = np.load(folder / "pmu.npy", mmap_mode="r")
        design = json.loads((folder / "design.json").read_text(encoding="utf-8"))
        target = destination / split
        if target.exists() and any(target.iterdir()):
            raise FileExistsError(f"Instrument views already present in {target}")
        frames, labels = [], []
        parents = set()
        for i, (record, row) in enumerate(zip(raw, design, strict=True)):
            # A distinct native integration is identified by its within-family
            # arm; all of its instrument views still share this parent ID.
            family = str(row["parent"])
            parent = f"rival-{split}:{family}:{row['arm']}"
            if parent in parents:
                raise ValueError(f"duplicate physical arm {parent}")
            parents.add(parent)
            truth = row["truth"]
            for event in truth:
                code, site = int(event["code"]), event["source"]
                if code in (1, 3, 4) and not str(site).startswith("BUS"):
                    raise ValueError(f"invalid bus site {event}")
                if code == 2 and not str(site).startswith("LINE"):
                    raise ValueError(f"invalid line site {event}")
            clean = dict(row, parent=parent, matched_family=family, physical_truth=truth)
            frames.append(record)
            labels.append(dict(clean, record_index=len(frames)-1))
            # Single-instrument classes start on wholly quiet physical parents.
            # The mixed view preserves the previous electrical event in truth.
            overlays = [5, 7] if not truth else ([6] if truth[-1]["code"] == 3 else [])
            for code in overlays:
                rng = np.random.default_rng(np.random.SeedSequence([984022, split_id, i, code]))
                channel = int(rng.integers(8))
                mechanical = [truth[-1]] if code == 6 else []
                obs, evt, metadata = _integrity_record(record, code, rng, channel, mechanical)
                events = [*truth[:-1], evt] if code == 6 else [evt]
                frames.append(obs)
                labels.append(dict(clean, record_index=len(frames)-1, arm=f"{row['arm']}_integrity{code}",
                                   truth=events, overlay=metadata))
        counts = {str(code): sum(e["code"] == code for r in labels for e in r["truth"]) for code in range(1,8)}
        if min(counts.values()) == 0 or not any(not r["truth"] for r in labels):
            raise ValueError("missing a family or a wholly quiet stream")
        all_parents[split] = {r["parent"] for r in design}
        target.mkdir(parents=True, exist_ok=True)
        np.save(target / "pmu.npy", np.stack(frames), allow_pickle=False)
        (target / "design.json").write_text(json.dumps(labels, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        snapshots[split] = dict(physical_integrations=len(design), views=len(frames),
            scheduled_by_class=counts, physical_parent_input_sha256=file_sha(folder/"pmu.npy"), pmu_sha256=file_sha(target/"pmu.npy"),
            truth_sha256=file_sha(target/"design.json"), parent_design_sha256=file_sha(folder/"design.json"))
    if all_parents["train"] & all_parents["cal"]:
        raise ValueError("matched family shared across training and held development")
    (destination/"receipt.json").write_text(json.dumps(snapshots, indent=2)+"\n", encoding="utf-8")


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT/"output/rival_study/v2")
    parser.add_argument("--output", type=Path, default=ROOT/"output/rival_study/seven")
    args = parser.parse_args()
    build(args.source, args.output)
