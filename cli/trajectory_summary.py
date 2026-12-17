"""Block-by-block descriptive plot for the paired 39 challenge, separate from the main score."""
import csv
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle
from cli.trajectory_report import OUT


def summary():
    with (OUT/"events.csv").open(encoding="utf8",newline="") as fp:
        events = list(csv.DictReader(fp))
    with (OUT/"mechanism.csv").open(encoding="utf8",newline="") as fp:
        line = {int(r["block"]):int(r["eligible"]) for r in csv.DictReader(fp)
                if r["family"]=="after_line"}
    cases = {(r["method"],r["family"],int(r["block"])):r["status"]
             for r in events if r["panel"]=="challenge" and r["event"]!="2"}
    assert len(cases)==324 and len(line)==36
    ink = "#162f43"
    colors = {"exact":"#096e72","miss":"#d8e2e8","asset":"#bc4826","family":"#e5a239"}
    fig,ax = plt.subplots(figsize=(10,5.5))
    fig.subplots_adjust(left=.02,right=.98,top=.99,bottom=.02)
    ax.set_xlim(-11.2,41)
    ax.set_ylim(16.6,-3.4)
    ax.axis("off")
    def label(x,y,value,size=10,bold=False,align="left",color=ink):
        ax.text(x,y,value,ha=align,va="center",weight="bold" if bold else "normal",fontsize=size,color=color)
    label(-11,-2.6,"BUS39   /   Diagnóstico del pulso de torque en cada bloque",16,True)
    label(-11,-1.55,"Cada columna conserva la planta, el pulso y el ruido. El acierto exige tiempo, clase y ubicación.",10)
    label(40.5,-.5,"Exactos",10,True,"right")
    for b in range(36):
        if b%5==0:
            label(b+.45,-.5,str(b),8,False,"center")
    for g,(family,title) in enumerate((("alone","Pulso aislado"),("loss39","Pulso y pérdida de PMU39"),
                                       ("after_line","Pulso tras reconexión"))):
        y = g*4.5
        label(-11,y+.25,title,11,True)
        for j,(key,name) in enumerate((("AF","Anterior (AF)"),("seven","AF + 7 ángulos"),("path","AF + 8 ángulos*"))):
            count = 0
            for b in range(36):
                status = cases[key,family,b]
                count += status=="exact"
                ax.add_patch(Rectangle((b,y+j+1),.89,.8,color=colors[status],lw=0))
            label(-11,y+j+1.39,name,9,j==2)
            label(40.5,y+j+1.39,f"{count}/36",10,j==2,"right")
    for j,(status,name) in enumerate((("exact","Exacto"),("miss","Omitido"),("asset","Error de sitio"),("family","Error de clase"))):
        x = -11+11*j
        ax.add_patch(Rectangle((x,13.7),.9,.63,color=colors[status],lw=0))
        label(x+1.35,14,name,9)
    label(-11,15.1,"* El ajuste usa los ángulos disponibles. Al perder PMU39 quedan siete. La prueba mixta exige identificar también la PMU.",8.5)
    label(-11,15.9,f"Tras la reconexión, la búsqueda adicional admitió ventanas cerca del inicio en {sum(v>0 for v in line.values())} de 36 bloques.",8.5)
    fig.savefig(OUT/"bloques39.png",dpi=145)
    plt.close(fig)


if __name__=="__main__":
    summary()
