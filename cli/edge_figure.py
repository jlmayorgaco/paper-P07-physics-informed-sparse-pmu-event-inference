"""One cell per block. All misses and late declarations remain visible."""
import csv
import json
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Patch

OUT = Path(__file__).resolve().parents[1]/"reproducibility/edge_shift"
METHODS = ["joint","average","endpoints"]
NAMES = ["Inicio y duración","Duración promediada","Dos extremos"]
INK,GRAY,TEAL,ORANGE,RED = "#102C46","#DAE3EA","#007C70","#DF9826","#C4442F"


def rows():
    with (OUT/"events.csv").open(encoding="utf8",newline="") as fp:
        selected = [r for r in csv.DictReader(fp) if r["panel"]=="challenge" and
                    r["post"]=="1" and r["method"] in METHODS]
    data = {(r["method"],int(r["block"])):r for r in selected}
    assert len(data)==108
    raw = json.loads((OUT/"audit.json").read_text(encoding="utf8"))
    for x in raw["extras"]:
        if x["panel"]=="challenge" and x["family"]=="line39" and x["method"] in METHODS:
            r = data[x["method"],x["block"]]
            r["extra"] = True
            if x["call"]["code"]==3 and r["dt"]=="":
                r["dt"] = x["call"]["onset"]-int(r["onset"])
                if "end" in x["call"]:
                    r["de"] = x["call"]["end"]-int(r["end"])
    return data,raw["summary"]


def make():
    data,summary = rows()
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"text.color":INK,
                         "xtick.color":INK,"ytick.color":INK,"axes.labelcolor":INK,
                         "axes.spines.top":False,"axes.spines.right":False,
                         "axes.spines.left":False,"axes.spines.bottom":False})
    fig = plt.figure(figsize=(12,7.5))
    held = json.loads((OUT/"protocol.json").read_text(encoding="utf8"))["exclusion"]["held"]
    title = "BUS39 después de reconectar la línea "+held.removeprefix("LINE").replace("-","–")
    fig.text(.047,.928,title,weight="bold",fontsize=21)
    fig.text(.047,.883,"36 pares nuevos de ANDES   /   8 PMU   /   30 reportes por segundo   /   "
             "Línea excluida del ajuste",fontsize=11)
    a = fig.add_axes([.215,.635,.605,.163])
    a.set_xlim(-.5,35.5)
    a.set_ylim(2.48,-.5)
    a.set_xticks([])
    a.set_yticks(range(3),NAMES)
    a.tick_params(length=0,pad=10)
    fig.text(.863,.811,"Ambos",ha="center",fontsize=10,weight="bold")
    fig.text(.928,.811,"Extras",ha="center",fontsize=10,weight="bold")
    for y,key in enumerate(METHODS):
        seq = [data[key,i] for i in range(36)]
        value = summary["challenge"][key]
        count = sum(r["both"]=="1" for r in seq)
        assert count==value["by_family"]["line39"]["both"]
        for i,r in enumerate(seq):
            color = (RED if r.get("extra") else TEAL if r["both"]=="1" else
                     ORANGE if r["status"]!="miss" else GRAY)
            a.bar(i,.66,width=.84,bottom=y-.33,color=color)
        for pos,txt in [(1.07,f"{count}/36"),(1.18,str(value["extra"]))]:
            a.text(pos,y,txt,transform=a.get_yaxis_transform(),clip_on=False,ha="center",
                   va="center",weight="bold",fontsize=11)
    patches = [Patch(color=c,label=l) for c,l in [
        (TEAL,"Barra y dos tiempos"),(ORANGE,"Parcial o barra errónea"),
        (GRAY,"Sin alarma de torque"),(RED,"Alarma extra en el registro")]]
    fig.legend(handles=patches,loc="center",bbox_to_anchor=(.52,.585),ncol=4,
               frameon=False,columnspacing=1.4,handlelength=1.)
    fig.text(.047,.495,"Error temporal del estimador de dos extremos",fontsize=13,weight="bold")
    b = fig.add_axes([.092,.176,.862,.268])
    b.axhspan(-8,8,color="#DDF3EE",zorder=0)
    b.axhline(0,color="#8599AB",lw=1.1)
    limits = [-10,10]
    for j,(field,label,clr,marker) in enumerate([("dt","Inicio",INK,"o"),("de","Fin",TEAL,"D")]):
        xs,ys = [],[]
        for i in range(36):
            r = data["endpoints",i]
            if r[field]!="":
                xs.append(i+(j-.5)*.31)
                ys.append(int(r[field]))
            elif not j:
                b.text(i,0,"—",ha="center",va="center",color="#7E929F")
        limits.extend(ys)
        b.scatter(xs,ys,s=30,color=clr,label=label,marker=marker,zorder=3)
    b.legend(loc="lower right",ncol=2,bbox_to_anchor=(1,1.04),frameon=False)
    b.set_xlim(-.7,35.7)
    b.set_xticks(range(36),range(36),fontsize=8)
    b.set_ylim(min(limits)-1,max(limits)+1)
    b.set_yticks(sorted(set([-8,0,8]+[y for y in limits if y<-12 or y>12])))
    b.set_xlabel("Bloque de simulación",labelpad=8)
    b.set_ylabel("Error (reportes)")
    b.tick_params(length=0,pad=5)
    fig.text(.047,.060,"Cada columna superior representa un bloque. La franja inferior admite ±8 reportes por extremo. "
             "Un valor positivo indica retraso.",fontsize=9.8)
    fig.text(.047,.031,"En los dos controles, el fin se estima después de fijar el inicio y la barra. "
             "Los pulsos omitidos cuentan en el total de 36.",fontsize=9.8)
    fig.savefig(OUT/"extremos.png",dpi=146)
    plt.close(fig)


if __name__=="__main__":
    make()
