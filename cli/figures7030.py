"""Vector figures for an independent methods review. Read graded evidence only."""
import json
from pathlib import Path

import numpy as np
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor

ROOT = Path(__file__).resolve().parents[1]
D = ROOT/"reproducibility/seven_7030"
R = json.loads((D/"results.json").read_text(encoding="utf-8"))
W,H = 936,630
NAVY,TEAL,BLUE,RED,GRAY,PALE,AMBER = "#142F44","#007B70","#27589B","#AF402D","#496478","#EAF0F4","#B26B11"
NAMES = dict(p07="P07 70/30",previous="P07 anterior",atlas="P07 + atlas",gnn="GNN",tnn="Transformer",trees="ExtraTrees",abc="Atlas + ABC")
ORDER = ["p07","previous","tnn","gnn","trees","atlas"]
CL = ["Falla","Línea","Torque","Carga","Pérdida","Mixto","Sesgo"]
pdf = Canvas(str(D/"defensa.pdf"),pagesize=(W,H),invariant=1)
pdf.setTitle("P07 | Siete clases, ocho PMU y transferencia")
pdf.setAuthor("P07")


def text(x,y,s,size=12,bold=False,color=NAVY,align="left"):
    name = "Helvetica-Bold" if bold else "Helvetica"
    s = str(s)
    width = pdf.stringWidth(s,name,size)
    x -= width*{"left":0,"mid":.5,"end":1}[align]
    if x<0 or x+width>W:
        raise ValueError(s)
    pdf.setFillColor(HexColor(color))
    pdf.setFont(name,size)
    pdf.drawString(x,H-y,s)


def rect(x,y,w,h,color):
    pdf.setFillColor(HexColor(color))
    pdf.rect(x,H-y-h,w,h,fill=1,stroke=0)


def line(x,y,x2,y2,color=PALE,width=1):
    pdf.setStrokeColor(HexColor(color))
    pdf.setLineWidth(width)
    pdf.line(x,H-y,x2,H-y2)


def begin(num,title,sub):
    rect(0,0,W,5,TEAL)
    text(40,35,"P07     /     IEEE-39     /     OCHO PMU",10,True,TEAL)
    text(895,35,f"DEFENSA METODOLÓGICA     {num:02d} / 06",10,True,GRAY,"end")
    text(40,75,title,25,True)
    text(40,99,sub,12,False,GRAY)
    line(40,115,896,115)


def end(note,detail):
    line(40,552,896,552)
    text(40,575,note,11,True)
    text(40,595,detail,10,False,GRAY)
    text(40,616,"12 DIC 2026    /    P07    /    Resultados de registro completo    /    reproducibility/seven_7030/results.json",8,True,GRAY)
    pdf.showPage()


def table(x,y,width,columns,rows,h=29,highlight=0):
    first,*rest = columns
    right = np.linspace(x+width*.36,x+width-12,len(rest))
    text(x+8,y,first,10,True,GRAY)
    for a,b in zip(right,rest):
        text(a,y,b,10,True,GRAY,"end")
    for k,row in enumerate(rows):
        yy = y+10+k*h
        if k==highlight:
            rect(x,yy,width,h,"#DFF3EF")
        elif k%2:
            rect(x,yy,width,h,"#F4F7FA")
        text(x+8,yy+h*.68,row[0],11,True)
        for a,b in zip(right,row[1:]):
            text(a,yy+h*.68,b,12,k==highlight,TEAL if k==highlight else NAVY,"end")


def pct(v):
    return f"{v*100:.1f} %".replace(".",",")


def main():
    test = R["test"]["metrics"]
    p = test["p07"]
    begin(1,"¿Cuántos eventos se resuelven de principio a fin?",
          "Prueba nueva de ANDES con catálogo conocido. Se exige inicio dentro de ocho muestras, clase y activo completos.")
    text(40,145,"80 bloques independientes de nueve registros",13,True)
    for left,n,name,color in [(0,46,"Ajuste",TEAL),(46,10,"Calibración",GRAY),(56,24,"Prueba",BLUE)]:
        a = 40+856*left/80
        b = 856*n/80
        rect(a,158,b-2,30,color)
        text(a+b/2,178,f"{name}   {n}",11,True,"#FFFFFF","mid")
    text(40,210,"70 % de desarrollo",11,True,TEAL)
    text(640,210,"30 % reservado",11,True,BLUE)
    text(40,243,f'{p["scheduled"]} eventos previstos    /    {p["usable"]} observables    /    {p["failed_files"]} archivos sin convergencia',14,True)
    rows = [[NAMES[a],m["matched"],m["correct_class"],m["exact"],m["missed"],m["extra"],pct(m["f1_observed"])]
            for a in ORDER for m in [test[a]]]
    table(40,275,856,["Método","A tiempo","Clase","Completo","Omitidos","Extra","F1 válido"],rows,34)
    text(40,520,'Ambas versiones de P07 acertaron los 312 eventos. La nueva no mejora la anterior en este catálogo.',13,True)
    end("Las omisiones excluyen los fallos de simulación. El resultado sobre lo programado los conserva en el denominador.",
        "F1 válido = dos veces los aciertos completos dividido por la suma de eventos observables y llamadas emitidas.")
    begin(2,"¿Cuánta evidencia hay de una mejora?",
          "Diferencia en aciertos completos frente a cada lector. La unidad de remuestreo es el bloque de nueve archivos.")
    pairs = R["test"]["paired"]
    span = max(5,max(abs(k) for row in pairs.values() for k in row["interval"]))
    span = int(np.ceil(span/5)*5)
    def axis(k):
        return 354+176*k/span
    for value in np.linspace(-span,span,5):
        line(axis(value),168,axis(value),389,GRAY if value==0 else PALE)
        text(axis(value),411,f"{value:g}",10,False,GRAY,"mid")
    for x,s in [(40,"P07 frente a"),(554,"Ganancia [IC]"),(699,"G / E / P"),(829,"p ajustada")]:
        text(x,150,s,10,True,GRAY)
    for k,arm in enumerate(["previous","tnn","gnn","trees"]):
        v = pairs[arm]
        y = 196+55*k
        a,b = map(int,v["interval"])
        color = TEAL if a>0 else BLUE
        text(40,y+4,NAMES[arm],12,True)
        line(axis(a),y,axis(b),y,color,3)
        for value in (a,b):
            line(axis(value),y-5,axis(value),y+5,color,2)
        rect(axis(v["gain"])-5,y-5,10,10,color)
        text(554,y+4,f'{v["gain"]:+d}  [{a}, {b}]',12,True,color)
        text(699,y+4,f'{v["wins"]} / {v["ties"]} / {v["losses"]}',12)
        text(830,y+4,format(v["holm_p"],".3g"),12)
    text(40,455,"G / E / P cuenta los bloques que P07 gana, empata o pierde frente al otro lector.",12,True)
    text(40,480,"El intervalo estima la diferencia total. La prueba de signos contrasta el sentido del cambio entre bloques sin empate.",11)
    text(40,504,"Una mayor cantidad de aciertos puede coexistir con más alarmas extra. Ambas condiciones importan.",11)
    end("Intervalos percentiles del 95 % con 10 000 remuestreos pareados. Pruebas bilaterales de signos con ajuste de Holm.",
        "Los intervalos son descriptivos. La versión con atlas utiliza referencias adicionales y se evalúa por separado.")
    begin(3,"¿Qué clases fallan y qué sucede al perder una PMU?",
          "Cada celda muestra aciertos completos por clase en registros disponibles. Los ensayos sin un terminal se leen aparte.")
    rows = [[NAMES[a],*[test[a]["by_class"][str(k)]["exact"] for k in range(1,8)]] for a in ORDER]
    table(40,142,856,["Método",*CL],rows+[["Disponibles",*[p["by_class"][str(k)]["n"] for k in range(1,8)]]],24)
    text(40,353,"Retirada de un terminal durante todo el archivo",14,True)
    for col,view in enumerate(("without29","without39")):
        vals = R[view]["metrics"]
        x = 40+col*441
        n = vals["p07"]["usable"]
        text(x,377,f"Sin PMU{view[-2:]}   /   {n} eventos físicos",11,True,GRAY)
        for i,a in enumerate(ORDER):
            y = 393+i*24
            text(x,y+9,NAMES[a],10,True)
            rect(x+94,y,196,10,PALE)
            rect(x+94,y,196*vals[a]["exact"]/n,10,TEAL if i==0 else BLUE)
            text(x+304,y+9,f'{vals[a]["exact"]} aciertos',10)
            text(x+410,y+9,f'+{vals[a]["extra"]}',10,True,RED if vals[a]["extra"] else GRAY,"end")
    end("El signo + indica llamadas extra. Las dos retiradas utilizan los mismos bloques y excluyen clases instrumentales y mixtas.",
        "Las pérdidas permanentes prueban la sensibilidad a la cobertura espacial. No equivalen a dos nuevas poblaciones.")
    begin(4,"¿Qué se pierde al ampliar el catálogo de ANDES?",
          "Panel histórico de 555 archivos, con duraciones y condiciones de planta distintas. Se conserva el criterio de ocho muestras.")
    vals = R["andes555"]["metrics"]
    n = vals["p07"]["usable"]
    support = vals["p07"]["covered_assets"]
    text(40,152,f"{support} eventos con activo del catálogo de aprendizaje   /   {n-support} fuera de él",15,True)
    rows = [[NAMES[a],v["matched"],v["correct_class"],v["exact_covered"],v["exact_other"],v["exact"],v["extra"]]
            for a in ORDER for v in [vals[a]]]
    table(40,188,856,["Método","A tiempo","Clase","Dentro","Fuera","Completo","Extra"],rows,30)
    text(40,411,"Aciertos completos por clase",13,True)
    for i,a in enumerate(["p07","atlas","tnn"]):
        y = 455+27*i
        text(40,y,NAMES[a],11,True)
        for j,label in enumerate(CL):
            k = vals[a]["by_class"][str(j+1)]
            x = 220+99*j
            if not i:
                text(x,433,label,10,True,GRAY,"mid")
            text(x,y,f'{k["exact"]}/{k["n"]}',11,True,TEAL if i==0 else NAVY,"mid")
    end("Dentro y fuera cuentan aciertos completos según el catálogo común de entrenamiento. El atlas añade 104 firmas de inicio.",
        "El desempeño de transferencia se informa por separado. El panel histórico se había estudiado antes de esta prueba.")
    begin(5,"RAW0001, episodio por episodio",
          "Registro de competición de 89,66 minutos. Reproducción histórica sobre ocho CSV sincronizados, sin leer Event al predecir.")
    raw = R["raw"]
    arms = ORDER+["abc"]
    for j,arm in enumerate(arms):
        text(263+95*j,147,NAMES[arm],10,True,GRAY,"mid")
    labels = raw["events"]["p07"]
    for i,e in enumerate(labels):
        y = 160+i*24
        sec = e["onset"]/30
        text(40,y+14,f"{int(sec//60):02d}m {int(sec%60):02d}s",10,False,GRAY)
        site = str(e["i"]) if e["code"]!=2 else f'{e["i"]}-{e["j"]}'
        if e["code"]==6:
            site += " + "+e["pmu"]
        label = {3:"Generación",7:"Corrupción"}.get(e["code"],CL[e["code"]-1])
        text(100,y+14,label+" "+site,10,True)
        for j,arm in enumerate(arms):
            a = raw["events"][arm][i]
            status = 3 if a["exact"] else 2 if a["call"].get("code")==a["code"] else 1 if a["call"] else 0
            x = 263+95*j
            rect(x-45,y,90,21,[PALE,"#FFECD6","#DAE8F9","#DBF1EB"][status])
            text(x,y+14,["Omisión","Tiempo","Clase","Completo"][status],10,True,[GRAY,AMBER,BLUE,TEAL][status],"mid")
    for i,(key,s) in enumerate([("exact","Completos / 12"),("extra","Llamadas extra")]):
        text(40,472+i*22,s,11,True)
        for j,a in enumerate(arms):
            text(263+95*j,472+i*22,raw["metrics"][a][key],12,True,NAVY,"mid")
    text(40,528,"Tiempo = inicio dentro de tolerancia. Clase = además tipo correcto. Completo = también el activo o ambos activos.",11)
    end("El episodio de generación y su combinación con PMU29 se puntúan por separado siguiendo la guía del registro.",
        "Atlas + ABC usa información adicional de secuencia negativa y cero para la clase 7. Las doce etiquetas no son doce ensayos independientes.")
    begin(6,"¿Qué confunde el lector al cambiar de escenario?",
          "Matrices de la prueba histórica ANDES. Las filas indican la clase de referencia y las columnas la clase predicha.")
    for i,arm in enumerate(["p07","atlas"]):
        x = 40+i*446
        text(x,150,NAMES[arm],14,True)
        cm = np.asarray(vals[arm]["confusion"])
        for j in range(8):
            text(x+94+j*41,179,str(j) if j else "Om.",10,True,GRAY,"mid")
        for j,name in enumerate(["Extra",*CL]):
            y = 189+j*33
            text(x,y+20,f"{j}  {name}",10,True,GRAY)
            for k in range(8):
                n = int(cm[j,k])
                color = PALE if not n else (TEAL if k==j else (RED if n>=50 else "#F9DBCC"))
                rect(x+74+41*k,y,39,31,color)
                if n:
                    text(x+94+41*k,y+20,n,11,True,"#FFFFFF" if color in (TEAL,RED) else RED,"mid")
    text(40,481,"La diagonal cuenta clases correctas, incluso si el activo está equivocado. Om. indica omisión. Las celdas vacías valen cero.",11)
    text(40,511,"El atlas reduce las omisiones de falla de 111 a 36 y las de línea de 113 a 11.",13,True)
    text(40,531,"El torque sigue concentrando 133 de las 169 alarmas adicionales del atlas.",12,True,RED)
    end("El panel contiene 411 de 420 eventos físicos con duraciones distintas de las usadas para los cuatro tipos de intervención.",
        "El cambio de duración coincide con cambios de planta y de fuente. Este panel no permite separar sus efectos causales.")
    pdf.save()


if __name__=="__main__":
    main()
