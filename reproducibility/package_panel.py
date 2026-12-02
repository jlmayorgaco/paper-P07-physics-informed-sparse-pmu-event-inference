"""Package the simulated PMU measurements after all reader predictions are sealed."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def export(run, destination):
    score = json.loads((run / "scores/results.json").read_bytes())
    seal_path = run / "blind/data_seal.json"
    seal = json.loads(seal_path.read_bytes())
    if sha256(seal_path) != score["data_seal_sha256"]:
        raise ValueError("Panel seal differs from the scored cohort")
    members = {"data_seal.json": seal_path, "draw.json": run / "draw.json"}
    if sha256(members["draw.json"]) != score["draw_sha256"]:
        raise ValueError("Draw differs from the scored cohort")
    for name in ("pmu.npy", "design.json"):
        source = run / "blind" / name
        if sha256(source) != seal["sha256"][name]:
            raise ValueError(f"Data changed after simulation: {name}")
        members[name] = source
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "x") as archive:
        for name, path in sorted(members.items()):
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            with path.open("rb") as source, archive.open(entry, "w") as target:
                shutil.copyfileobj(source, target)
    return sha256(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(export(args.run, args.destination))
