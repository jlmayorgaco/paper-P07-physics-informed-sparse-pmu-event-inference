"""Build the dataset behind the paper and a separate paired timing diagnostic after grading."""
import csv
import json
from collections import Counter
from pathlib import Path
from hashlib import sha256
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"reproducibility/edge_shift"
METHODS = ("path","joint","average","endpoints")
NAMES = ("Stable prefix","Previous joint fit","Duration average","Two endpoints")


def read(file):
    return json.loads((OUT/file).read_text(encoding="utf8"))


def save(file,rows):
    with (OUT/file).open("w",encoding="utf8",newline="") as fp:
        writer = csv.DictWriter(fp,fieldnames=rows[0].keys(),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def report():
    audit,results = read("audit.json"),read("results.json")
    for k,name in (("trace","events.csv"),("results","results.json"),("predictions","calls.json")):
        assert audit[k]==sha256((OUT/name).read_bytes()).hexdigest()
    calls = read("calls.json")["calls"]
    with (OUT/"events.csv").open(encoding="utf8",newline="") as fp:
        events = list(csv.DictReader(fp))
    names = ("Fault","Line opening","Torque","Load","PMU loss","Mixed","Bias")
    save("classes.csv",[dict(method=k,family=name,**results["metrics"][k]["by_class"][str(i)])
        for k in METHODS for i,name in enumerate(names,1)])
    diagnostic = []
    for x in events:
        if x["method"]!="endpoints" or not (x["post"]=="1" or
                (x["family"]=="switch" and x["panel"]=="challenge")):
            continue
        p = x["panel"]
        i = int(x["row"])
        record = calls[p][i]
        log = record["trace"]
        trace = log[0] if len(log)==1 else dict(reason="no_line" if not log else "multiple_lines")
        diagnostic.append(dict(panel=p,row=i,block=x["block"],family=x["family"],truth=x["truth"],
               onset=x["onset"],end=x["end"],status=x["status"],site=x["site"],dt=x["dt"],de=x["de"],
               both=x["both"],alarm_count=len(record["endpoints"]),
               extras=sum(v["panel"]==p and v["row"]==i and v["method"]=="endpoints" for v in audit["extras"]),
               **{("fit_"+k):trace.get(k,"") for k in ("reason","origin","peak","support","site_mass",
                                                        "site","start","end","amplitude","fallback")}))
    assert len(diagnostic)==144
    save("diagnostics.csv",sorted(diagnostic,key=lambda r:(int(r["block"]),r["family"])))
    for family in ("line35","line36","line39","switch"):
        seq = [r for r in diagnostic if r["family"]==family]
        peaks = [r["fit_peak"] for r in seq if r["fit_peak"]!=""]
        print(family,Counter(r["fit_reason"] for r in seq),
              "peak range",np.round(np.percentile(peaks,[0,50,100]),2) if peaks else "-")
    # Separate the historical exact metric from the stricter criterion requiring both times.
    lines = [r"\begin{table}[t]",r"\centering\footnotesize",r"\setlength{\tabcolsep}{3pt}",
        r"\caption{Line 8--9 excluded. Exact requires onset, class and all assets.",
        r"The first panel scores 504 events. The second scores 36 generator 39 pulses.",
        r"Both adds the end requirement. Extra counts all unmatched calls in each panel.",
        r"The two earlier joint rules have a secondary duration fit given their decisions.}",
        r"\label{tab:edge-shift}",r"\begin{tabular}{@{}lrrrrr@{}}\toprule",
        r"&\multicolumn{2}{c}{Seven classes}&\multicolumn{3}{c}{Generator 39}\\",
        r"\cmidrule(lr){2-3}\cmidrule(lr){4-6}",
        r"Rule & Exact & Extra & Exact & Both & Extra\\\midrule"]
    for name,key in zip(NAMES,METHODS,strict=True):
        a = results["metrics"][key]
        b = results["challenge"][key]
        count = audit["summary"]["challenge"][key]["by_family"]["line39"]["both"]
        fields = (name,a["exact"],a["extra"],b["exact"],count if key!="path" else "--",b["extra"])
        lines.append(" & ".join(map(str,fields))+r"\\")
    lines.append(r"\bottomrule\end{tabular}\end{table}")
    (ROOT/"tables/generated/edge_results.tex").write_text("\n".join(lines)+"\n",
                                                          encoding="utf8",newline="\n")


if __name__=="__main__":
    report()
