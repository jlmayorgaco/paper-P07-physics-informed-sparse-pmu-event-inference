"""Generate the article's crossed comparison and per-class ledger from the sealed trial."""
from pathlib import Path
import csv
import json
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"reproducibility/split_shift"
TABLE = ROOT/"tables/generated"
CELLS = ("AF","AA","FF","FA")
LABELS = dict(AF="AF",AA="AA",FF="FF",FA="FA",scaled="Earlier P07",
              trees="ExtraTrees",trees_plus="ExtraTrees+",gnn="GNN",
              multiscale="Multiscale GNN",temporal="Transformer")
FAMILIES = ["Fault","Line","Torque","Load","Loss","Mixed","Bias"]


def read(name):
    return json.loads((OUT/name).read_text(encoding="utf8"))


def digest(name):
    return sha256((OUT/name).read_bytes()).hexdigest()


def load():
    r,a,s = map(read,("results.json","audit.json","protocol.json"))
    assert a["results"]==digest("results.json") and a["trace"]==digest("events.csv")
    assert r["predictions"]==digest("calls.json")
    assert read("calls.json")["seal"]==digest("seal.json")
    assert read("seal.json")["lock"]==digest("protocol.json")
    assert set(s["arms"])==set(r["metrics"])
    for u,v in (("AA","AF"),("FA","FF")):
        x,y = [r["metrics"][k] for k in (u,v)]
        for k in ("matched","calls","correct_class","extra","confusion"):
            assert x[k]==y[k]
    return r,a,s


def pct(f):
    return f"{100*f:.2f}"


def swaps(a,k):
    c = a["confusion"][k]
    return sum(c.get(p,0) for p in ("BUS35 to BUS36","BUS36 to BUS35"))


def table(r,a):
    m = r["metrics"]
    out = [r"\begin{table*}[t]\centering\footnotesize\setlength{\tabcolsep}{4.1pt}",
        r"\caption{Independent covariance comparison, \SplitN{} events. The first letter controls "
        r"detection and the second controls location. A selects a covariance from the prefix. "
        r"F uses the recovery covariance throughout. Swaps count interchanges between buses 35 and 36. "
        r"Brackets give 97.5\% paired intervals for AF minus the indicated reader in joint F1 points. "
        r"Below the rule, the last column gives joint F1 after applying the F localizer to the same learned proposals.}",
        r"\label{tab:split-shift}",
        r"\begin{tabular}{@{}lrrrrrrrrl@{}}\toprule",
        r"Reader & Match & Class & Exact & Extra & Swaps & Bus 35 & Bus 36 & Joint F1 (\%) & AF gain (pp)\\\midrule"]
    for k,label in LABELS.items():
        v = m[k]
        last = "---"
        if k in ("AA","FF"):
            c = r["contrasts"][k]
            last = "$"+pct(c["delta"])+r"\,["+pct(c["lo"])+","+pct(c["hi"])+"]$"
        if k=="scaled":
            out.append(r"\midrule\multicolumn{9}{l}{Secondary controls, original location rule} & With F (\%)\\")
        if k+"_F" in m:
            last = pct(m[k+"_F"]["f1_observed"])
        row = [label,v["matched"],v["correct_class"],v["exact"],v["extra"],swaps(a,k),
               v["sites"]["35"][3],v["sites"]["36"][3],pct(v["f1_observed"]),last]
        out.append(" & ".join(map(str,row))+r"\\")
    out.append(r"\bottomrule\end{tabular}\end{table*}")
    (TABLE/"split_results.tex").write_text("\n".join(out)+"\n",encoding="utf8")


def macros(r,a,s):
    m = r["metrics"]
    p = m["AF"]
    vals = dict(N=p["scheduled"],Blocks=s["blocks"],Files=p["records"],Runs=sum(a["rates"].values()),
                Matched=p["matched"],Class=p["correct_class"],Wrong=p["wrong_asset"],Miss=p["missed"],
                Family=p["wrong_class"],Quiet=p["quiet_with_alarm"],BusN=p["sites"]["35"][0],
                East=p["sites"]["35"][3],West=p["sites"]["36"][3],Slack=p["sites"]["39"][3],
                SlackN=p["sites"]["39"][0],Bound=f'{100*(1-.05**(1/s["blocks"])):.2f}')
    for k,tag in zip(LABELS,("AF","AA","FF","FA","Old","Trees","Plus","Gnn","Multi","Time"),strict=True):
        v = m[k]
        vals[tag]=pct(v["f1_observed"])
        vals[tag+"Exact"]=v["exact"]
        vals[tag+"Extra"]=v["extra"]
        vals[tag+"Swaps"]=swaps(a,k)
        vals[tag+"Mixed"]=v["by_class"]["6"]["correct"]
        vals[tag+"Post"]=sum(v["contexts"]["line"+str(b)][3] for b in (35,36))
        vals[tag+"Near"]=a["post_switch"][k].get("LINE21-22 exact",0)
        if k in ("AA","FF"):
            vals[tag+"Blocks"] = sum(b[0]>c[0] for b,c in zip(p["blocks"],v["blocks"],strict=True))
            vals[tag+"NewMixed"] = p["by_class"]["6"]["exact"]-v["by_class"]["6"]["exact"]
            vals[tag+"NewOther"] = p["contexts"]["other"][3]-v["contexts"]["other"][3]
            for j in ("delta","lo","hi"):
                vals[tag+j.title()]=pct(r["contrasts"][k][j])
            for j in ("gained","lost","retained"):
                vals[tag+j.title()]=a["movement"][k][j]
    vals["PlusFixed"] = pct(m["trees_plus_F"]["f1_observed"])
    for j,tag in enumerate(FAMILIES,1):
        v = p["by_class"][str(j)]
        vals[tag]=v["exact"]
        vals[tag+"N"]=v["n"]
    (TABLE/"split_values.tex").write_text("".join("\\newcommand{\\Split"+k+"}{"+str(v)+"}\n"
                           for k,v in vals.items()),encoding="utf8")


def classes(r):
    with (OUT/"classes.csv").open("w",encoding="utf8",newline="") as fp:
        w = csv.writer(fp,lineterminator="\n")
        w.writerow(["reader","class","n","time","correct_class","exact","extra","exact_recall"])
        for k,m in r["metrics"].items():
            for j,tag in enumerate(FAMILIES,1):
                v = m["by_class"][str(j)]
                w.writerow([k,tag,v["n"],v["hit"],v["correct"],v["exact"],v["extra"],round(v["exact"]/v["n"],6)])


if __name__=="__main__":
    r,a,s = load()
    table(r,a)
    macros(r,a,s)
    classes(r)
