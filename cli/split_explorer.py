"""Generate a standalone Spanish comparison from the sealed covariance trial."""
from cli.split_report import OUT,CELLS,LABELS,load,swaps

TYPES = ["Falla en barra","Apertura de línea","Torque","Cambio de carga","Pérdida de PMU",
         "Torque y pérdida","Sesgo de magnitud"]
DESC = dict(A="adaptativa",F="fija")
CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f6f6f2;color:#132e36;font:16px/1.47 'Segoe UI',Arial,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1080px;margin:auto;width:94vw;padding:28px 0 45px}
header{border-top:4px solid #106c62;padding:18px 0 10px}
h1,h2,h3,p{margin:0 0 10px}
h1{font-weight:620;font-size:clamp(28px,4.5vw,45px);letter-spacing:-.036em;line-height:1.1}
h2{font-size:20px;letter-spacing:-.02em}
h3{font-size:16px}
a{color:#076958;text-underline-offset:3px}
small,footer,p.note{font-size:14px;color:#45616b}
header p{max-width:880px}
.kicker{font-weight:700;text-transform:uppercase;letter-spacing:.11em;font-size:13px;color:#106c62}
input{opacity:0;position:absolute}
nav,.kpi{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
label{cursor:pointer;border:1px solid #b8cdcb;border-radius:6px;background:white;padding:11px 14px;font-size:14px}
label:hover{background:#e9f4f0}
label strong{display:block;font-size:18px}
label span{display:block}
article{padding:20px 22px;margin:17px 0;background:white;border-radius:7px;border:1px solid #d7e1e2;min-width:0}
section{display:none}
.kpi{margin:22px 0 16px}
.kpi div{border-left:3px solid #247a70;padding:0 12px}
.kpi b{display:block;font-size:clamp(24px,3.3vw,33px);color:#08564e;font-weight:630;line-height:1.2}
.row{display:grid;grid-template-columns:1.12fr 1fr;gap:16px}
.row article{margin:0}
.roll{overflow:auto}
table{border-collapse:collapse;width:100%;font-size:14px;white-space:nowrap}
th,td{padding:7px 9px;border-bottom:1px solid #e4eaeb;text-align:right}
td:first-child,th:first-child{text-align:left;padding-left:4px}
th{font-weight:600;color:#43616a}
tr.active{background:#e3f2ee;color:#055e52;font-weight:600}
.rate{width:30%}
.rate i{height:4px;background:#e8eeee;display:block;margin-top:4px}
.rate i i{height:100%;background:#2e7188;display:block;margin:0}
.note{margin-top:12px}
details{padding-top:12px}
summary{cursor:pointer;color:#12655a;font-weight:600;margin-bottom:10px}
footer{padding:16px 0;border-top:1px solid #c5d5d3;margin-top:18px}
@media(max-width:850px){.row{grid-template-columns:1fr}nav,.kpi{grid-template-columns:1fr 1fr}article{padding:14px}label{padding:9px}}
"""
for cell in CELLS:
    CSS += f"""#{cell}:checked~section.{cell}{{display:block}}
#{cell}:checked~nav label[for="{cell}"]{{background:#115e53;color:white;border-color:#115e53}}
#{cell}:focus-visible~nav label[for="{cell}"]{{outline:3px solid #b97522}}"""


def num(f,signed=False):
    return (f"{f:+.2f}" if signed else f"{f:.2f}").replace(".",",")


def row(parts,selected=False):
    return ('<tr class="active">' if selected else '<tr>')+''.join(f"<td>{v}</td>" for v in parts)+'</tr>'


def table(head,rows):
    return '<div class="roll"><table><thead><tr>'+''.join(f"<th>{q}</th>" for q in head)+\
           '</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'


def section(k,m,a):
    p = m[k]
    body = [f'<section class="{k}"><div class="kpi">']
    for title,value in (("F1 conjunto",num(100*p["f1_observed"])+" %"),("Exactos",f'{p["exact"]}/{p["scheduled"]}'),
                        ("Alarmas extra",p["extra"]),("BUS35 ↔ BUS36",swaps(a,k))):
        body.append(f'<div><small>{title}</small><b>{value}</b></div>')
    body.append('</div><div class="row"><article><h2>Siete clases</h2>')
    lines = []
    for j,tag in enumerate(TYPES,1):
        v = p["by_class"][str(j)]
        lines.append(row([tag,v["hit"],v["correct"],f'{v["exact"]}/{v["n"]}',v["extra"]]))
    body.append(table(["Evento","Tiempo","Clase","Exactos","Extra"],lines))
    body.append('<p class="note">Tiempo cuenta los inicios emparejados. Clase exige acertar también el tipo. En eventos mixtos, Exactos exige identificar tanto el generador como la PMU.</p></article>')
    body.append('<article><h2>Torque por contexto</h2>')
    lines = []
    for key,tag in (("isolated35","BUS35 aislado"),("isolated36","BUS36 aislado"),("line35","BUS35 tras cierre"),
                    ("line36","BUS36 tras cierre"),("mixed35","BUS35 mixto"),("mixed36","BUS36 mixto"),("other","Otros generadores")):
        n,h,c,g = p["contexts"][key]
        f = 100*g/n
        lines.append(f'<tr><td>{tag}</td><td>{g}/{n}</td><td class="rate">{num(f)} %<i><i style="width:{f:.3f}%"></i></i></td></tr>')
    body.append(table(["Contexto","Exactos","Acierto"],lines))
    body.append('<p class="note">BUS35 ↔ BUS36 cuenta pulsos atribuidos a la otra barra con el tipo de evento correcto.</p></article></div>')
    lines = []
    for case in CELLS:
        q = m[case]
        lines.append(row([case,DESC[case[0]],DESC[case[1]],q["matched"],q["correct_class"],q["exact"],q["extra"],
                          swaps(a,case),num(100*q["f1_observed"])+" %"],case==k))
    body.append('<article><h2>Qué cambia al separar las decisiones</h2>'+table(
        ["Regla","Detección","Ubicación","Tiempo","Clase","Exactos","Extra","Cruces 35/36","F1 conjunto"],lines))
    body.append('<p class="note">Cambiar solo la segunda letra conserva exactamente los tiempos, clases y alarmas extra. El F1 conjunto exige acertar tiempo, clase y ubicación.</p></article></section>')
    return ''.join(body)


def run():
    r,a,s = load()
    m = r["metrics"]
    controls = []
    for k,label in LABELS.items():
        if k+"_F" not in m:
            continue
        p,q = m[k],m[k+"_F"]
        controls.append(row([label,p["matched"],p["extra"],p["exact"],q["exact"],
                             num(100*p["f1_observed"])+" %",num(100*q["f1_observed"])+" %"]))
    planned = []
    for k in s["primary"]:
        c = r["contrasts"][k]
        v = a["movement"][k]
        planned.append(row(["AF frente a "+k,num(100*c["delta"],True),
                            num(100*c["lo"])+" a "+num(100*c["hi"]),v["gained"],v["lost"],
                            "Sí" if c["win"] else "No"]))
    radios = ''.join(f'<input type="radio" name="rule" id="{k}" '+('checked' if k=="AF" else '')+'>' for k in CELLS)
    nav = ''.join(f'<label for="{k}"><strong>{k}'+(' · Principal' if k=="AF" else '')+
                  f'</strong><span>Detección {DESC[k[0]]}</span><span>Ubicación {DESC[k[1]]}</span></label>' for k in CELLS)
    text = f"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>P07 · Detección y ubicación</title><style>{CSS}</style><main>
<header><p class="kicker">IEEE 39 · ANDES · 8 PMU · {s["blocks"]} bloques · {m["AF"]["records"]} registros</p>
<h1>¿Qué covarianza conviene en cada etapa?</h1>
<p>Selecciona una combinación para explorar los mismos eventos. Todas predicen el movimiento previo al pulso. A elige la covarianza según el prefijo. F mantiene la covarianza de recuperación.</p></header>
{radios}<nav aria-label="Reglas comparadas">{nav}</nav>
{''.join(section(k,m,a) for k in CELLS)}
<article><h2>Pruebas definidas antes del sorteo</h2>
{table(["Comparación","Δ F1 (pp)","Intervalo 97,5 %","Recuperados","Perdidos","Cumple"],planned)}
<p class="note">Para superar a cada referencia, AF debe emitir cero alarmas sin correspondencia temporal y tener un límite inferior positivo en F1. Los intervalos usan 50 000 remuestreos de bloques completos. Una ubicación incorrecta pierde el acierto aunque la llamada tenga correspondencia temporal.</p>
<details><summary>Comparar con ExtraTrees, GNN y Transformer</summary>
{table(["Propuestas","Tiempo","Extra","Exactos originales","Exactos con F","F1 original","F1 con F"],controls)}
<p class="note">Se reutilizan los pesos anteriores. ExtraTrees+ incluye los 48 registros históricos adicionales. La columna con F vuelve a localizar sus mismas propuestas usando la covarianza de recuperación.</p></details></article>
<footer>Diagnóstico forense de simulaciones con cambios simultáneos de inercia, controles y demanda. Solo la predicción de recuperación es causal. Los registros de 24 s no permiten establecer una tasa de falsas alarmas en servicio.
<p><a href="classes.csv">Clases</a> · <a href="events.csv">Eventos</a> · <a href="protocol.json">Protocolo</a> · <a href="results.json">Resultados completos</a></p></footer></main></html>"""
    (OUT/"comparison.html").write_text(text,encoding="utf8")


if __name__=="__main__":
    run()
