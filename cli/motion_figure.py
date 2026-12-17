"""Blind estimates and post-score paired controls for a fixed example and all 36 blocks."""
import csv
import io
import json
import zipfile
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from cli import motion_read as cli
from models import joint_motion as jm

OUT = cli.OUT
EXAMPLE = 1  # First LINE21–22 block in the scheduled alternation, independent of outcome.


def fetch(panel,family):
    with zipfile.ZipFile(OUT/(panel+".zip")) as z:
        meta = json.loads(z.read("labels.json"))["rows"]
        i, = [i for i,r in enumerate(meta)
              if r["block"]==EXAMPLE and r.get("family_id",r["family"])==family]
        x = np.load(io.BytesIO(z.read("pmu.npy")),allow_pickle=False)
        return x[i].copy(),meta[i]


def read():
    with (OUT/"diagnostics.csv").open(encoding="utf8",newline="") as fp:
        rows = {int(r["block"]):r for r in csv.DictReader(fp) if r["family"]=="after_line"}
    with (OUT/"events.csv").open(encoding="utf8",newline="") as fp:
        events = {(r["method"],int(r["block"])):r for r in csv.DictReader(fp)
                  if r["family"]=="after_line" and r["event"]=="3"}
    line = events["joint",EXAMPLE]
    audit = rows[EXAMPLE]
    arr,info = fetch("challenge","after_line")
    control,_ = fetch("joint","switch")
    base = cli.doc("calls.json")["calls"]["challenge"][int(line["row"])]["path"]
    model = cli.model()
    origin,mask,y = jm.interval(arr,next(p for p in base if p["code"]==2))
    assert all(mask) and audit["gate"] not in ("no_line","already_called")
    point = jm.path.pr.tr.operating_point(arr,model.previous.engine.reader.eq)
    tau = int(audit["candidate_time"])-origin
    _,r,p = model.decompose(y,mask,point,tau,int(audit["duration"]),int(audit["candidate_site"])-30)
    angle = jm.angles(control)[origin:origin+jm.LENGTH,7]
    event = info["truth"][-1]
    x = (jm.TIME+origin-info["truth"][0]["end"])/30
    span = [(event[k]-info["truth"][0]["end"])/30 for k in ("onset","end")]
    return events,audit,x,span,y.reshape(-1,8)[:,7],angle,r.reshape(-1,8)[:,7],p.reshape(-1,8)[:,7]


def plot(data,es):
    events,audit,x,span,y,control,rec,p = data
    dark,blue,red,green,gray = "#142C41","#185C91","#BF491D","#087269","#B8C5D0"
    def tr(en,sp):
        return sp if es else en
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":7.3,"text.color":dark,
                        "axes.edgecolor":"#A6B4C0","axes.labelcolor":dark,
                        "axes.spines.right":False,"axes.spines.top":False,
                        "xtick.color":dark,"ytick.color":dark,"pdf.fonttype":42})
    fig = plt.figure(figsize=(7.15,3.23))
    grid = fig.add_gridspec(2,2,left=.078,right=.984,bottom=.16,top=.904,
                            hspace=.58,wspace=.26,width_ratios=[1.1,1])
    a = fig.add_subplot(grid[0,0])
    b = fig.add_subplot(grid[1,0])
    c = fig.add_subplot(grid[:,1])
    for axis in (a,b):
        axis.axvspan(*span,color="#FBE5C8",zorder=0)
        axis.set_xlim(0,6.2)
        axis.tick_params(length=2)
        axis.set_ylabel(tr("Phase (°)","Fase (°)"))
        axis.axhline(0,lw=.45,color=gray)
    a.set_title(tr("(a)  Current phase at terminal 39","(a)  Fase de corriente en PMU39"),
                loc="left",fontsize=8,fontweight="bold",pad=4)
    a.plot(x,y,color=blue,lw=1.4,label=tr("Measured","Medición"))
    a.plot(x,rec,color=red,lw=1.25,ls="--",label=tr("Fitted recovery","Recuperación"))
    a.plot(x[::8],control[::8],"o",ms=2.6,mec=green,mew=.7,mfc="white",
           label=tr("Switch alone","Solo maniobra"))
    a.legend(fontsize=6.4,frameon=True,facecolor="white",edgecolor="none",loc="upper right",
             borderpad=.15,handlelength=1.4,labelspacing=.2)
    b.set_title(tr("(b)  Contribution of the second input","(b)  Contribución del segundo evento"),
                loc="left",fontsize=8,fontweight="bold",pad=4)
    b.plot(x,y-control,color=green,lw=1.1,label=tr("Paired difference","Diferencia del par"))
    b.plot(x,p,color=red,lw=1.3,ls="--",label=tr("Fitted pulse","Pulso ajustado"))
    b.set_xlabel(tr("Time after reclosure (s)","Tiempo desde la reconexión (s)"))
    b.legend(fontsize=6.4,frameon=True,facecolor="white",edgecolor="none",loc="upper left",
             borderpad=.15,handlelength=1.4,labelspacing=.2)
    c.set_title(tr("(c)  Exact bus 39 diagnoses after reclosure","(c)  Aciertos en BUS39 tras reconexión"),
                loc="left",fontsize=8,fontweight="bold",pad=4)
    c.axis("off")
    c.set_xlim(-.5,19)
    c.set_ylim(11,-.4)
    palette = {"exact":green,"miss":gray,"family":red,"asset":red}
    names = [tr("Previous","Anterior"),tr("Joint","Conjunto")]
    for i,name in enumerate(["7–8","21–22"]):
        offset = 4.65*i
        c.text(0,offset,"Línea "+name if es else "Line "+name,fontsize=7.6,fontweight="bold",va="center")
        for j,method in enumerate(("path","joint")):
            y0 = offset+1.46+j*1.62
            keys = list(range(i,36,2))
            points = [events[method,k]["status"] for k in keys]
            c.text(0,y0-.66,names[j],va="center")
            c.text(18.2,y0-.66,f'{points.count("exact")}/18',ha="right",va="center",fontweight="bold")
            c.scatter(np.arange(18)+.5,np.full(18,y0),c=[palette[v] for v in points],
                      marker="s",s=46,edgecolors="none")
    for pos,label,tint in [(0,tr("Exact","Exacto"),green),(6,tr("Miss","Omitido"),gray),
                           (12,tr("Wrong","Error"),red)]:
        c.scatter([pos+.4],[9.12],s=40,c=tint,marker="s")
        c.text(pos+1.15,9.12,label,fontsize=7,va="center")
    c.text(0,10.08,tr("One square per operating block.","Un cuadro por bloque de operación."),fontsize=6.9)
    if es:
        fig.savefig(OUT/"separacion.png",dpi=205)
    else:
        fig.savefig(OUT/"separation.pdf",metadata={"CreationDate":None,"ModDate":None})
    plt.close(fig)


if __name__=="__main__":
    with cli.parent.threadpool_limits(1):
        example = read()
        print("Example gate",example[1]["gate"])
        plot(example,False)
        plot(example,True)
