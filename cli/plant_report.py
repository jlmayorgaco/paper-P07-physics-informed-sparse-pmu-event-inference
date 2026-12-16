"""Derive the plant-shift table, figure and denominators from the two independent tallies."""
import csv
from cli import plant_audit as audit

exp,base,np = audit.study,audit.base,audit.np
ROOT,OUT = exp.ROOT,exp.OUT
TABLES = ROOT/"tables/generated"
NAMES = dict(scaled="P07, scaled",trees="ExtraTrees",gnn="GNN",multiscale="Multiscale GNN",
             temporal="Transformer",profile="Common amplitude",fixed="Fixed equilibrium")
SCENARIOS = dict(nominal="Nominal",joint="Combined",inertia="Inertia",control="Controls",load="Load law")
FAMILIES = ["Fault","Line opening","Torque","Load change","PMU loss","Mixed","Bias"]


def load():
    r = base.read(exp.RESULT)
    checked = base.read(audit.AUDIT)
    gate = base.read(audit.DIAG)
    assert checked["results"]==base.digest(exp.RESULT)
    assert checked["predictions"]==gate["predictions"]==r["prediction_hash"]==base.digest(exp.PRED)
    assert base.read(exp.PRED)["seal"]==base.digest(exp.SEAL)
    assert base.read(exp.SEAL)["lock"]==base.digest(exp.LOCK)
    for arm,m in r["metrics"].items():
        for name,v in m.items():
            assert sum(c["exact"] for c in v["by_class"].values())==v["exact"]
            assert len(v["blocks"])==exp.SIZES[arm]
            assert abs(2*v["exact"]/(v["calls"]+v["scheduled"])-v["f1_observed"])<1.e-13
    return r,checked["arms"],gate["diagnostics"]


def f1(m,count):
    exact,n,calls,_ = np.sum(m["blocks"][:count],axis=0)
    return 200*exact/(n+calls)


def table(r):
    lines = [
        r"\begin{table*}[t]\centering\footnotesize\setlength{\tabcolsep}{4.6pt}",
        r"\caption{Paired plant test. Each condition has \ShiftN{} scheduled events in \ShiftBlocks{} operating blocks. "
        r"F1 requires the class and all assets. Macro-F1 averages the seven class scores without checking location. "
        r"The last column gives the scaled reader's joint F1 minus the comparator's in percentage points. "
        r"Brackets are paired 98.33\% bootstrap intervals for the three primary comparisons. The last three rows are descriptive.}",
        r"\label{tab:plant-shift}",
        r"\begin{tabular}{@{}lrrrrrrrrl@{}}\toprule",
        r"&\multicolumn{2}{c}{Nominal}&\multicolumn{7}{c}{Changed inertias, controllers and load law}\\",
        r"\cmidrule(lr){2-3}\cmidrule(l){4-10}",
        r"Method & Exact & F1 (\%) & Match & Class & Exact & Extra & Macro-F1 (\%) & F1 (\%) & Difference (pp)\\\midrule"]
    for k,label in NAMES.items():
        if k=="temporal":
            lines.append(r"\midrule")
        a,b = [r["metrics"][arm][k] for arm in ("nominal","joint")]
        contrast = "---"
        if k!="scaled":
            d = r["contrasts"]["joint"][k]
            contrast = "$"+f'{d["delta"]*100:.2f}'
            if k in exp.PRIMARY:
                contrast += rf'\ [{100*d["lo"]:.2f},{100*d["hi"]:.2f}]'
            contrast += "$"
        line = [label,a["exact"],f'{100*a["f1_observed"]:.2f}',b["matched"],b["correct_class"],b["exact"],
                b["extra"],f'{100*b["macro_class_f1"]:.2f}',f'{100*b["f1_observed"]:.2f}',contrast]
        lines.append(" & ".join(map(str,line))+r"\\")
    lines.append(r"\bottomrule\end{tabular}\end{table*}")
    (TABLES/"plant_results.tex").write_text("\n".join(lines)+"\n",encoding="utf8")


def macros(r,check,gate):
    a,b = [r["metrics"][arm]["scaled"] for arm in ("nominal","joint")]
    m = check["joint"]["transitions"]["scaled"]
    keep = m.get("exact_to_exact",0)
    g = gate["joint"]
    diag = base.read(OUT/"recovery.json")
    assert diag["predictions"]==r["prediction_hash"]
    rec = diag["conditions"]["joint"]["all"]
    expl = base.read(OUT/"attribution.json")
    assert expl["predictions"]==r["prediction_hash"]
    stats = expl["conditions"]["joint"]
    lines = stats["lines"]["LINE21-22"]
    near,far = [diag["conditions"]["joint"]["by_line"][k] for k in ("LINE21-22","LINE7-8")]
    change = r["changes"]["joint"]["scaled"]
    values = dict(Blocks=len(b["blocks"]),N=b["scheduled"],Records=b["records"],Match=b["matched"],
        Class=b["correct_class"],Exact=b["exact"],Extra=b["extra"],Unmatched=b["missed"],
        Asset=b["wrong_asset"],Family=b["wrong_class"],Quiet=b["quiet_with_alarm"],
        Full=f'{100*b["f1_observed"]:.2f}',Nom=f'{100*a["f1_observed"]:.2f}',NomExact=a["exact"],
        Total=sum(v["tds"] for v in base.read(exp.SEAL)["arms"].values()),Hold=keep,
        Lost=a["exact"]-keep,Gained=b["exact"]-keep,GateN=g["n"],Initial=g["initial"],
        Certified=g["certified"],Retained=g["retained"],ClassMacro=f'{100*b["macro_class_f1"]:.2f}',
        Pure=b["physical_only"][3],PureN=b["physical_only"][0],SiteN=b["sites"]["36"][0],
        PairA=b["sites"]["35"][3],PairB=b["sites"]["36"][3],AtSlack=b["sites"]["39"][3],
        Switch=b["contexts"]["line36"][3],Mixed=b["contexts"]["mixed36"][3])
    values.update(LinePairs=rec["n"],Larger=rec["larger_recovery"],
                  RecoveryRatio=f'{100*rec["percentiles"]["recovery"][1]:.1f}',
                  PulseRatio=f'{100*rec["percentiles"]["pulse"][1]:.1f}',
                  NomExtra=a["extra"],SlackN=b["sites"]["39"][0])
    for stat,tag in [("delta","Change"),("lo","Low"),("hi","High")]:
        values[tag] = f'{100*change[stat]:.2f}'
    values.update(ExtraNear=stats["extras"]["LINE21-22 C3"], ExtraFault=stats["extras"]["fault C3"],
                  ToNeighbor=sum(v for k,v in stats["wrong"].items() if k.endswith("36 to 35")),
                  NearN=lines["n"], NearNom=lines["nominal"], NearJoint=lines["changed"],
                  NearRec=lines["recovery_only"], NearPulse=lines["pulse_only"],
                  FarPass=stats["lines"]["LINE7-8"]["changed"], FarN=far["n"],
                  NearMiss=sum(v for k,v in stats["missed"].items() if k.startswith("LINE21-22 ")),
                  TreeFault=r["metrics"]["joint"]["trees"]["by_class"]["1"]["exact"],
                  TreeLine=r["metrics"]["joint"]["trees"]["by_class"]["2"]["exact"],
                  NomB=a["sites"]["36"][3],IsolatedB=b["contexts"]["isolated36"][3])
    for group,tag in ((near,"Near"),(far,"Far")):
        for quantity,label in (("recovery","Recovery"),("pulse","Torque")):
            values[tag+label] = f'{group["percentiles"][quantity][1]:.2f}'
    for k,tag in (("trees","Trees"),("gnn","Gnn"),("multiscale","Multi"),("temporal","Time")):
        z = r["metrics"]["joint"][k]
        d = r["contrasts"]["joint"][k]
        values[tag] = f'{z["f1_observed"]*100:.2f}'
        values[tag+"Exact"] = z["exact"]
        values[tag+"Extra"] = z["extra"]
        for stat,suffix in [("delta","Delta"),("lo","Lo"),("hi","Hi")]:
            values[tag+suffix] = f'{d[stat]*100:.2f}'
    for name,tag in (("joint","All"),("inertia","Inertia"),("control","Control"),("load","Law")):
        values[tag+"Change"] = f'{f1(r["metrics"][name]["scaled"],8)-f1(a,8):.2f}'
    for i,label in enumerate(("Fault","Line","Torque","Demand","Gap","Combined","Bias"),1):
        v = b["by_class"][str(i)]
        values[label] = v["exact"]
        values[label+"N"] = v["n"]
    (TABLES/"plant_values.tex").write_text("".join("\\newcommand{\\Shift"+k+"}{"+str(v)+"}\n"
                        for k,v in values.items()),encoding="utf8")


def sheet(r):
    with (OUT/"by_class.csv").open("w",encoding="utf8",newline="") as f:
        w = csv.writer(f,lineterminator="\n")
        w.writerow(["condition","blocks","model","class","n","time","family","exact","extra","exact_recall"])
        for arm in SCENARIOS:
            for k in NAMES:
                for c,name in enumerate(FAMILIES,1):
                    z = r["metrics"][arm][k]["by_class"][str(c)]
                    w.writerow([arm,exp.SIZES[arm],k,name,z["n"],z["hit"],z["correct"],z["exact"],
                                z["extra"],round(z["exact"]/z["n"],6)])


def figure(r):
    import matplotlib as mpl
    mpl.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    mpl.rcParams.update({"font.family":"DejaVu Sans","font.size":8.3,"pdf.fonttype":42})
    fig,(a,b) = plt.subplots(1,2,figsize=(7.08,3.17),gridspec_kw={"width_ratios":[1,1.14]})
    order = ["inertia","control","load","joint"]
    colors = ["#006b59","#a84b16","#835188","#324c89"]
    span = [0.]
    for pos,(method,marker) in enumerate((("scaled","o"),("trees","^"),("gnn","D"),("multiscale","s"))):
        values = [f1(r["metrics"][k][method],8)-f1(r["metrics"]["nominal"][method],8) for k in order]
        y = np.arange(4)+.18*(pos-1.5)
        a.hlines(y,0,values,color=colors[pos],lw=1.3)
        a.scatter(values,y,marker=marker,s=19,color=colors[pos],label=["P07","Trees","GNN","MS-GNN"][pos],zorder=3)
        span += values
    pad = max(.6,(max(span)-min(span))*.12)
    a.set_xlim(min(span)-pad,max(span)+pad)
    a.axvline(0,lw=1,color="#7a858e")
    a.set_yticks(range(4),[SCENARIOS[v] for v in order])
    a.set_ylim(3.57,-.6)
    a.xaxis.set_major_locator(MaxNLocator(5))
    a.set_xlabel("Change in joint F1 (points)")
    a.set_title("(a) Same eight blocks",loc="left",fontsize=9.1,weight="bold",pad=21)
    m = r["metrics"]["joint"]["scaled"]["by_class"]
    mat = np.array([[m[str(j)][p] for p in ("n","hit","correct","exact")] for j in range(1,8)])
    err = -np.diff(mat,axis=1)
    start = np.zeros(7)
    for j,tag in enumerate(("Miss","Class","Site")):
        w = 100*err[:,j]/mat[:,0]
        b.barh(np.arange(7),w,left=start,height=.51,color=["#3d6380","#d79a31","#ab4c37"][j],label=tag)
        start += w
    limit = max(4.,start.max()*1.07)
    b.set_xlim(0,limit)
    b.xaxis.set_major_locator(MaxNLocator(4))
    for j,(n,_,_,exact) in enumerate(mat):
        b.text(1.04,j,f"{exact}/{n}",transform=b.get_yaxis_transform(),va="center",fontsize=7.7)
    b.text(1.04,-.8,"Exact",transform=b.get_yaxis_transform(),fontsize=7.8,weight="bold")
    b.set_ylim(6.6,-.66)
    b.set_yticks(range(7),FAMILIES)
    b.set_title("(b) Combined change, 24 blocks",loc="left",fontsize=9.1,weight="bold",pad=21)
    b.set_xlabel("P07 errors within class (%)")
    for ax in [a,b]:
        ax.grid(axis="x",color="#dfe6e8",lw=.6)
        ax.set_axisbelow(True)
        ax.tick_params(axis="y",length=0)
        ax.spines[["top","left","right"]].set_visible(False)
        ax.legend(loc="lower center",bbox_to_anchor=(.43 if ax is a else .48,1.),ncol=4,frameon=False,fontsize=7.6,
                  borderaxespad=0,handlelength=1,handletextpad=.32,columnspacing=.86)
    fig.subplots_adjust(left=.102,right=.892,top=.805,bottom=.175,wspace=.59)
    fig.savefig(ROOT/"figures/generated/plant_shift.pdf",metadata={"CreationDate":None})
    fig.savefig(ROOT/"output/plant_shift/plant_shift.png",dpi=175)
    plt.close(fig)


if __name__=="__main__":
    r,m,g = load()
    table(r)
    macros(r,m,g)
    sheet(r)
    figure(r)
