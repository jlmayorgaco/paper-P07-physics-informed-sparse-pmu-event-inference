"""Verify archived calls and generate the paper exhibits for the transfer panel."""
from pathlib import Path
from cli.transfer_masks import data, t, np, OUT, base

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT/"tables/generated"
ARM = dict(old="Three fitted sites",harmonic="Graph interpolation",fixed="Fixed equilibrium",
           adapt="Estimated load",profile="Common amplitude",trees="ExtraTrees",gnn="GNN",
           temporal="Transformer",multiscale="Multiscale GNN",joint="Joint graph, shared",
           direct="Joint graph, own")


def audit():
    labels,x = data()
    assert len(x)==len(labels)
    doc = base.read(t.PRED)
    lock = base.read(t.LOCK)
    assert t.files()==lock["files"]
    assert doc["lock"]==base.digest(t.LOCK) and doc["seal"]==base.digest(t.SEAL)
    for b in range(t.BLOCKS):
        rows = {r["family"]:(i,r) for i,r in enumerate(labels) if r["block"]==b}
        assert len(rows)==13
        for name in ("line","isolated","mixed"):
            left,right = (rows[name+str(bus)][1]["truth"][-1] for bus in (35,36))
            assert [left["source"],right["source"]]==["BUS35","BUS36"]
            assert all(left[k]==right[k] for k in ("onset","duration","strength"))
        for i,r in rows.values():
            if "parent" not in r:
                assert r["audit"]["tds_end_s"]>=23.99999
                assert r["noise"]==rows["quiet"][1]["noise"]
                assert r["condition"]==rows["quiet"][1]["condition"]
                continue
            e = r["truth"][0]
            restored = x[rows[r["parent"]][0]].copy()
            segment = restored[e["onset"]:e["end"],r["channel"]]
            if e["code"]==7:
                segment[:,0] += .015*e["strength"]
                segment[:,2] += 25*e["strength"]
            else:
                segment[:] = 0.
            np.testing.assert_array_equal(restored,x[i])
    result = t.evaluate(labels,doc)
    assert base.read(t.RESULT)==result
    diagnostics = base.read(OUT/"diagnostics.json")
    assert diagnostics["predictions"]==base.digest(t.PRED)
    raw = base.read(OUT/"raw.json")
    assert raw["lock"]==doc["lock"]
    return result,diagnostics,raw["methods"]


def table(r):
    text = [
        r"\begin{table*}[t]\centering\footnotesize\setlength{\tabcolsep}{4pt}",
        r"\caption{Transfer from three fitted generators to ten candidates. Match, class, exact and extra count events or calls across all seven classes. "
        r"Site columns count complete diagnoses among \TrSiteN{} scheduled events per bus, including mixed cases. "
        r"The interval gives the common-amplitude minus row difference in exact bus-36 recall in percentage points "
        r"(paired block bootstrap, pointwise 95\%). The last column excludes derived records and removes PMU~29 throughout.}",
        r"\label{tab:tr-results}",
        r"\begin{tabular}{@{}lrrrrrrrrcr@{}}\toprule",
        r"&\multicolumn{5}{c}{Full panel, \TrN{} events}&\multicolumn{4}{c}{Generator transfer}&Without 29\\",
        r"\cmidrule(lr){2-6}\cmidrule(lr){7-10}\cmidrule(l){11-11}",
        r"Method & Match & Class & Exact & Extra & Joint F1 & Bus 35 & Bus 36 & Other six & Gain interval & Exact/\TrDropN{}\\\midrule"]
    for k,name in ARM.items():
        if k in ("trees","joint"):
            text.append(r"\midrule")
        s = r["full"]["summary"][k]
        ci = r["full"]["contrasts"][k]
        bounds = "---" if k=="profile" else f'$[{100*ci["lo"][0]:.1f},{100*ci["hi"][0]:.1f}]$'
        row = [name,*(s[key] for key in ("matched","correct_class","exact","extra")),
               f'{s["f1_observed"]:.3f}',s["sites"]["35"][3],s["sites"]["36"][3],
               str(s["pulses"]["other"][3])+"/"+str(s["pulses"]["other"][0]),bounds,
               r["without29"]["summary"][k]["exact"]]
        text.append(" & ".join(map(str,row))+r"\\")
    text.append(r"\bottomrule\end{tabular}\end{table*}")
    (TABLES/"transfer_results.tex").write_text("\n".join(text)+"\n",encoding="utf8")


def macros(r,diag,raw):
    s = r["full"]["summary"]
    m = s["profile"]
    d = r["without29"]["summary"]["profile"]
    old,_,fixed,_,_ = t.banks()
    support = {tuple(z) for z in np.vstack([old["step_keys"],fixed["sites"]])}
    ev = raw["profile"]["ledger"][0]["events"]
    possible = sum(e["code"] in (5,7) or (3 if e["code"]==6 else e["code"],e["i"],e["j"]) in support for e in ev)
    assert all(e["code"]==5 for e in ev if e["exact"])
    values = dict(Blocks=t.BLOCKS,N=m["scheduled"],DropN=d["scheduled"],Records=m["records"],
                  RawCeil=possible,RawExtra=raw["profile"]["extra"],RawExact=raw["profile"]["exact"],
                  SiteN=m["sites"]["36"][0],Site=m["sites"]["36"][3],Neighbor=m["sites"]["35"][3],
                  SiteClass=m["sites"]["36"][2],SiteDetect=m["sites"]["36"][1],
                  SiteDrop=d["sites"]["36"][3],SiteDropN=d["sites"]["36"][0],
                  Isolated=m["pulses"]["isolated36"][3],Recover=m["pulses"]["line36"][3],
                  Mixed=m["pulses"]["mixed36"][3],Other=m["pulses"]["other"][3],
                  Exact=m["exact"],Extra=m["extra"],Fone=f'{m["f1_observed"]:.3f}',
                  Quiet=m["quiet_with_alarm"],LoadError=f'{r["full"]["load_mae"]:.4f}',
                  Gnn=s["gnn"]["sites"]["36"][3],Forest=s["trees"]["sites"]["36"][3],
                  Harm=s["harmonic"]["sites"]["36"][3],Fixed=s["fixed"]["sites"]["36"][3],
                  Adapt=s["adapt"]["sites"]["36"][3],AdaptExact=s["adapt"]["exact"],
                  MaskN=len(diag["deletions"]["all"]["rows"]))
    for suffix,k in (("Full","all"),("East","22"),("West","29")):
        tag = "adapt"+("_"+k if k!="all" else "")
        values["Margin"+suffix] = f'{np.median(diag["geometry"]["rows"][tag]["absolute"]):.2f}'
        values["Hits"+suffix] = diag["deletions"][k]["totals"][2]
    (TABLES/"transfer_values.tex").write_text("".join(
        "\\newcommand{\\Tr"+k+"}{"+str(v)+"}\n" for k,v in values.items()),encoding="utf8")


def figure(diag):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size":9,"font.family":"DejaVu Sans","pdf.fonttype":42})
    fig,(left,right) = plt.subplots(1,2,figsize=(7.05,2.98),gridspec_kw=dict(width_ratios=[1,1.15]))
    names = ["all","2","5","6","10","19","22","29"]
    for i,p in enumerate(names):
        tag = "adapt"+("_"+p if i else "")
        values = diag["geometry"]["rows"][tag]["absolute"]
        c = "#a34415" if p=="22" else ("#0a6d60" if p=="all" else "#25537a")
        left.hlines(i,np.min(values),np.max(values),color=c,lw=1.7)
        left.scatter(np.median(values),i,s=24,color=c,zorder=3)
        _,cls,hit = diag["deletions"][p]["totals"]
        right.hlines(i,hit,cls,color="#92a2ae",lw=1.8)
        right.scatter(cls,i,marker="s",s=44,facecolor="white",edgecolor="#374659",linewidth=1.1,zorder=2)
        right.scatter(hit,i,s=18,color=c,zorder=3)
        right.text(100,i,str(hit),va="center",ha="right",fontsize=8.5,color=c)
    for ax in (left,right):
        ax.spines[["top","right","left"]].set_visible(False)
        ax.tick_params(axis="y",length=0)
        ax.grid(axis="x",alpha=.25)
        ax.set_axisbelow(True)
        ax.set_ylim(7.55,-.65)
        ax.set_yticks(range(8),["None",*names[1:]] if ax==left else [""]*8)
    left.set_ylabel("PMU removed")
    left.set_title("(a) Fixed time and duration",loc="left",fontsize=10,weight="bold")
    left.set_xlim(0,4.65)
    left.set_xlabel("Distance to a tie (weighted units)")
    right.set_title("(b) Full-record search",loc="left",fontsize=10,weight="bold")
    right.set_xlim(-3,102)
    right.set_xticks([0,20,40,60,80])
    right.set_xlabel("Events out of "+str(len(diag["deletions"]["all"]["rows"])))
    fig.subplots_adjust(left=.077,bottom=.176,right=.99,top=.876,wspace=.18)
    fig.savefig(ROOT/"figures/generated/transfer_masks.pdf",metadata={"CreationDate":None})
    plt.close(fig)


if __name__=="__main__":
    with t.ref.threadpool_limits(limits=1):
        r,d,raw = audit()
        table(r)
        macros(r,d,raw)
        figure(d)
