"""Derive the table and counts from the independent tally and prediction seal."""
import csv
import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"reproducibility/prefix_shift"
TABLE = ROOT/"tables/generated"
LABELS = dict(prefix="Prefix recovery",scaled="Previous P07",trees="ExtraTrees",
              trees_plus="ExtraTrees+",gnn="GNN",multiscale="Multiscale GNN",
              cut_only="New cutoff only",original_cut="Previous cutoff",pooled="Always active",
              shared="Previous location",trees_location="Trees, new location",temporal="Transformer")
FAMILIES = ("Fault","Line","Torque","Load","Loss","Mixed","Bias")


def read(k):
    return json.loads((OUT/k).read_text(encoding="utf8"))


def digest(k):
    return sha256((OUT/k).read_bytes()).hexdigest()


def load():
    r,a,s = map(read,["results.json","audit.json","protocol.json"])
    assert a["results"]==digest("results.json")
    assert r["predictions"]==digest("calls.json")
    assert read("calls.json")["seal"]==digest("seal.json")
    assert read("seal.json")["lock"]==digest("protocol.json")
    assert set(r["metrics"])==set(LABELS)
    return r,a,s


def pct(v):
    return f'{v*100:.2f}'


def table(r,s):
    m = r["metrics"]
    result = [r"\begin{table*}[t]\centering\footnotesize\setlength{\tabcolsep}{4.2pt}",
        r"\caption{New plant draw with \PreN{} scheduled events under simultaneous changes. "
        r"The first six rows give the proposed reader and five primary controls. "
        r"Match counts onsets within eight reports. Class additionally requires the correct type. "
        r"Exact requires all assets. The bus columns count exact diagnoses out of \PreSiteN{} each. "
        r"The difference is prefix recovery minus the control in joint F1 points, with "
        r"paired 99\% bootstrap intervals. Remaining rows are descriptive.}",
        r"\label{tab:prefix-results}",
        r"\begin{tabular}{@{}lrrrrrrrrl@{}}\toprule",
        r"Reader & Match & Class & Exact & Extra & Bus 35 & Bus 36 & Macro-F1 (\%) & Joint F1 (\%) & Difference (pp)\\\midrule"]
    for key,label in LABELS.items():
        if key=="cut_only":
            result.append(r"\midrule")
        a = m[key]
        delta = "---"
        if key in s["primary"]:
            d = r["contrasts"][key]
            delta = "$"+pct(d["delta"])+r"\ ["+pct(d["lo"])+","+pct(d["hi"])+"]$"
        line = [label,a["matched"],a["correct_class"],a["exact"],a["extra"],a["sites"]["35"][3],
                a["sites"]["36"][3],pct(a["macro_class_f1"]),pct(a["f1_observed"]),delta]
        result.append(" & ".join(map(str,line))+r"\\")
    result.append(r"\bottomrule\end{tabular}\end{table*}")
    (TABLE/"prefix_results.tex").write_text("\n".join(result)+"\n",encoding="utf8")


def macro(r,a,s):
    m = r["metrics"]
    p = m["prefix"]
    vals = dict(N=p["scheduled"],Blocks=s["blocks"],SiteN=p["sites"]["35"][0],Windows=s["training"]["windows"],
                Miss=p["missed"],Wrong=p["wrong_asset"],Quiet=p["quiet_with_alarm"],
                Hit=p["matched"],Class=p["correct_class"],SiteA=p["sites"]["35"][3],
                SiteB=p["sites"]["36"][3],Slack=p["sites"]["39"][3],SlackN=p["sites"]["39"][0],
                Lost=a["changes"]["scaled"]["lost"],Gained=a["changes"]["scaled"]["gained"])
    tags = ["Main","Old","Forest","Plus","Gnn","Multi","Cut","Orig","Pool","Shared","Loc","Time"]
    for k,name in zip(LABELS,tags,strict=True):
        v = m[k]
        vals[name] = pct(v["f1_observed"])
        vals[name+"Exact"] = v["exact"]
        vals[name+"Extra"] = v["extra"]
        vals[name+"Line"] = sum(v["contexts"]["line"+j][3] for j in ("35","36"))
        if k!="prefix":
            for key,tag in (("lo","Lo"),("hi","Hi"),("delta","Delta")):
                vals[name+tag] = pct(r["contrasts"][k][key])
    for i,tag in enumerate(FAMILIES,1):
        v = p["by_class"][str(i)]
        vals[tag] = v["exact"]
        vals[tag+"N"] = v["n"]
    for line,tag in (("LINE21-22","Near"),("LINE7-8","Far")):
        e = a["prediction_error"][line]
        vals[tag+"Active"] = e["active"]
        for method,label in (("nominal","Nom"),("prefix","New"),("pooled","Pool")):
            vals[tag+label] = f'{e["median"][method]:.2f}'
    vals.update(NearCorrect=a["post_switch"]["prefix"]["LINE21-22 exact"],
                NearOld=a["post_switch"]["scaled"]["LINE21-22 exact"],
                NearMiss=a["post_switch"]["prefix"]["LINE21-22 miss"],
                Neighbor=sum(a["locations"]["prefix"][k] for k in ("BUS35 to 36","BUS36 to 35")),
                PoolWrong=m["pooled"]["wrong_asset"],PoolClass=m["pooled"]["correct_class"],
                PoolNeighbor=sum(a["locations"]["pooled"][k] for k in ("BUS35 to 36","BUS36 to 35")),
                PoolMixed=m["pooled"]["by_class"]["6"]["correct"],
                MainMixed=p["by_class"]["6"]["correct"])
    (TABLE/"prefix_values.tex").write_text("".join("\\newcommand{\\Pre"+k+"}{"+str(v)+"}\n"
        for k,v in vals.items()),encoding="utf8")


def sheet(r):
    with (OUT/"classes.csv").open("w",encoding="utf8",newline="") as f:
        w = csv.writer(f,lineterminator="\n")
        w.writerow(["reader","class","scheduled","time_match","class_match","exact","unmatched","recall"])
        for k in LABELS:
            for j,c in enumerate(FAMILIES,1):
                v = r["metrics"][k]["by_class"][str(j)]
                w.writerow([k,c,v["n"],v["hit"],v["correct"],v["exact"],v["extra"],round(v["exact"]/v["n"],6)])


if __name__=="__main__":
    r,a,s = load()
    table(r,s)
    macro(r,a,s)
    sheet(r)
