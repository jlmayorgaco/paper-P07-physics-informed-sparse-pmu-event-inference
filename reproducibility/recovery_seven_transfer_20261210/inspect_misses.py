"""Post-score audit of the torque candidates in the three named failure cases."""
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cli import research_seven_transfer as study
import numpy as np


def inspect(result, target, onset):
    windows = []
    for window in result["windows"]:
        rows = window["candidates"]
        ordered = sorted(range(len(rows)), key=lambda i: -rows[i]["log_weight"])
        null = next(r for r in rows if r["key"][0] == 0)
        winner = rows[window["winner"]]
        any_near = [r for r in rows if r["key"][0] != 0 and abs(r["onset"] - onset) <= 8]
        at_site = [i for i in ordered if rows[i]["key"] == [3, target, target]]
        candidates = [
            {"onset": rows[i]["onset"], "offset_from_truth": rows[i]["onset"] - onset,
             "rank_including_null": ordered.index(i) + 1,
             "log_odds_over_null": rows[i]["log_weight"] - null["log_weight"],
             "log_odds_over_winner": rows[i]["log_weight"] - winner["log_weight"]}
            for i in at_site
        ]
        windows.append({"anchor": window["anchor"], "candidate_count": len(rows),
                        "window_start": window["start"], "window_stop_exclusive": window["stop"],
                        "any_nonnormal_candidate_within_8": bool(any_near),
                        "any_target_candidate_within_8": any(abs(c["offset_from_truth"]) <= 8 for c in candidates),
                        "winner": {"asset": winner["key"], "onset": winner["onset"]},
                        "target_torque_candidates": candidates})
    return {"calls": result["calls"], "windows": windows}


def main():
    protocol = study.verify()
    sealed = study.base.read(study.SEAL)
    saved = {r["id"]: r["arms"] for r in sealed["records"]}
    relevant = [r for r in protocol["cases"]
                if r["family"] == "line_torque" or (r["family"] == "mixed" and r["block"] == 1)]
    study.init_reader()
    entries = []
    with zipfile.ZipFile(study.ZIP) as archive:
        for row in relevant:
            event = next(e for e in row["parent"]["physical"] if e["code"] == 3)
            reports = np.load(io.BytesIO(archive.read(row["id"] + ".npy")), allow_pickle=False)
            for arm, reader in study.readers.items():
                reconstructed, _ = reader.infer(reports)
                if reconstructed["calls"] != saved[row["id"]][arm]["calls"]:
                    raise ValueError("reconstructed calls differ from pre-score seal")
                audit = inspect(reconstructed, event["bus"], event["onset"])
                entries.append({"id": row["id"], "block": row["block"], "family": row["family"],
                                "torque_bus": event["bus"], "torque_command": event["onset"],
                                "reader": arm, **audit})
    import json
    print(json.dumps({"status": "post-score audit of two missed torques and one degraded mixed event",
                      "prediction_seal": study.base.digest(study.SEAL), "cases": entries},
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
