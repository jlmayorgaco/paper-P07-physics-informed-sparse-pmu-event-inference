"""Standalone Spanish companion for the matched plant study. No remote assets or scripts."""
from cli.plant_report import load, NAMES, OUT, f1, exp
import html

LABELS = ["Falla en barra","Apertura de línea","Pulso de torque","Cambio de carga","Pérdida de PMU",
          "Torque y pérdida","Sesgo de magnitud"]
CONDITIONS = {"joint":"Cambio conjunto","nominal":"Nominal","inertia":"Inercias","control":"Controles","load":"Cargas ZIP"}
NOTE = {
    "joint":"Cambian juntos los parámetros de las máquinas, los controles y la respuesta de las cargas al voltaje.",
    "nominal":"Parámetros del modelo original, con registros nuevos. Es la referencia pareada del ensayo.",
    "inertia":"Cada máquina tiene una variación de inercia entre el 10 y el 20 % en uno de los dos sentidos.",
    "control":"Cambian el regulador de velocidad, el excitador y el estabilizador. Las inercias y la ley de carga se conservan.",
    "load":"La demanda depende del voltaje. El cambio programado de carga altera y restaura las componentes de potencia, corriente e impedancia."
}
METHODS = {**NAMES,"scaled":"P07","fixed":"Equilibrio fijo","profile":"Amplitud común","multiscale":"GNN multiescala"}
CSS = """
*{box-sizing:border-box}body{margin:0;background:#f5f6f2;color:#172e36;
font:16px/1.48 "Segoe UI",Arial,sans-serif;font-variant-numeric:tabular-nums}
main{width:min(1080px,94vw);margin:auto;padding:32px 0}h1,h2,p{margin:0 0 12px}
h1{font-size:clamp(28px,4.6vw,44px);font-weight:620;line-height:1.12;letter-spacing:-.028em}
h2{font-size:20px;line-height:1.25;letter-spacing:-.02em}
small,.note{font-size:14px;color:#4b636c}header{border-top:4px solid #117166;padding:14px 0}
.kicker{letter-spacing:.11em;color:#17655e;text-transform:uppercase;font-size:13px;font-weight:700}
nav{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:18px}
label{padding:8px 15px;background:white;border-radius:5px;border:1px solid #c8d6d3;cursor:pointer}
input{position:absolute;opacity:0;pointer-events:none}section{display:none}
label:hover{background:#e2f1ee}article{margin:16px 0;padding:19px 24px;background:#fff;border:1px solid #d7e2df;border-radius:7px}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:18px 0}
.metrics div{border-left:2px solid #2a8076;padding-left:14px}
strong{display:block;font-size:clamp(24px,3vw,34px);font-weight:620;line-height:1.2;color:#05564e}
.row{display:grid;grid-template-columns:1.2fr 1fr;gap:15px}
.row article{min-width:0;margin:0}
.scroll{overflow:auto}table{width:100%;font-size:14px;border-collapse:collapse;white-space:nowrap}
td,th{padding:8px 9px;border-bottom:1px solid #e1e8e6;text-align:right}td:first-child,th:first-child{text-align:left;padding-left:3px}
th{font-weight:600;color:#496069}tr.best{background:#e3f3ef;color:#064f49;font-weight:700}
td.rate{min-width:132px;position:relative}td.rate b{display:block;width:100%;background:#e3eae8;height:4px;border-radius:3px;margin-top:4px}
td.rate i{display:block;height:100%;background:#246d80;border-radius:3px}.best .rate i{background:#087766}
footer{margin-top:20px;padding:16px 0;border-top:1px solid #becdc9}
details{margin:14px 0}summary{cursor:pointer;font-weight:600}details p{margin-top:9px}
@media(max-width:810px){.row{grid-template-columns:1fr}.metrics{grid-template-columns:1fr 1fr}article{padding:15px 12px}main{padding-top:16px}label{font-size:14px;padding:6px 10px}}
@media print{nav{display:none}body{background:white;font-size:12px}article{break-inside:avoid}}
"""
for tag in CONDITIONS:
    CSS += f"""#{tag}:checked~section.{tag}{{display:block}}
#{tag}:checked~nav label[for="{tag}"]{{background:#0b5e57;color:white;border-color:#0b5e57}}
#{tag}:focus-visible~nav label[for="{tag}"]{{outline:3px solid #ac7511}}"""


def pct(v,sign=False):
    return (f"{v:+.2f}" if sign else f"{v:.2f}").replace(".",",")


def table(head,rows):
    return '<div class="scroll"><table><thead><tr>'+''.join(f'<th scope="col">{v}</th>' for v in head)+\
           '</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'


def tr(seq,highlight=False):
    cls = ' class="best"' if highlight else ""
    return f"<tr{cls}>"+''.join(f'<td>{v}</td>' for v in seq)+"</tr>"


def section(k,r):
    ms = r["metrics"][k]
    m = ms["scaled"]
    n = len(m["blocks"])
    scope = "Comparación principal" if k=="joint" else ("Referencia pareada" if k=="nominal" else "Análisis descriptivo")
    parts = [f'<section class="{k}"><p class="kicker">{scope} · {n} bloques · {m["records"]} registros</p><p>{NOTE[k]}</p>']
    stats = [("P07 · F1 conjunto",pct(100*m["f1_observed"])+" %"),("Diagnósticos exactos",f'{m["exact"]}/{m["scheduled"]}'),
             ("Llamadas extra",m["extra"]),("BUS36 · exactos",f'{m["sites"]["36"][3]}/{m["sites"]["36"][0]}')]
    parts.append('<div class="metrics">'+''.join(f'<div><small>{name}</small><strong>{v}</strong></div>' for name,v in stats)+'</div>')
    lines = []
    for method in sorted(ms,key=lambda j:-ms[j]["f1_observed"]):
        v = ms[method]
        f = f1(v,n)
        ref = f1(r["metrics"]["nominal"][method],n)
        title = html.escape(METHODS[method])
        lines.append(tr([title,v["matched"],v["correct_class"],v["exact"],v["extra"],
                         pct(f)+" %",pct(f-ref,True) if k!="nominal" else "—"],method=="scaled"))
    parts.append('<article><h2>Comparación con las mismas mediciones</h2>'+table(
        ["Método","Tiempo","Clase","Exactos","Extra","F1 conjunto","Δ nominal (pp)"],lines))
    parts.append(f'<small>La diferencia usa los mismos {n} bloques nominales. El F1 conjunto exige tiempo, clase y todos los activos.</small>')
    if k=="joint":
        lines = []
        for method in exp.PRIMARY:
            d = r["contrasts"]["joint"][method]
            interval = f'{pct(100*d["lo"])} a {pct(100*d["hi"])}'
            lines.append(tr([METHODS[method],pct(100*d["delta"],True),interval,
                            f'{d["extras"]:+d}',"Sí" if d["win"] else "No"]))
        parts.append('<details open><summary>Ventaja de P07 sobre cada comparador principal</summary>'+table(
            ["Comparador","Δ F1 (pp)","Intervalo 98,33 %","Δ extra","Cumple"],lines)+
            '<small>Se exige un límite inferior positivo y tantas o menos llamadas extra. Los intervalos ajustan por tres comparaciones.</small></details>')
    parts.append('</article><div class="row"><article><h2>P07 por clase</h2>')
    lines = []
    for c,label in enumerate(LABELS,1):
        v = m["by_class"][str(c)]
        rate = 100*v["exact"]/v["n"]
        line = tr([label,v["hit"],v["correct"],f'{v["exact"]}/{v["n"]}'])
        lines.append(line)
    parts.append(table(["Evento","Tiempo","Clase","Exactos"],lines))
    parts.append('<p class="note">Las etiquetas mixtas exigen acertar tanto el generador como la PMU que dejó de informar.</p></article><article><h2>P07 por generador</h2>')
    lines = []
    for bus,v in m["sites"].items():
        if not v[0]:
            continue
        p = v[3]*100/v[0]
        lines.append(f'<tr><td>BUS{bus}</td><td>{v[3]}/{v[0]}</td><td class="rate">{pct(p)} %<b><i style="width:{p:.4f}%"></i></b></td></tr>')
    parts.append(table(["Generador","Exactos","Tasa"],lines))
    parts.append('</article></div></section>')
    return ''.join(parts)


def run():
    r,_,_ = load()
    options = ''.join(f'<input type="radio" name="plant" id="{tag}" '+('checked' if tag=="joint" else '')+
                      '>' for tag in CONDITIONS)
    nav = '<nav aria-label="Condición de la planta">'+''.join(
        f'<label for="{tag}">{v}</label>' for tag,v in CONDITIONS.items())+'</nav>'
    text = f"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>P07 · Robustez ante cambios de planta</title><style>{CSS}</style><main>
<header><p class="kicker">P07 · IEEE 39 · Ocho PMU · ANDES</p>
<h1>¿Qué cambia al variar la planta?</h1>
<p>Diagnóstico forense de siete clases. Los lectores usan los mismos pesos, umbrales y firmas físicas en todas las condiciones.</p></header>
{options}{nav}{''.join(section(tag,r) for tag in CONDITIONS)}
<footer><p>Tiempo cuenta correspondencias dentro de ocho reportes. Clase añade el tipo correcto. Exactos exige también la ubicación. Una llamada en el instante correcto pero en una barra errónea pierde el acierto y no cuenta como extra.</p>
<p class="note">Los clasificadores aprendidos comparten el localizador físico de P07. La comparación usa una red y una configuración de PMU fijas. BUS36 se excluyó del ajuste y de la calibración. Los bloques comparten condiciones y ruido entre métodos. Las variantes de medición derivan de trayectorias comunes.</p>
<small>Protocolo 0b323e3 · 50 000 remuestreos de bloques completos · Estudio retrospectivo, sin garantía de latencia</small></footer></main></html>"""
    (OUT/"comparison.html").write_text(text,encoding="utf8")


if __name__=="__main__":
    run()
