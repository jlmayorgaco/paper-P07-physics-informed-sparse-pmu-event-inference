# Entrenamiento de controles para la revisión

`models/review_controls.py` implementa dos lectores causalmente entrenables: un
ExtraTrees sobre el resumen eléctrico de `seven_trees`, y un control ExtraTrees
con potencias espectrales por bandas calculadas sobre una ventana pasada de 30
reportes. El segundo es un baseline espectral independiente; no reproduce el
método de Li y Wang.

Ambos entrenan clasificación de familia incluyendo quieto y una cabeza PMU
separada para las familias 5/6/7. No entrenan una clasificación de bus/línea de
conjunto cerrado: para las familias físicas el lector delega en los rankers de
respuesta compartidos de `models/andes_controls.py`, que pueden proponer IDs
ausentes de las etiquetas de entrenamiento.

## Datos y separación

Cada carpeta contiene `pmu.npy` con forma `[N,720,8,5]` y `design.json` con una
fila por registro. Cada fila contiene `parent` (ID del padre físico compartido
por sus overlays), `truth` y, cuando estén disponibles, `condition`, `block` y
`split`. Los eventos en `truth` tienen `code`, `source`, `onset`, `end` y
opcionalmente `pmu`. Debe haber registros quietos con `truth: []`, además de
ejemplos físicos de todas las familias y overlays instrumentales para las
familias 5, 6 y 7.

La división TRAIN/CAL se realiza por padre físico antes de crear overlays. Un
padre puede tener varias vistas dentro de una división, pero ningún ID puede
aparecer en TRAIN y CAL. Los activos pueden repetirse entre las divisiones si
las realizaciones/padres son distintos. CAL se usa para seleccionar el umbral;
no se abre un split blind durante el entrenamiento ni la calibración.

## Uso

```python
from models.review_controls import train, build

manifest = train(".../train", ".../cal", ".../weights")
reader = build(".../weights", kind="trees")  # kind="spectral" para el control espectral
alarms = reader.predict(pmu_prefix)
```

También se acepta `build("trees", ".../weights")` para compatibilidad con la
firma del adaptador ANDES anterior. `predict(prefix)` recibe solo un prefijo de
forma `[t,8,5]` y devuelve declaraciones con clase, fuente estimada, instante
detectado/publicado, estimación causal de onset y confianza de clase. En eventos
mixtos 6, `source` es el bus físico rankeado y `pmu` es la identidad de
instrumento predicha por separado; para 5/7, `source` y `pmu` son la identidad
PMU.

Los targets de ventana usan el onset registrado y un horizonte causal fijo de
45 reportes; no usan el fin futuro del evento. Los prefijos con onsets solapados
se excluyen del ajuste de familia como desconocidos, y los prefijos sin evento
reciente son quietos. El umbral se escoge sobre CAL maximizando F1 de evento,
con desempates por menos alarmas extra y luego umbral mayor. El manifiesto
conserva la curva completa y separa `trigger_hits`, `class_hits` y extras. La
cabeza PMU reporta aciertos por familia en CAL. Estos valores son diagnósticos
de calibración, no estimaciones en test. El
conjunto pequeño de desarrollo archivado sirve solo para verificar que el
pipeline corre; no sustenta afirmaciones comparativas ni una reproducción SOTA.
