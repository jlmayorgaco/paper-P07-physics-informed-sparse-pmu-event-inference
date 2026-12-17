"""Development record and edge diagnostics, independent of all new test measurements."""
import csv
import io
import json
import zipfile

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import numpy as np
from cli import trajectory_read as cli
from models import trajectory_rescue as scan

ROOT,OUT = cli.parent.ROOT,cli.OUT
PARENT = cli.parent.OUT


def example():
    with (OUT/"historical39.csv").open(encoding="utf8",newline="") as fp:
        rows = list(csv.DictReader(fp))
    n = int(rows[0]["record"])
    with zipfile.ZipFile(PARENT/"joint.zip") as z:
        a = np.load(io.BytesIO(z.read("pmu.npy")),allow_pickle=False)[n]
        e = json.loads(z.read("labels.json"))["rows"][n]["truth"][0]
    model = cli.model()
    h = model.step(a)
    error,t,bus,amp,d = scan.search(a,[],h)[0]
    assert bus==39 and t==int(rows[0]["t"])+int(rows[0]["timing_error"])
    y = a[t-scan.PRE:t+scan.LENGTH,7,3]
    raw = y-y[:scan.PRE].mean()
    curve = (h[:,7,9]-h[np.maximum(scan.T-d,0),7,9])*amp/.1
    return rows,raw,curve,t,e


def plot(es):
    rows,raw,curve,t,e = example()
    def label(en,sp):
        return sp if es else en
    ink,blue,red,teal = "#172F44","#206289","#B04920","#06736B"
    plt.rcParams.update({"font.size":7.6,"text.color":ink,"axes.labelcolor":ink,
                         "axes.edgecolor":"#B6C5CF","xtick.color":ink,"ytick.color":ink,
                         "axes.spines.top":False,"axes.spines.right":False,"pdf.fonttype":42})
    fig,(a,b) = plt.subplots(2,1,figsize=(3.46,3.78))
    fig.subplots_adjust(left=.146,right=.985,bottom=.11,top=.92,hspace=.79)
    a.set_title(label("(a)  Terminal 39 during a torque pulse","(a)  Terminal 39 durante un pulso de torque"),
                loc="left",fontweight="bold",fontsize=8)
    a.axvspan(0,e["duration"]/30,color="#F9E4C8")
    a.hlines(0,-.6,1.65,color="#B6C5CF",lw=.6)
    a.plot((np.arange(-scan.PRE,scan.LENGTH)+t-e["onset"])/30,raw,".",ms=2.3,color=blue,
           label=label("PMU 39","PMU39"))
    a.plot((scan.T+t-e["onset"])/30,curve,lw=1.1,color=red,label=label("Fitted response","Modelo ajustado"))
    a.text(e["duration"]/60,1.45,label("Input on","Pulso"),ha="center",va="center",fontsize=7)
    a.set(xlim=(-.6,3.16),ylim=(-.66,1.85),ylabel=label("Current angle (°)","Ángulo de corriente (°)"),
          xlabel=label("Time from onset (s)","Tiempo desde el inicio (s)"))
    a.legend(loc="lower right",frameon=False,fontsize=6.6,handlelength=1.2,handletextpad=.45)
    b.set_title(label("(b)  Score at removal in the six missed pulses","(b)  Puntaje al retirar los seis pulsos omitidos"),
                loc="left",fontweight="bold",fontsize=8)
    b.axhline(5.5,color=red,ls="--",lw=.9)
    b.text(5.93,5.72,label("Cutoff 5.5","Umbral 5,5"),color=red,ha="right",fontsize=6.8)
    b.axhline(0,color="#B6C5CF",lw=.6)
    x = np.arange(1,7)
    for k,lab,c,marker in (("negative_onset",label("Reversed onset","Inicio invertido"),blue,"s"),
                            ("finite_end",label("State retained","Con estado"),teal,"o")):
        b.plot(x,[float(v[k]) for v in rows],marker,color=c,label=lab,ms=3.5)
    b.legend(loc="center",bbox_to_anchor=(.5,.39),ncol=2,frameon=False,fontsize=6.7,
             columnspacing=1,handlelength=1,handletextpad=.35)
    b.set(xlim=(.5,6.5),ylim=(-1.75,6.65),xticks=x,xticklabels=[v["block"] for v in rows],
          xlabel=label("Operating block","Bloque de operación"),ylabel=label("Signed score","Puntaje con signo"))
    for ax in (a,b):
        ax.tick_params(length=2)
    if es:
        fig.savefig(OUT/"diagnostico39.png",dpi=225)
    else:
        fig.savefig(ROOT/"figures/generated/trajectory39.pdf",metadata={"CreationDate":None,"ModDate":None})
    plt.close(fig)


if __name__=="__main__":
    with cli.parent.threadpool_limits(1):
        plot(False)
        plot(True)
