"""Regenerate the compact Spanish results tables and the prospective separation plot."""
from collections import Counter
from pathlib import Path
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

DEST=Path(__file__).resolve().parents[1]/"reproducibility/minimax_sites"


def main():
    lock=json.loads((DEST/"estimator.json").read_text())
    result=json.loads((DEST/"results.json").read_text())
    summary={(r["context"],r["pair"]):r for r in result["summary"]}
    contexts=("isolated","bus8")
    pairs=list(lock["contexts"]["isolated"]["pairs"])
    labels=("Falla aislada","Carga previa en BUS8")
    text=["# Pronósticos congelados y resultados","",
          "Se evaluaron 15 pares en dos contextos. Cada celda corresponde a 16 lecturas, ocho por fuente verdadera. "
          "Los registros y perturbaciones se comparten entre comparaciones de un mismo bloque. El margen de 3,2897 se fijó antes de generar la prueba.","",
          "| Contexto | Pares con decisión única / 15 | Únicas correctas | Únicas erróneas | Dos barras | Cobertura | Centro físico correcto | Centroide correcto |",
          "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name,c in zip(labels,contexts):
        rows=[summary[c,p] for p in pairs]
        vals=[sum(r.get(k,0) for r in rows) for k in ("single_correct","single_wrong","multiple","covered","nominal_correct","centroid_correct")]
        text.append(f"| {name} | {sum(r['forecast']=='single' for r in rows)}/15 | "+" | ".join(map(str,vals))+" |")
    text.extend(["","Las decisiones de dos barras incluyen ambas fuentes por construcción. La cobertura y el número de ubicaciones únicas responden a preguntas diferentes. Los dos controles están obligados a elegir un sitio.","",
                 "| Sitios | Distancia aislada | Aislada, pronóstico y aciertos únicos | Distancia tras BUS8 | Tras BUS8, pronóstico y aciertos únicos |",
                 "|---|---:|---|---:|---|"])
    for p in pairs:
        cols=[]
        for c in contexts:
            pair=lock["contexts"][c]["pairs"][p]
            r=summary[c,p]
            gap=f"{pair['lower']:.4g}–{pair['upper']:.4g}"
            action=f"Una, {r.get('single_correct',0)}/16" if r["forecast"]=="single" else "Ambas"
            cols.extend([gap,action])
        text.append("| "+" | ".join([p,*cols])+" |")
    text.extend(["","## Radios por barra y contexto","",
                 "| Barra | Radio aislada | Medias de prueba dentro / 8 | Radio tras BUS8 | Medias de prueba dentro / 8 |",
                 "|---|---:|---:|---:|---:|"])
    for b in lock["contexts"]["isolated"]["sites"]:
        cols=[]
        for c in contexts:
            rows=[r for r in result["records"] if r["context"]==c and r["bus"]==int(b)]
            cols.extend([f"{lock['contexts'][c]['sites'][b]['radius']:.3f}",str(sum(r["inside"] for r in rows))])
        text.append("| "+" | ".join([b,*cols])+" |")
    num_gap=max(p["upper"]-p["lower"] for model in lock["contexts"].values() for p in model["pairs"].values())
    ambiguous=[r for r in result["contrasts"] if r.get("multiple")]
    clocks=Counter(r["onset_error"] for r in result["records"])
    ratios=[]
    for c in contexts:
        values=[]
        for s in lock["contexts"][c]["sites"].values():
            bias=np.subtract(s["centroid"],s["center"])
            values.append(np.linalg.norm(np.linalg.solve(s["axes"],bias))/s["radius"])
        ratios.append((min(values),max(values)))
    text.extend(["",f"El mayor ancho numérico del intervalo de distancia fue {num_gap:.3g}. "
                 f"En las {len(ambiguous)} lecturas con ambas barras, el centro físico nominal habría acertado "
                 f"{sum(r['nominal_correct'] for r in ambiguous)} y el centroide {sum(r['centroid_correct'] for r in ambiguous)}. "
                 f"Desfase del inicio estimado respecto de la orden ANDES, en reportes (desfase, cantidad): {sorted(clocks.items())}.","",
                 "Como diagnóstico posterior, medimos la distancia del centro físico al centroide de calibración "
                 "en las mismas coordenadas que definen el radio. Según la barra, ese desplazamiento alcanza "
                 f"entre {100*ratios[0][0]:.1f} % y {100*ratios[0][1]:.1f} % del radio en falla aislada y "
                 f"entre {100*ratios[1][0]:.1f} % y {100*ratios[1][1]:.1f} % tras BUS8. "
                 "Ampliar un elipsoide centrado en la predicción física para cubrir ese sesgo amplía también "
                 "el conjunto en direcciones donde el desplazamiento medio apenas lo requiere.","",
                 "![Separación por par y por historia previa](distances.png)",""])
    (DEST/"results.md").write_text("\n".join(text),encoding="utf-8")
    fig,ax=plt.subplots(figsize=(8.2,5),layout="constrained")
    y=np.arange(len(pairs))
    for offset,c,label,color,marker in zip((-.14,.14),contexts,labels,("#006D77","#AA4E22"),("o","s")):
        lower=[lock["contexts"][c]["pairs"][p]["lower"] for p in pairs]
        ax.scatter(lower,y+offset,c=color,marker=marker,s=27,label=label,zorder=3)
    ax.axvline(lock["threshold"],ls="--",lw=1.4,color="#4B4B4B",label="Umbral de decisión única")
    ax.set_xscale("symlog",linthresh=3)
    ax.set_xlim(-.18,1050)
    ax.set_xticks([0,1,lock["threshold"],10,100,700],labels=["0","1","3,29","10","100","700"])
    ax.set(yticks=y,yticklabels=[p.replace("-","–") for p in pairs],xlabel="Separación certificada en unidades de ruido",
           ylabel="Par de barras",title="Distancias calculadas antes de generar los registros de prueba")
    ax.invert_yaxis()
    ax.grid(axis="x",alpha=.22)
    ax.legend(frameon=False,fontsize=8)
    fig.savefig(DEST/"distances.png",dpi=155)
    plt.close(fig)


if __name__=="__main__":
    main()
