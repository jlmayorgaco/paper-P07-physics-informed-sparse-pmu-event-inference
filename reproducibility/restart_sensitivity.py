"""Check preserved alarms and score the four interrupted streams as late."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from verify_results import recount, verify


def evaluate(evidence):
    archive = evidence / "clocked-alarms.zip"
    points = verify(archive, evidence / "results.json")
    restart = json.loads((evidence / "replay_restart.json").read_bytes())
    with ZipFile(archive) as z:
        seal = json.loads(z.read("physics-seal.json"))
        rows = [json.loads(line) for line in z.read("physics.jsonl").splitlines()]
        truth = json.loads(z.read("design.json"))
    for name, checksum in restart["preserved_rows_sha256"].items():
        if seal["files"][name] != checksum:
            raise ValueError(f"Completed row changed after worker restart: {name}")
    ids = restart["first_unfinished_record_by_lane"]
    scheduled = sum(len(truth[i]["truth"]) for i in ids)
    for i in ids:
        for alarm in rows[i]["alarms"]:
            alarm["publish_call_end_seconds"] = float("inf")
    late, _matrix = recount(truth, rows)
    return {"possibly_interrupted_ids": ids, "scheduled_events_on_these_streams": scheduled,
            "verified_pre_restart_rows": len(restart["preserved_rows_sha256"]),
            "observed_physics": points["physics"], "all_recorded_alarms_on_four_streams_treated_as_late": late}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=Path(__file__).resolve().parent / "andes7")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.evidence), indent=2))
