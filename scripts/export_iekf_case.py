"""Export static equipment data and PMU calibration. No simulation or trajectory inputs."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import openpyxl


def export(workbook, calibration, destination):
    book = openpyxl.load_workbook(workbook, read_only=True, data_only=True)
    fields = {
        "Bus": "idx Vn v0 a0", "Line": "bus1 bus2 Sn r x b g b1 g1 b2 g2 tap phi",
        "Shunt": "bus Sn g b", "PQ": "bus p0 q0", "PV": "bus p0 v0",
        "Slack": "bus v0 a0", "GENROU": "idx bus Sn M D ra xd1 xd2 Td20",
        "TGOV1N": "syn R T3",
    }
    case = {"workbook_sha256": hashlib.sha256(workbook.read_bytes()).hexdigest()}
    for table, columns in fields.items():
        values = iter(book[table].values)
        header = next(values)
        rows = (dict(zip(header, row)) for row in values)
        case[table] = [{k: row[k] for k in columns.split()} for row in rows if row["u"]]
    book.close()
    with (calibration / "terminal_mapping.csv").open() as stream:
        case["pmu"] = [{k: float(row[k]) for k in
                        ("pmu_bus", "src", "dst", "terminal", "polarity", "gain", "bias_deg")}
                       for row in csv.DictReader(stream)]
    noise = json.loads((calibration / "stochastic_model.json").read_text())
    case["ampere_offset"] = noise["families"]["current_magnitude"]["normalization_center"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("workbook", "calibration", "destination"):
        parser.add_argument(name, type=Path)
    export(**vars(parser.parse_args()))
