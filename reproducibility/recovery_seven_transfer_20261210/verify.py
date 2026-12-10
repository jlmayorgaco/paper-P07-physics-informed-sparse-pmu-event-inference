"""Check the sealed seven-class transfer result, optionally repeating both blind readers."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cli import research_seven_transfer as study


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    design = study.verify()
    saved = study.base.read(study.DEST / "results.json")
    predictions = study.base.read(study.SEAL)
    manifest = study.base.read(study.INDEX)
    with zipfile.ZipFile(study.ZIP) as archive:
        for entry in manifest["records"]:
            if "failure" not in entry and sha256(archive.read(entry["id"] + ".npy")).hexdigest() != entry["sha256"]:
                raise ValueError("anonymous array differs from ledger")
    with TemporaryDirectory() as work:
        study.DEST = Path(work)
        study.grade(design)
        if study.base.read(study.DEST / "results.json") != saved:
            raise ValueError("scores differ from published results")
        if args.replay:
            study.SEAL = study.DEST / "predictions.json"
            study.predict(3)
            if study.base.read(study.SEAL) != predictions:
                raise ValueError("fresh anonymous predictions differ from published calls")
    print("Verified the archived arrays, seals and scores." if not args.replay else
          "Verified the archived arrays, seals, scores and both independent reader replays.")


if __name__ == "__main__":
    main()
