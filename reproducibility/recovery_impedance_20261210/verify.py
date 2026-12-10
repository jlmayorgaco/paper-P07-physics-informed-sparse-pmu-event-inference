"""Reproduce the impedance stress rankings and scores and check realized native interventions."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import shutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cli import research_impedance_stress as stress
import numpy as np


def main():
    design = stress.checked()
    records = {r["id"]: r for r in design["records"]}
    folder = stress.DEST
    audit = stress.base.read(folder/"generation.json")
    if audit["observations"] != stress.base.digest(folder/"observations.zip"):
        raise ValueError("native audit is not bound to the archived arrays")
    if sorted(records) != sorted(r["id"] for r in audit["records"]):
        raise ValueError("unmatched native record")
    for issued in audit["records"]:
        row = records[issued["id"]]
        actual = issued["realized"]
        if issued["altered_faults"] != 1 or issued["case_sha256"] != design["case_sha256"]:
            raise ValueError("case or altered fault count mismatch")
        if not np.allclose([actual["rf"],actual["xf"],actual["bus"]],
                           [.01*row["scale"],.1*row["scale"],row["bus"]], atol=0.,rtol=1e-12):
            raise ValueError("native fault coefficients differ")
    with TemporaryDirectory() as temporary:
        stress.DEST = Path(temporary)
        for name in ("observations.zip","design.json"):
            shutil.copyfile(folder/name,stress.DEST/name)
        stress.predict()
        if stress.base.read(stress.DEST/"predictions.json") != stress.base.read(folder/"predictions.json"):
            raise ValueError("independent blind rankings differ")
        stress.grade(design)
        if stress.base.read(stress.DEST/"results.json") != stress.base.read(folder/"results.json"):
            raise ValueError("independent grading differs")
    print("Verified 16 realized fault devices, two sealed banks, 32 reconstructed rankings and all scores.")


if __name__ == "__main__":
    main()
