"""Render the manuscript table from the independently recounted blind results."""
import argparse
import json
from pathlib import Path

from verify_results import verify


def render(evidence):
    report_path = evidence / "results.json"
    verify(evidence / "clocked-alarms.zip", report_path)
    readers = json.loads(report_path.read_bytes())["readers"]
    rows = [r"\begin{tabular}{@{}lrrrrr@{}}\toprule",
            r"Reader & Det. & Family & Exact & Macro-F1 & Extras\\\midrule"]
    for key, name in (("physics", "Plant-matched"), ("trees", "ExtraTrees"), ("cnnf", "CNN-F pipeline")):
        result = readers[key]
        counts = result["counts"]
        if counts["events"] != 510:
            raise ValueError("Table denominator differs from the registered cohort")
        rows.append(f"{name} & {counts['detected']} & {counts['family']} & {counts['joint']} & "
                    f"{result['point_metrics']['macro_f1']:.3f} & {counts['extras']}" + r"\\")
    rows.append(r"\bottomrule\end{tabular}")
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=root / "reproducibility/andes7")
    parser.add_argument("--output", type=Path, default=root / "tables/generated/andes7_clocked_comparison.tex")
    args = parser.parse_args()
    table = render(args.evidence)
    args.output.write_text(table, encoding="utf8", newline="\n")
