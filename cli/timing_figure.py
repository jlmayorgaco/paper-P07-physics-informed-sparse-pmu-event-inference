"""Spanish replication summary. Reads only the post-score summary and sealed ledger."""
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

OUT = Path(__file__).resolve().parents[1]/"reproducibility/timing_shift"


def plot():
    with (OUT/"diagnostics.csv").open(encoding="utf8",newline="") as fp:
        rows = list(csv.DictReader(fp))
    with (OUT/"events.csv").open(encoding="utf8",newline="") as fp:
        events = {(r["method"],int(r["block"])):r for r in csv.DictReader(fp)
                  if r["panel"]=="challenge" and r["event"]=="3"}
    assert len(rows)==36 and len(events)==108
    # Keep the randomized identifiers. Group by the two line schedules.
    rows.sort(key=lambda r:(r["line"]!="LINE7-8",int(r["block"])))
    x = np.arange(len(rows))
    labels = [int(r["block"]) for r in rows]
    assert all(int(r["candidate_site"])==39 for r in rows)
    s = np.array([float(r["score"]) for r in rows])
    c = np.array([float(r["control_score"]) for r in rows])
    assert (c<10.5).all()
    dark,teal,gray,red,pale = "#132F45","#007566","#728499","#BE4519","#E0E7ED"
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"text.color":dark,
                         "xtick.color":dark,"ytick.color":dark,"axes.labelcolor":dark,
                         "axes.spines.top":False,"axes.spines.right":False,
                         "axes.spines.bottom":False,"axes.spines.left":False})
    fig,(a,b) = plt.subplots(2,1,figsize=(12,7.8),gridspec_kw={"height_ratios":[1.12,1]})
    fig.subplots_adjust(top=.772,left=.085,right=.968,bottom=.133,hspace=.62)
    fig.text(.04,.938,"BUS39 tras la reconexión",fontsize=21,weight="bold")
    fig.text(.04,.89,"En los 36 registros con torque, la barra correcta ocupó el primer lugar. "
             "La hora de inicio decidió qué aciertos se conservaron.",fontsize=11)
    for axis in (a,b):
        axis.set_xlim(-.8,35.8)
        axis.axvline(17.5,color=gray,lw=.95,ls=":")
        axis.tick_params(length=0,pad=5)
        axis.grid(axis="y",color=pale,lw=.7,zorder=0)
        axis.set_axisbelow(True)
    a.set_title("1    ¿Hubo un segundo evento?",loc="left",fontsize=12,weight="bold",pad=16)
    a.set_ylim(-.5,30)
    a.set_yticks([0,5,10,15,20,25])
    a.set_ylabel("Puntuación máxima")
    a.set_xticks([])
    a.vlines(x,c,s,color="#B1C5CD",lw=1.4)
    a.scatter(x,c,color=gray,s=21,label="Solo maniobra",zorder=3)
    a.scatter(x,s,color=teal,s=28,label="Maniobra y torque",zorder=3)
    a.axhline(10.5,ls="--",lw=1.1,color=red,label="Umbral de 10,5")
    a.legend(loc="lower right",bbox_to_anchor=(1.01,1.037),ncol=3,frameon=False,handletextpad=.4)
    for i,line in [(8.5,"Línea 7–8"),(26.5,"Línea 21–22")]:
        a.text(i,27.6,line,ha="center",fontsize=10,weight="bold")
    b.set_title("2    ¿Cuándo empezó el torque?",loc="left",fontsize=12,weight="bold",pad=15)
    b.axhspan(-8,8,color="#E3F3F0",zorder=-1)
    b.set_ylim(-10,22)
    b.set_yticks([-8,0,8,16])
    b.set_ylabel("Error de inicio (reportes)")
    b.axhline(0,color=gray,lw=.8)
    b.set_xticks(x,labels,fontsize=8)
    b.set_xlabel("Bloque de simulación",labelpad=7)
    for i,r in enumerate(rows):
        dt = int(r["dt"])
        if r["gate"]=="accepted":
            b.scatter(i-.14,dt,s=36,facecolor="white",edgecolor=dark,lw=1.35,zorder=4)
        if r["average_gate"]=="accepted":
            dt2 = int(r["average_dt"])
            b.scatter(i+.14,dt2,s=30,marker="D",color=teal if abs(dt2)<=8 else red,zorder=5)
        elif r["gate"]=="accepted":
            b.scatter(i+.14,int(r["average_dt"]),s=38,marker="x",color=red,lw=1.6,zorder=5)
        else:
            b.text(i,-1,"—",ha="center",color=gray)
        for method,gate,field in [("joint","gate","dt"),("average","average_gate","average_dt")]:
            hit = r[gate]=="accepted" and abs(int(r[field]))<=8
            assert hit==(events[method,labels[i]]["status"]=="exact")
    handles = [Line2D([],[],marker=k,color=v,lw=0,mfc=f,ms=7,label=l) for k,v,f,l in
               [("o",dark,"white","Conjunto"),("D",teal,teal,"Promedio en plazo"),
                ("D",red,red,"Tardío"),("x",red,red,"Descartado")]]
    b.legend(handles=handles,ncol=4,loc="lower right",bbox_to_anchor=(1.01,1.03),
             frameon=False,handletextpad=.25,columnspacing=1.35)
    fig.text(.04,.028,"La franja admite ±8 reportes a 30 Hz. El bloque 15 quedó bajo el umbral. "
             "En el 19, el promedio redujo el retraso de 10 a 9 reportes.",fontsize=10)
    fig.savefig(OUT/"tiempos.png",dpi=155)
    plt.close(fig)


if __name__=="__main__":
    plot()
