"""Publish all arms with separate denominators and derive paper macros from sealed counts."""
import csv
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT,TABLE = ROOT/"reproducibility/trajectory_shift",ROOT/"tables/generated"
NAMES = {"path":"AF + trajectory","AF":"AF","seven":"AF + trajectory, seven angles"}
CLASSES = ["Fault","Line opening","Torque","Load","PMU loss","Mixed","Bias"]


def digest(file):
    return sha256((OUT/file).read_bytes()).hexdigest()


def pct(value):
    return f"{100*value:.2f}"


def report():
    results = json.loads((OUT/"results.json").read_text())
    audit = json.loads((OUT/"audit.json").read_text())
    assert digest("results.json")==audit["results"]
    assert digest("calls.json")==results["predictions"]==audit["predictions"]
    assert digest("events.csv")==audit["trace"]
    m,c = results["metrics"],results["challenge"]
    p = m["path"]
    gain = results["contrast"]
    values = dict(Exact=p["exact"],Base=m["AF"]["exact"],Extra=p["extra"],
                  Score=pct(p["f1_observed"]),Previous=pct(m["AF"]["f1_observed"]),
                  Delta=pct(gain["delta"]),Lower=pct(gain["lo"]),Upper=pct(gain["hi"]),
                  Alone=c["path"]["alone"]["exact"],Before=c["AF"]["alone"]["exact"],
                  Loss=c["path"]["loss39"]["exact"],Line=c["path"]["after_line"]["exact"],
                  Seven=c["seven"]["alone"]["exact"],Miss=p["missed"],
                  Family=p["wrong_class"],Site=p["wrong_asset"])
    macros = [r"\newcommand{\Traj"+k+"}{"+str(v)+"}" for k,v in values.items()]
    (TABLE/"trajectory_values.tex").write_text("\n".join(macros)+"\n",encoding="utf8")
    with (OUT/"classes.csv").open("w",encoding="utf8",newline="") as fp:
        writer = csv.writer(fp,lineterminator="\n")
        writer.writerow(["reader","class","n","matched","correct_class","exact","extra"])
        for k in NAMES:
            for j,family in enumerate(CLASSES,1):
                row = m[k]["by_class"][str(j)]
                writer.writerow([k,family]+[row[v] for v in ("n","hit","correct","exact","extra")])
    lines = [r"""\begin{table*}[t]
\centering\footnotesize
\setlength{\tabcolsep}{4pt}
\caption{New test of the trajectory scan. The main panel scores 504 events.
The paired panel counts complete diagnoses of the target pulse in each of
36 blocks per condition. Loss requires both the correct machine and PMU.
Reclosure requires the correct pulse after switching. Extra counts include
all unmatched calls in each panel. The seven-angle variant drops only the
additional current phase from the trajectory scan.}
\label{tab:trajectory}
\begin{tabular}{@{}lrrrrrrrrr@{}}\toprule
&\multicolumn{5}{c}{Seven classes, 468 records}&\multicolumn{4}{c}{Bus 39, 108 records}\\
\cmidrule(lr){2-6}\cmidrule(lr){7-10}
Rule & Match & Class & Exact & Extra & Joint F1 (\%) & Alone & Loss & Reclosure & Extra\\\midrule"""]
    for k,name in NAMES.items():
        cols = [m[k][v] for v in ("matched","correct_class","exact","extra")]
        cols.append(pct(m[k]["f1_observed"]))
        cols.extend(c[k][v]["exact"] for v in ("alone","loss39","after_line"))
        cols.append(sum(v["extra"] for v in c[k].values()))
        lines.append(name+" & "+" & ".join(map(str,cols))+r"\\")
    lines.append(r"\bottomrule\end{tabular}\end{table*}")
    (TABLE/"trajectory_results.tex").write_text("\n".join(lines)+"\n",encoding="utf8")
    print(values)


if __name__=="__main__":
    report()
