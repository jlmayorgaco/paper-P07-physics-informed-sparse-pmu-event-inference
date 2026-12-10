"""Plot the matched BUS35 evidence and independently confirmed location sets."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

DEST = Path(__file__).resolve().parents[1]/"reproducibility/fault_site_certificate"


def rows(name):
    return json.loads((DEST/name).read_text())["rows"]


def main():
    teal, orange = "#166D76", "#AC5227"
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.7), layout="constrained")
    ax, bars = axes
    sources = [rows("test_results.json"), rows("context_results.json")]
    for j, (group, color, label) in enumerate(zip(sources, (teal,orange),
              ("Falla aislada","Tras carga en BUS8"), strict=True)):
        vals = [r if j == 0 else r["uncertain"] for r in group if r["bus"] == 35]
        for i, key in enumerate(("active","after")):
            x = i + (j-.5)*.28
            y = [r[key] for r in vals]
            ax.scatter(np.linspace(x-.045,x+.045,len(y)), y, color=color, s=16, alpha=.77,
                       label=label if i == 0 else None)
            ax.plot([x-.08,x+.08],[np.median(y)]*2,color=color,linewidth=2.4)
    ax.axhline(0,color="#525252",linewidth=.8)
    ax.set(xlim=(-.5,1.5), xticks=[0,1], xticklabels=["Falla activa","Recuperación"],
           ylabel="Log-verosimilitud de BUS35 menos BUS23",
           title="Falla real en BUS35 · 8 pares")
    ax.legend(frameon=False,fontsize=9)
    confirmed = rows("pair_results.json")
    groups = [(False,23),(False,35),(True,23),(True,35)]
    for i,(context,bus) in enumerate(groups):
        rr = [r for r in confirmed if (r["context"],r["bus"]) == (context,bus)]
        if not all(r["covered"] for r in rr):
            raise ValueError("plot requires reporting incorrect calls separately")
        single = sum(len(r["sites"]) == 1 for r in rr)
        bars.barh(i,single,color=teal,label="Una barra correcta" if i==0 else None)
        bars.barh(i,len(rr)-single,left=single,color=orange,label="Ambas barras" if i==0 else None)
    bars.set(yticks=range(4),yticklabels=["BUS23 aislada","BUS35 aislada","BUS23 tras carga","BUS35 tras carga"],
             xlim=(0,8.4),xticks=range(0,9,2),xlabel="Registros",title="Confirmación · 32 registros nuevos")
    bars.invert_yaxis()
    bars.legend(frameon=False,fontsize=9,loc="upper center",bbox_to_anchor=(.5,-.17),ncol=2)
    for panel in axes:
        panel.spines[["right","top"]].set_visible(False)
    fig.savefig(DEST/"paired_evidence.png",dpi=150)
    plt.close(fig)


if __name__=="__main__":
    main()
