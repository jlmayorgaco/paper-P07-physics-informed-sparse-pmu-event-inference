"""Render the frozen paired test directly from scored artifacts, without hand counts."""
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import seven_successor_trial as trial
from cli import iekf_trial as base

NAMES={'1':'Falla shunt','2':'Línea temporal','3':'Torque','4':'Carga',
       '5':'Pérdida PMU','6':'Torque + pérdida PMU','7':'Sesgo PMU'}
ARMS=('baseline','integrated','successor')


def render():
    protocol=trial.checked()
    result=base.read(trial.DEST/'results.json')
    generation=base.read(trial.DEST/'generation.json')
    prediction=base.read(trial.DEST/'predictions.json')
    assert result['predictions']==base.digest(trial.DEST/'predictions.json')
    failures=[r for r in generation['records'] if 'failure' in r]
    lines=['# Prueba nueva de las siete clases: resultado sellado','',
        'Comparación pareada del lector original, la integración V1 y el sucesor V2. '
        'Parámetros y datos de prueba fijados en `protocol.json` antes de generar observaciones. '
        'Los tres lectores reciben los mismos ocho streams y máscaras de disponibilidad.','',
        f'Se programaron {len(protocol["records"])} registros y 44 episodios. '
        f'ANDES falló en {len(failures)} de esos registros; sus episodios permanecen en los denominadores. '
        'Los archivos se agrupan en cuatro bloques de semillas. Los episodios dentro de un bloque '
        'comparten condiciones y no se tratan como 44 réplicas independientes.','',
        '| Métrica | Original | V1 | V2 |','|---|---:|---:|---:|']
    for key,label,denominator in (
        ('detected','Detección temporal',44),('correct_class','Clase correcta',44),
        ('exact','Tiempo, clase y activos correctos',44),('count_correct','Conteo correcto',28),
        ('extras','Declaraciones extra',None),('quiet_alarms','Controles tranquilos con alarma',4),
        ('false_bus8','Falsas cargas en BUS8',None),('failures','Archivos con fallo de generación o lector',None)):
        cells=[str(result['summary'][arm][key])+(f'/{denominator}' if denominator else '') for arm in ARMS]
        lines.append('| '+label+' | '+' | '.join(cells)+' |')
    rejected={arm:sum(len(r['arms'][arm].get('rejected_histories',[])) for r in prediction['records'])
              for arm in ('integrated','successor')}
    lines+=['',f'Historias alternativas rechazadas numéricamente: V1={rejected["integrated"]}, '
        f'V2={rejected["successor"]}. Permanecen en el ledger de rechazos. Esas exclusiones son '
        'otra razón para no interpretar los pesos normalizados como posterior global certificado.',
        '','El diagnóstico completo requiere coincidencia temporal dentro de ocho reportes, '
        'clase y todos los activos. El mixto necesita tanto generador como PMU. La detección temporal '
        'por sí sola no equivale a acertar clase o ubicación.','',
        '| Clase | Episodios | Original completo | V1 completo | V2 detección | V2 clase | V2 completo |',
        '|---|---:|---:|---:|---:|---:|---:|']
    for code,name in NAMES.items():
        v2=result['by_class']['successor'][code]
        values=[v2['events'],result['by_class']['baseline'][code]['exact'],
                result['by_class']['integrated'][code]['exact'],v2['detected'],v2['correct_class'],v2['exact']]
        lines.append('| '+name+' | '+' | '.join(map(str,values))+' |')
    lines+=['','| Bloque de semillas | Original completo | V1 completo | V2 completo | Episodios |',
            '|---|---:|---:|---:|---:|']
    for block in range(4):
        rows=[r for r in result['records'] if r['block']==block]
        exacts=[sum(bool(e['exact']) for r in rows if r['arm']==arm for e in r['events']) for arm in ARMS]
        n=sum(len(r['events']) for r in rows if r['arm']=='successor')
        lines.append('| '+str(block)+' | '+' | '.join(map(str,[*exacts,n]))+' |')
    source_rows=[e for r in result['records'] if r['arm']=='successor' for e in r['events'] if e['code']==1]
    located=[e for e in source_rows if e.get('call') and e['call']['code']==1]
    covered=sum(e['i'] in e['call'].get('location_set',[]) for e in located)
    singletons=[e for e in located if len(e['call'].get('location_set',[]))==1]
    singleton_hits=sum(e['i'] in e['call']['location_set'] for e in singletons)
    lines+=['',f'Conjuntos de ubicación de falla de V2: {covered}/{len(located)} contienen la barra '
        f'real entre los episodios con falla detectada y clasificada; {len(singletons)} conjuntos son '
        f'unitarios, de los cuales {singleton_hits} son correctos. Se programaron {len(source_rows)} '
        'episodios de falla. La calibración de conjuntos de shunt es heredada de un experimento anterior; '
        'no se atribuye cobertura nominal a las otras clases ni al tensor global.',
        '','## Errores restantes de V2','']
    errors=[(r,e) for r in result['records'] if r['arm']=='successor' for e in r['events'] if not e['exact']]
    if not errors:
        lines.append('No hubo errores en esta muestra programada; esto no demuestra exactitud universal.')
    for row,event in errors:
        call=event.get('call')
        predicted='sin matching temporal' if not call else f"clase {call['code']} en ({call['i']},{call['j']})"
        suffix=f"; fallo {row['failure']}" if row['failure'] else ''
        if event['code']==6:
            parent=next(r for r in protocol['records'] if r['id']==row['id'])
            true=next(e for e in parent['parent']['truth'] if e['code']==6 and abs(e['onset']-event['onset'])<=8)
            suffix+=f"; PMU real {true['pmu']}, PMU predicha {call.get('pmu') if call else None}"
        if call and call.get('calibrated_source'):
            suffix+=f"; recomendación de firma calibrada {call['calibrated_source']}"
        lines.append(f"- `{row['id']}` ({row['family']}, bloque {row['block']}): "
            f"real clase {event['code']} en ({event['i']},{event['j']}); {predicted}{suffix}.")
    lines+=['','## Límites de interpretación','',
        'V2 es un paquete de cuatro correcciones preregistradas: covarianza consistente con torque, '
        'ventanas completas, propuestas/retención por generador y conservación de la fuente dinámica '
        'de torque. Esta comparación conjunta no identifica por sí sola el efecto causal separado de cada cambio. '
        'V1 y V2 usan la misma calibración nativa; el lector original usa otro contrato de modelado.','',
        'Los activos de esta prueba no se excluyeron de las referencias de calibración. Las duraciones '
        'son las del catálogo, hay hasta dos pulsos separados y cuatro controles tranquilos de 24 segundos. '
        'La prueba no acredita generalización a fuentes desconocidas, eventos arbitrarios superpuestos, '
        'alarmas por hora, canales abc/frecuencia medidos, desempeño online ni datos de campo.','',
        'El marginal de amplitudes es exacto en la aproximación gaussiana fija. El estimador completo '
        'no tiene garantía de óptimo global: usa cribado sin cota certificada, IEKF local, amplitud nominal '
        'en el replay final y proyección de fuente condicional. El tensor contiene pesos condicionados '
        'a las historias retenidas, sin calibración global de probabilidad.','',
        'La puntuación inicial se creó con `python cli/seven_successor_trial.py grade` '
        '(creación única de `results.json`, sin sobrescribir). Para verificar los artefactos '
        'preservados: `python scripts/verify_seven_successor.py`. Para regenerar este informe: '
        '`python scripts/report_seven_successor.py`. Las observaciones y predicciones se conservan; '
        'no se regeneran para reemplazar fallos o seleccionar otra muestra.','']
    path=trial.DEST/'report.md'
    path.write_text('\n'.join(lines),encoding='utf-8',newline='\n')
    print(path)


if __name__=='__main__':
    render()
