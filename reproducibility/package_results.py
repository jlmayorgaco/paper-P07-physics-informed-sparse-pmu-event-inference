"""Export a completed study and verify the independent metric recount."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from verify_results import verify


def export(run, destination):
    results = (run / "scores/results.json").read_bytes()
    summary = json.loads(results)
    members = {"design.json": (run / "blind/design.json").read_bytes()}
    for name in ("physics", "trees", "cnnf"):
        folder = run / "predictions" / name
        seal = json.loads((folder / "seal.json").read_text(encoding="utf8"))
        lines = []
        for i in range(555):
            filename = f"{i:04}.json"
            payload = (folder / filename).read_bytes()
            if hashlib.sha256(payload).hexdigest() != seal["files"][filename]:
                raise ValueError(f"Changed prediction: {name}/{filename}")
            lines.append(json.dumps(json.loads(payload), separators=(",", ":"), allow_nan=False).encode())
        members[name + ".jsonl"] = b"\n".join(lines) + b"\n"
        members[name + "-seal.json"] = (folder / "seal.json").read_bytes()
    for fname, subdir in (("freeze.json", ""), ("draw.json", ""), ("data_seal.json", "blind")):
        members[fname] = (run / subdir / fname).read_bytes()
    manifest = {"closure_sha256": summary["closure_sha256"], "panel_sha256": summary["panel_sha256"],
                "members": {k: hashlib.sha256(v).hexdigest() for k,v in members.items()}}
    members["manifest.json"] = json.dumps(manifest, sort_keys=True, indent=2).encode()
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / "clocked-alarms.zip"
    check = destination / "results.json"
    if output.exists() or check.exists():
        raise FileExistsError(f"Evidence destination already in use: {destination}")
    with ZipFile(output, "x") as z:
        for name, data in sorted(members.items()):
            info = ZipInfo(name, date_time=(1980,1,1,0,0,0))
            info.compress_type = ZIP_DEFLATED
            z.writestr(info, data)
    check.write_bytes(results)
    return verify(output, check)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(json.dumps(export(args.run, args.destination), indent=2))
