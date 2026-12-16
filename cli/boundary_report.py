"""Reproduce the paired-boundary table and figure and check the published event ledger."""
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import zipfile

import numpy as np
from threadpoolctl import threadpool_limits

from cli.boundary_trial import OUT, WORK, ROOT, PANEL, LOCK, RESULTS, CALLS, METHODS, base, pb, score_one

NAMES = dict(trees="ExtraTrees", gnn="GNN", temporal="Transformer", multiscale="Multiscale GNN",
             front="Onset only", isotropic="Identity covariance", paired="Paired test")
ARCHIVE = OUT/"test.zip"


def pack():
    if ARCHIVE.exists():
        raise FileExistsError(ARCHIVE)
    with zipfile.ZipFile(ARCHIVE, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for path in [PANEL/"design.json", PANEL/"pmu.npy", WORK/"bank.npz"]:
            z.write(path, path.name)


def audit():
    result, calls, protocol = base.read(RESULTS), base.read(CALLS), base.read(LOCK)
    seal = base.read(OUT/"data_seal.json")
    assert result["prediction_hash"] == base.digest(CALLS)
    assert calls["lock"] == seal["closure_sha256"] == base.digest(LOCK)
    assert calls["panel"] == base.digest(OUT/"data_seal.json")
    assert base.read(OUT/"draw.json")["seed"] == seal["seed"]
    with zipfile.ZipFile(ARCHIVE) as data:
        def read(name, digest):
            blob = data.read(name)
            if sha256(blob).hexdigest() != digest:
                raise ValueError(name)
            return blob
        rows = json.loads(read("design.json", seal["sha256"]["design.json"]))
        x = np.load(io.BytesIO(read("pmu.npy", seal["sha256"]["pmu.npy"])), allow_pickle=False)
        bank = dict(np.load(io.BytesIO(read("bank.npz", protocol["inputs"]["weights"]["bank.npz"])),
                            allow_pickle=False))
    for key, view in [("rows","metrics"),("without29","without29")]:
        if key == "without29":
            x[:, :, pb.SITES.index(29), :] = 0.
        for a, pred in zip(x, calls[key], strict=True):
            sig = pb.scores(a, bank)
            for arm in ("front", "paired"):
                cut = {int(c):t for c,t in protocol["cuts"][arm].items()}
                events = pb.output(sig, pb.propose(sig, arm=="paired"), cut, arm=="paired")
                if events != pred[arm]:
                    raise ValueError("changed event predictions")
        for arm in METHODS:
            acc = []
            for row, pred in zip(rows, calls[key], strict=True):
                if key == "without29" and any(e["code"]>4 for e in row["truth"]):
                    continue
                acc.append(score_one(row["truth"], pred[arm], row["block"]))
            m = result[view][arm]
            events = [e for row in acc for e in row["events"]]
            exact = sum(e["exact"] for e in events)
            n = sum(bool(e["call"]) for e in events)
            extra = sum(len(r["extra"]) for r in acc)
            assert (exact,n,extra,len(events)) == (m["exact"],m["matched"],m["extra"],m["scheduled"])
            assert abs(2*exact/(len(events)+n+extra)-m["f1_observed"]) < 1.e-12
            if key == "rows":
                for block, stored in enumerate(result["blocks"][arm]):
                    sub = [r for r in acc if r["block"] == block]
                    ev = [e for r in sub for e in r["events"]]
                    extras = sum(len(r["extra"]) for r in sub)
                    assert stored == [len(ev), sum(bool(e["call"]) for e in ev)+extras,
                        sum(e["exact"] for e in ev), extras, sum(e["exact"] for e in ev if e["code"]<=4),
                        sum(e["exact"] for e in ev if e["code"] in (1,3,4))]
    print("Replayed both onset and paired readers. Verified all methods, views and blocks.")
    return result


def table(r):
    m, o = r["metrics"], r["without29"]
    p = m["paired"]
    fields = dict(Count=p["scheduled"], Records=p["records"], Complete=p["exact"], Extras=p["extra"],
                  Joint=f'{p["f1_observed"]:.4f}', NoReturn=m["front"]["exact"],
                  Unit=m["isotropic"]["exact"], LossN=o["paired"]["scheduled"],
                  Control=max(m[a]["exact"] for a in METHODS[:4]),
                  Tree=m["trees"]["exact"], Graph=m["multiscale"]["exact"],
                  Pulse=p["by_class"]["3"]["exact"], Pulses=p["by_class"]["3"]["n"],
                  Mixture=p["by_class"]["6"]["exact"], Mixed=p["by_class"]["6"]["n"],
                  Lost=o["paired"]["exact"], Misses=p["missed"], ClassErrors=p["wrong_class"],
                  SiteErrors=p["wrong_asset"], Quiet=p["quiet_files"], QuietAlarm=p["quiet_with_alarm"],
                  Blocks=len(r["blocks"]["paired"]), MaskTorque=o["paired"]["by_class"]["3"]["exact"],
                  TreeExtras=m["trees"]["extra"], GnnExtras=m["gnn"]["extra"],
                  TnnExtras=m["temporal"]["extra"], GraphExtras=m["multiscale"]["extra"],
                  Gain=f'{100*r["contrasts"]["multiscale"]["gain"]:.2f}',
                  GraphTorque=m["multiscale"]["by_class"]["3"]["exact"],
                  PhysicalN=sum(p["by_class"][str(c)]["n"] for c in (1,3,4)),
                  PhysicalHit=sum(row[5] for row in r["blocks"]["paired"]),
                  TreePhysical=sum(row[5] for row in r["blocks"]["trees"]),
                  GraphPhysical=sum(row[5] for row in r["blocks"]["multiscale"]))
    folder = ROOT/"tables/generated"
    transport = base.read(OUT/"transfer.json")
    prefix = base.read(OUT/"prefix.json")
    noise = base.read(OUT/"noise.json")
    fields.update(ShiftN=transport["test"]["scheduled"], ShiftEligible=transport["joint_eligible"],
                  ShiftHit=transport["test"]["exact"], ShiftExtra=transport["test"]["extra"],
                  PrefixHit=prefix["test"]["exact"], PrefixExtra=prefix["test"]["extra"],
                  NoiseHit=noise["test"]["exact"], NoiseExtra=noise["test"]["extra"],
                  RawHit=transport["raw_native"]["exact"], RawN=transport["raw_native"]["scheduled"],
                  RawExtra=transport["raw_native"]["extra"])
    (folder/"boundary_values.tex").write_text(
        "".join("\\newcommand{\\Bound"+k+"}{"+str(v)+"}\n" for k,v in fields.items()), encoding="utf-8")
    lines = [r"\begin{table*}[t]\centering\small",
             r"\caption{Full-record diagnosis on \BoundBlocks{} new operating blocks. The first six numerical columns use all \BoundCount{} events. The interval gives the paired test minus each row in joint F1 percentage points (95\% block bootstrap). The final two columns use \BoundLossN{} physical events and quiet records with PMU~29 removed.}",
             r"\label{tab:paired-diagnosis}",
             r"\begin{tabular}{@{}lrrrrrrcrr@{}}\toprule",
             r"&\multicolumn{7}{c}{Eight streams, all classes}&\multicolumn{2}{c}{Without PMU~29}\\",
             r"\cmidrule(lr){2-8}\cmidrule(l){9-10}",
             r"Proposal rule & Matched & Class & Exact & Extra & Precision & Joint F1 & Gain interval & Exact & Extra\\\midrule"]
    for arm in METHODS:
        row = m[arm]
        ci = "---"
        if arm != "paired":
            l,h = np.array(r["contrasts"][arm]["interval"])*100
            ci = f"$[{l:.1f}, {h:.1f}]$".replace("-0.0,", "0.0,")
        if arm == "front":
            lines.append(r"\midrule")
        lines.append(" & ".join([NAMES[arm], *[str(row[k]) for k in ("matched","correct_class","exact","extra")],
                                f'{row["precision"]:.3f}',f'{row["f1_observed"]:.3f}', ci,
                                str(o[arm]["exact"]), str(o[arm]["extra"])])+r"\\")
    lines.append(r"\bottomrule\end{tabular}\end{table*}")
    (folder/"boundary_results.tex").write_text("\n".join(lines)+"\n", encoding="utf-8")


def figure(r):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size":9, "font.family":"DejaVu Sans","pdf.fonttype":42})
    m = r["metrics"]
    fig, (left,right) = plt.subplots(1, 2, figsize=(7.2, 3.15), gridspec_kw={"width_ratios":[1.25,1]})
    labels = ["Fault","Opening","Torque","Load","Loss","Mixed","Bias"]
    arms = ["isotropic","front","paired"]
    colours = ["#c05224","#406896","#006758"]
    for i,arm in enumerate(arms):
        y = np.arange(7) + (1-i)*.23
        row = m[arm]["by_class"]
        rate = [100*row[str(c)]["exact"]/row[str(c)]["n"] for c in range(1,8)]
        left.scatter(rate,y,s=16,c=colours[i],marker=("x","s","o")[i], label=NAMES[arm],zorder=3)
    left.set_yticks(np.arange(7),labels)
    left.set_ylim(6.55,-.55)
    left.set_xlim(-3,103)
    left.set_xticks([0,25,50,75,100])
    left.set_xlabel("Complete diagnoses (%)")
    left.set_title("(a) Intervention type",loc="left",weight="bold",fontsize=10)
    for j,arm in enumerate(METHODS[:4]):
        diff = np.array(r["blocks"]["paired"])[:,5]-np.array(r["blocks"][arm])[:,5]
        unique,n = np.unique(diff,return_counts=True)
        right.scatter(unique,np.full(len(n),j),s=12*n,facecolors="#d0ebe5",edgecolors=colours[2],zorder=3)
        for k,count in zip(unique,n):
            if count>=4:
                right.text(k,j,str(count),va="center",ha="center",fontsize=7,zorder=4)
    right.axvline(0,color="#7d8c9d",lw=.9,ls="--")
    right.set_xlim(-1,5)
    right.set_xticks([0,1,2,3,4])
    right.set_yticks(range(4),["Trees","GNN","Temporal","Multiscale"])
    right.set_ylim(3.55,-.55)
    right.set_xlabel("Additional correct sites per block")
    right.set_title("(b) Fault, load and torque",loc="left",weight="bold",fontsize=10)
    for ax in (left,right):
        ax.spines[["top","right","left"]].set_visible(False)
        ax.grid(axis="x", color="#dee5e9",lw=.6)
        ax.tick_params(axis="y", length=0)
    fig.subplots_adjust(bottom=.30, left=.105, top=.86, right=.98,wspace=.50)
    left.legend(ncols=3,loc="lower center",bbox_to_anchor=(.5,.005),bbox_transform=fig.transFigure,
                frameon=False,handletextpad=.3,columnspacing=1.8)
    fig.savefig(ROOT/"figures/generated/paired_boundary_diagnosis.pdf", metadata={"CreationDate":None})
    plt.close(fig)


if __name__ == "__main__":
    with threadpool_limits(1):
        if "--pack" in sys.argv:
            pack()
        result = audit()
        table(result)
        figure(result)
