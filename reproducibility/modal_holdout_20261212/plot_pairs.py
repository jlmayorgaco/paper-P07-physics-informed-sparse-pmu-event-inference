"""Draw the score intervals for the already graded LINE22-23 pairs."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from cli import modal_holdout as trial
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D


def plot():
    predictions = trial.plant.read(trial.PRED)["rows"]
    scores = {r["id"]:r["arms"]["learned_mixture"]["score"] for r in predictions}
    design = trial.plant.read(trial.LOCK)["rows"]
    assert trial.plant.read(trial.DEST/"pairs.json")["source"]==trial.plant.digest(trial.PRED)
    fig, axes = plt.subplots(1,2,figsize=(11,6.4),sharex=True,sharey=True)
    fig.subplots_adjust(left=.055,right=.965,top=.78,bottom=.15,wspace=.12)
    for ax,field,title in zip(axes,("id","absent"),("Ocho PMU","Sin PMU29"),strict=True):
        values = {(r["block"],r["bus"]):scores[r[field]] for r in design}
        x35,x36 = np.array([[values[i,b] for i in range(trial.BLOCKS)] for b in (35,36)])
        order = np.argsort(x35+x36)
        good = (x35>0)&(x36<0)
        y = np.arange(len(order))
        ax.axvline(0,color="#263d4f",lw=1.4,zorder=2)
        ax.hlines(y,x36[order],x35[order],color=np.where(good[order],"#a1b8be","#e19265"),lw=1.9)
        ax.scatter(x36[order],y,s=24,c="#49258a",zorder=3)
        ax.scatter(x35[order],y,s=26,marker="D",c="#007974",zorder=3)
        ax.set_title(f"{title}     ·     {good.sum()}/{len(y)} pares separados",loc="left",
                     fontweight="bold",color="#203a48",size=12,pad=10)
        ax.set_yticks([])
        ax.tick_params(axis="x",length=0,pad=6,colors="#4b5b68")
        ax.grid(axis="x",lw=.55,color="#dbe0e4")
        ax.set_axisbelow(True)
        for spine in ax.spines.values():
            spine.set_visible(False)
    fig.text(.055,.93,"¿Cuándo distingue el lector los dos generadores?",fontsize=19,
             fontweight="bold",color="#162f42")
    fig.text(.055,.873,"Cada segmento une dos simulaciones con la misma maniobra y distinto generador. "
             "Se aciertan ambas si cruzan el cero.",fontsize=10.5,color="#354c5f")
    fig.text(.51,.073,"Diferencia de log-evidencia                                "
             "← favorece BUS36     |     favorece BUS35 →",ha="center",fontsize=10,color="#354c5f")
    handles = [Line2D([],[],ls="",marker="o",color="#49258a",label="Torque real en BUS36"),
               Line2D([],[],ls="",marker="D",color="#007974",label="Torque real en BUS35"),
               Line2D([],[],lw=2.4,color="#e19265",label="Las dos decisiones favorecen la misma barra")]
    fig.legend(handles=handles,ncol=3,loc="lower center",frameon=False,fontsize=9)
    fig.savefig(trial.DEST/"pares.png",dpi=160,facecolor="white")
    plt.close(fig)


if __name__=="__main__":
    plot()
