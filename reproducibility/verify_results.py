"""Recount the released blind study from clocked alarms and scheduled events."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile


def recount(truth, rows):
    matrix = [[0] * 8 for _ in range(8)]
    exact = matched = correct = events = extras = 0
    for record_id, (condition, row) in enumerate(zip(truth, rows, strict=True)):
        if row["record"] != record_id:
            raise ValueError("Unexpected record order")
        alarms = row["alarms"]
        unused = set(range(len(alarms)))
        for event in sorted(condition["truth"], key=lambda e: (e["onset"], e["code"])):
            events += 1
            start = event["onset"]
            eligible = []
            for i in unused:
                alarm = alarms[i]
                det, delivery = alarm["detected"], alarm["publish_call_end_seconds"]
                if start <= det <= start + 45 and det / 30 <= delivery <= start / 30 + 1.5:
                    eligible.append((det, delivery, i))
            code = event["code"]
            if not eligible:
                matrix[code][0] += 1
                continue
            i = min(eligible)[2]
            unused.remove(i)
            alarm = alarms[i]
            matched += 1
            matrix[code][alarm["code"]] += 1
            if alarm["code"] == code:
                correct += 1
                if event["source"] == alarm["source"] and (code != 6 or event["pmu"] == alarm.get("pmu")):
                    exact += 1
        extras += len(unused)
        for i in unused:
            matrix[0][alarms[i]["code"]] += 1
    f1 = []
    for c in range(1, 8):
        denom = sum(matrix[c]) + sum(r[c] for r in matrix)
        f1.append(2 * matrix[c][c] / denom if denom else 0.)
    return {"detection": matched/events, "family": correct/events, "joint": exact/events,
            "macro_f1": sum(f1)/7, "extras": extras}, matrix


def verify(archive, published):
    report = json.loads(Path(published).read_text(encoding="utf8"))
    with ZipFile(archive) as z:
        manifest = json.loads(z.read("manifest.json"))
        for file, digest in manifest["members"].items():
            if hashlib.sha256(z.read(file)).hexdigest() != digest:
                raise ValueError(f"Evidence checksum mismatch: {file}")
        if manifest["closure_sha256"] != report["closure_sha256"] or manifest["panel_sha256"] != report["panel_sha256"]:
            raise ValueError("Release and results refer to different experiments")
        truth = json.loads(z.read("design.json"))
        if len(truth) != 555 or sum(len(r["truth"]) for r in truth) != 510:
            raise ValueError("Unexpected exposure")
        points = {}
        for method in ("physics", "trees", "cnnf"):
            rows = [json.loads(v) for v in z.read(f"{method}.jsonl").splitlines()]
            metrics, confusion = recount(truth, rows)
            expected = report["readers"][method]
            if confusion != expected["confusion"] or any(abs(v - expected["point_metrics"][k]) > 1e-12
                                                         for k, v in metrics.items()):
                raise ValueError(f"Recount differs from published results for {method}")
            points[method] = metrics
        return points


if __name__ == "__main__":
    base = Path(__file__).resolve().parent / "andes7"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=base / "clocked-alarms.zip")
    parser.add_argument("--results", type=Path, default=base / "results.json")
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.results), indent=2))
