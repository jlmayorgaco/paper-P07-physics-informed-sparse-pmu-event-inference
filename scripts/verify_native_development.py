"""Recount conditional development checks; never promote them to blind scores."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT/"reproducibility/state_observer_development"


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify():
    manifest = json.loads((FOLDER/"manifest.json").read_text())
    for relative, expected in manifest["artifact_sha256"].items():
        if sha(FOLDER/relative) != expected:
            raise ValueError(f"changed development artifact: {relative}")
    for relative, expected in manifest["code_sha256"].items():
        if sha(ROOT/relative) != expected:
            raise ValueError(f"changed model source: {relative}; this is a new candidate")
    extended_folder = FOLDER/"extended_audit"
    extended = json.loads((extended_folder/"manifest.json").read_text())
    for relative, expected in extended["artifacts"].items():
        if sha(extended_folder/relative) != expected:
            raise ValueError(f"changed extended audit: {relative}")
    if sha(ROOT/"scripts/audit_native_state_tangent.py") != extended["audit_source_sha256"]:
        raise ValueError("state-tangent audit source differs from its receipt")
    torque = json.loads((FOLDER/"torque_tangent_current.json").read_text())
    if torque["native_source_sha256"] != manifest["code_sha256"]["models/native_state_model.py"]:
        raise ValueError("torque audit does not match the current native source")
    for j, item in enumerate(torque["residual_input_support"]):
        if item["measured_rows"] != [119+j] or item["values"] != [1.0]:
            raise ValueError("torque residual input support mismatch")
    expectations = {
        "pure_torque_full_onset": (3, "BUS31", 221, 276),
        "masked_torque_full_onset": (3, "BUS31", 221, 276),
        "recovery_full_onset": (3, "BUS34", 434, 496),
        "bias_full_onset_support": (7, "PMU39", 384, 417),
    }
    counts, parents = [], set()
    for name, (code, source, onset, end) in expectations.items():
        result = json.loads((FOLDER/(name+".json")).read_text())
        if result["status"] != "complete":
            raise ValueError(f"incomplete functional check {name}")
        for field, path in (("native_model_sha256", "models/native_state_model.py"),
                            ("tracker_sha256", "models/native_state_tracker.py"),
                            ("input_decoder_sha256", "models/native_input_decoder.py")):
            if result[field] != manifest["code_sha256"][path]:
                raise ValueError(f"functional check source differs: {name}, {path}")
        if not result["supplied_electrical_modes_and_onsets"] or result["supplied_torque"]:
            raise ValueError("unexpected assistance contract")
        parents.add(result["unique_parent"])
        alarms = result["conditional_input_declarations"]
        matches = [a for a in alarms if a["code"] == code and a["source"] == source
                   and abs(a["onset_est"]-onset) <= 3 and a["published"] >= onset]
        matched = min(matches, key=lambda a: a["published"]) if matches else None
        end_site = int(source.replace("BUS", "").replace("PMU", ""))
        exact_end = any(e["code"] == code and e["site"] == end_site
                        and abs(e["onset"]-onset) <= 3 and e["end"] == end
                        for e in result["conditional_input_ends"])
        counts.append(dict(name=name, correct_input=int(matched is not None),
                           extras=len(alarms)-int(matched is not None),
                           exact_end=int(exact_end),
                           publication_lag_reports=None if matched is None else matched["published"]-onset))
    return dict(scope="selected conditional input diagnostics, not autonomous seven-class results",
                views=len(counts), unique_parents=len(parents),
                correct_inputs=sum(c["correct_input"] for c in counts),
                extras=sum(c["extras"] for c in counts), exact_ends=sum(c["exact_end"] for c in counts),
                cases=counts, new_blind_seed_drawn=manifest["new_blind_seed_drawn"],
                eligible_for_final_reader_freeze=manifest["eligible_for_final_reader_freeze"],
                primary_results_unchanged=manifest["primary_results_unchanged"])


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2, allow_nan=False))
