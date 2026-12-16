"""Generate the residual-scale exhibits and independently count the second panel."""
from cli import student_trial as s, transfer_report as first

t,base,np,OUT = s.t,s.base,s.np,s.OUT
TABLES = first.TABLES


def first_exhibits():
    ledger = base.read(t.OUT/"failure.json")
    raw = base.read(OUT/"raw.json")
    assert raw["lock"]==base.digest(s.LOCK)
    assert all(e["code"]==5 for e in raw["ledger"]["events"] if e["exact"])
    d = ledger["passed"]["22"]
    old = base.read(t.RESULT)["full"]["summary"]
    vals = dict(RawExact=raw["exact"],RawExtra=raw["extra"],
                Oracle=d["oracle"],GatePeaks=d["peak"],GateMax=f'{d["quartiles"][-1]:.2f}',
                InitialCut=f'{ledger["cut"]:.2f}',ScaledCut=f'{base.read(s.LOCK)["cuts"]["3"]:.2f}',
                ForestExtra=old["trees"]["extra"],
                RecloseTrees=old["trees"]["pulses"]["line36"][-1],
                RecloseGnn=old["gnn"]["pulses"]["line36"][-1],
                RecloseFixed=old["fixed"]["pulses"]["line36"][-1],
                MixedFixed=old["fixed"]["pulses"]["mixed36"][-1])
    emit(vals,"scale_start")


def emit(vals,name):
    (TABLES/(name+".tex")).write_text("".join(
        "\\newcommand{\\Sc"+k+"}{"+str(v)+"}\n" for k,v in vals.items()),encoding="utf8")


def pair(m):
    return sum(m["pulses"][k][3] for k in ("isolated35","isolated36","line35","line36"))


def score():
    assert s.files()==base.read(s.LOCK)["files"]
    assert base.read(t.DRAW)["seed"]!=base.read(s.DRAW)["seed"]
    r = s.evaluate()
    assert base.read(s.RESULT)==r
    import json
    labels = json.loads(s.member("labels.json","labels"))
    rows = base.read(s.PRED)
    data = s.array()
    for b in range(t.BLOCKS):
        sel = [row for row in labels if row["block"]==b and "parent" not in row]
        assert len(sel)==9 and len({row["noise"] for row in sel})==1
        assert all(abs(row["audit"]["tds_end_s"]-24)<1.e-6 for row in sel)
    # Independent check of intervals' numerator, denominators and column mappings.
    for view,values in r.items():
        for k in s.METHODS:
            batches = np.zeros((t.BLOCKS,5),int)
            for row,calls in zip(labels,rows[view],strict=True):
                if view!="full" and "parent" in row:
                    continue
                truth = row["truth"]
                out = calls["calls"][k]
                seen = set()
                exact,spec,total = 0,0,0
                for e in truth:
                    c = e["code"]
                    possible = [(abs(p["onset"]-e["onset"]),j) for j,p in enumerate(out)
                                if j not in seen and abs(p["onset"]-e["onset"])<=8]
                    held = e["source"]=="BUS36" and c in (3,6)
                    total += int(held)
                    if not possible:
                        continue
                    j = min(possible)[1]
                    seen.add(j)
                    pred = out[j]
                    if c==2:
                        site = sorted([e["a"],e["b"]])
                    else:
                        site = [int(e["source"][3:])]*2
                    ok = pred["code"]==c and [pred["i"],pred["j"]]==site
                    if c==6:
                        ok &= pred["pmu"]==int(e["pmu"][3:])
                    exact += int(ok)
                    spec += int(held and ok)
                batches[row["block"]] += [spec,total,2*exact,len(truth)+len(out),len(out)-len(seen)]
            assert batches.tolist()==values["blocks"][k],(view,k)
    assert data.shape==(len(labels),720,8,5)
    return r


def exhibit(r):
    m = r["full"]["summary"]["scaled"]
    import json
    labels = json.loads(s.member("labels.json","labels"))
    recorded = base.read(s.PRED)["full"]
    named = [(row,p) for row,y in zip(labels,recorded,strict=True) for p in y["calls"]["scaled"]
             if p["code"] in (3,6) and p["i"]==36]
    wrong = [row for row,p in named if row["truth"][-1]["source"]!="BUS36"]
    assert len(named)-len(wrong)==m["sites"]["36"][3]
    assert all(row["truth"][-1]["source"]=="BUS35" for row in wrong)
    line = [row for row in wrong if row["family"]=="line35"]
    assert all(row["truth"][0]["source"]=="LINE21-22" for row in line)
    assert all(m["other"][str(k)][3]==4 for k in [30,31,33,34,37])
    forest = r["full"]["contrasts"]["trees"]
    vals = dict(Events=m["scheduled"],Sites=m["sites"]["36"][0],Site=m["sites"]["36"][3],
                Named=len(named),FalseNames=len(wrong),FalseLine=len(line),
                LastMiss=m["other"]["39"][0]-m["other"]["39"][3],Miss=m["missed"],
                WrongAsset=m["wrong_asset"],WrongClass=m["wrong_class"],Episodes=m["by_class"]["6"]["exact"],
                TotalEpisodes=m["by_class"]["6"]["n"],Pulses=m["by_class"]["3"]["exact"],
                TotalPulses=m["by_class"]["3"]["n"],Demand=m["by_class"]["4"]["exact"],
                ForestGain=f'{100*forest["delta"][1]:.2f}',ForestLo=f'{100*forest["lo"][1]:.2f}',
                ForestHi=f'{100*forest["hi"][1]:.2f}',Pct=f'{100*m["f1_observed"]:.2f}',
                Other=m["pulses"]["other"][3],Neighbor=m["sites"]["35"][3],Exact=m["exact"],
                Match=m["matched"],Class=m["correct_class"],Fone=f'{m["f1_observed"]:.3f}',
                Extra=m["extra"],Quiet=m["quiet_with_alarm"],Mix=m["pulses"]["mixed36"][3],
                Switch=m["pulses"]["line36"][3],Solo=m["pulses"]["isolated36"][3],
                Fixed=r["full"]["summary"]["fixed"]["sites"]["36"][3],
                Trees=r["full"]["summary"]["trees"]["sites"]["36"][3],
                Gnn=r["full"]["summary"]["gnn"]["sites"]["36"][3],
                Multi=r["full"]["summary"]["multiscale"]["sites"]["36"][3])
    for tag,view in (("East","without22"),("West","without29")):
        alt = r[view]["summary"]
        vals["Pair"+tag] = pair(alt["scaled"])
        vals["Base"+tag] = pair(alt["profile"])
        vals["Extra"+tag] = alt["scaled"]["extra"]
        vals["Scale"+tag] = alt["scaled"]["sites"]["36"][3]
    emit(vals,"scale_values")
    lines = [r"\begin{table*}[t]\centering\footnotesize\setlength{\tabcolsep}{3.7pt}",
             r"\caption{Independent replication after residual scaling. The first group scores \ScEvents{} events. "
             r"Bus 36 counts complete diagnoses out of \ScSites{}. The interval is the scaled minus row difference "
             r"in joint F1 in percentage points (pointwise 95\%). Each deletion column gives exact diagnoses "
             r"among the same \TrMaskN{} bus-35 and bus-36 pulses, followed by unmatched calls across "
             r"all \TrDropN{} scheduled events in the physical and quiet subset.}",
             r"\label{tab:tr-scaled}",
             r"\begin{tabular}{@{}lrrrrrrcrr@{}}\toprule",
             r"&\multicolumn{7}{c}{Eight PMUs, all seven classes}&\multicolumn{2}{c}{PMU removed}\\",
             r"\cmidrule(lr){2-8}\cmidrule(lr){9-10}",
             r"Proposal rule & Match & Class & Exact & Extra & Bus 36 & Joint F1 & Gain interval & PMU 22 & PMU 29\\\midrule"]
    names = dict(first.ARM,scaled="Residual scaling")
    for k in s.METHODS:
        v = r["full"]["summary"][k]
        gap = r["full"]["contrasts"][k]
        bounds = "---" if k=="scaled" else f'$[{100*gap["lo"][1]:.1f},{100*gap["hi"][1]:.1f}]$'
        if k in ("trees","joint"):
            lines.append(r"\midrule")
        row = [names[k],*(v[p] for p in ("matched","correct_class","exact","extra")),
               v["sites"]["36"][3],f'{v["f1_observed"]:.3f}',bounds]
        for view in ("without22","without29"):
            alt = r[view]["summary"][k]
            row.append(f'{pair(alt)} / {alt["extra"]}')
        lines.append(" & ".join(map(str,row))+r"\\")
    lines.append(r"\bottomrule\end{tabular}\end{table*}")
    (TABLES/"scale_results.tex").write_text("\n".join(lines)+"\n",encoding="utf8")


if __name__=="__main__":
    first_exhibits()
    if s.RESULT.exists():
        exhibit(score())
