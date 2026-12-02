"""Rebuild the common ANDES fitting and calibration sets from archived development parents."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np


def save_json(path, data):
    # The historical development manifests used Windows line endings.
    path.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8", newline="\r\n")


def prepare_packaged(destination, runtime):
    archive = Path(__file__).with_name("andes-development-parents.zip")
    expected = "8e1c444c770fa903c428a5e67143ece0d3dc471cf0a766569f84ea4878706d4a"
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise ValueError("Unexpected development parent archive")
    with TemporaryDirectory() as scratch, ZipFile(archive) as data:
        data.extractall(scratch)
        prepare(Path(scratch), destination, runtime)


def prepare(root, destination, runtime):
    sys.path.insert(0, str(runtime / "src"))
    from bayes_v2.plants import _integrity_record

    sequence = root / "bayes_v3/development/sequence"
    shunts = root / "bayes_v2/development/shunt_transfer"
    inputs = [sequence / f for f in ("design.json", "pmu.npy")]
    inputs += [shunts / f for f in ("design.json", "pmu.npy", "quiet_controls.npy")]
    sequence_info = json.loads(inputs[0].read_text())
    sequence_data = np.load(inputs[1], allow_pickle=False)
    shunt_info = json.loads(inputs[2].read_text())
    shunt_data = np.load(inputs[3], allow_pickle=False)
    quiet = np.load(inputs[4], allow_pickle=False)
    conditions = list(dict.fromkeys(json.dumps(r["condition"], sort_keys=True) for r in sequence_info))
    if len(conditions) != 2 or len(quiet) != 2:
        raise ValueError("Expected two archived operating conditions in each development study")
    rng = np.random.default_rng(419037)
    for group, name in enumerate(("train", "cal")):
        parent_rows = []
        for i, (x, row) in enumerate(zip(sequence_data, sequence_info, strict=True)):
            if json.dumps(row["condition"], sort_keys=True) == conditions[group]:
                parent_rows.append((f"sequence-{i}", x, row["truth"], row["condition"]))
        for i, (x, row) in enumerate(zip(shunt_data, shunt_info, strict=True)):
            if row["operating_point"] == group:
                parent_rows.append((f"shunt-{i}", x, row["truth"], row["condition"]))
        condition = next(row["condition"] for row in shunt_info if row["operating_point"] == group)
        parent_rows.append((f"quiet-{group}", quiet[group], [], condition))
        views, design = [], []
        for parent, x, events, condition in parent_rows:
            def append(data, truth, observation):
                views.append(data)
                design.append(dict(block=group, parent=parent, operating_condition=condition,
                                   truth=truth, observation=observation))
            append(x, events, "as recorded")
            if not events:
                for pmu in range(8):
                    for code in (5, 7):
                        data, event, _ = _integrity_record(x, code, rng, pmu)
                        append(data, [event], "instrument overlay on quiet parent")
            for i, torque in enumerate(events):
                if torque["code"] != 3:
                    continue
                for pmu in range(8):
                    data, mixed, _ = _integrity_record(x, 6, rng, pmu, [torque])
                    append(data, [*events[:i], mixed, *events[i + 1:]], "instrument overlay on torque parent")
        folder = destination / name
        folder.mkdir(parents=True, exist_ok=True)
        np.save(folder / "pmu.npy", np.stack(views), allow_pickle=False)
        save_json(folder / "design.json", design)
        print(name, len(parent_rows), "parents", len(design), "views", flush=True)
    save_json(destination / "provenance.json", {
        "source_files": {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
        "split": "Split the two operating conditions in each source before creating any views; all descendants of each source stay together.",
        "instrument_seed": 419037,
        "scope": "Archived nonreserved sequence and shunt development cohorts of the frozen physical reader; only instrument overlays are generated."
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.archive_root.resolve(), args.output.resolve(), args.runtime.resolve())
