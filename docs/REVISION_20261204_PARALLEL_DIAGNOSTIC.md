# Diagnóstico pareado de la ablation bank-no-parallel

## Alcance y sellos

Inspeccioné únicamente las salidas selladas `bank`, `bank-no-parallel`, `trees` y `cnnf` de `output/review_revision_20261204/measurement_clock/`. Las cuatro usan las mismas 120 filas, el mismo `design_sha256` (`3f25d022…6fda3a5`), PMU (`e841607f…a51c41b`), 720 reportes, reloj `measurement`, entrega `coalesced` y cuatro workers en CPU `[13,18,17,14]`. En cada corrida, los 120 hashes de predicción concuerdan con `prediction_seal.json`; el sello de etiquetas apunta al hash correcto del sello de predicciones; y el SHA del `source_snapshot.zip` coincide con manifiesto y sellos. No aparece drift de assets ni de fuentes. Los hashes y resultados por corrida quedan en `output/review_revision_20261204/parallel_diagnostic.json`.

Estas son corridas de desarrollo: `blind=false`, `development_only=true`, `eligible_for_blind_claim=false`. Por tanto, los números siguientes describen una comparación exploratoria CAL sobre cohortes pareadas; no son evidencia ciega ni estimaciones con intervalos de confianza. Los 121 eventos están en 120 filas de condiciones, agrupadas en seis bloques del diseño. Estos archivos no establecen que los eventos sean unidades independientes; no los trato como observaciones independientes.

## Resultado agregado y cambio por clase

| Método | Exactos conjuntos | Detección | Familia | Macro-F1 | Alarmas extra |
|---|---:|---:|---:|---:|---:|
| bank | 100/121 (0.8264) | 112/121 (0.9256) | 101/121 (0.8347) | 0.8203 | 20 |
| bank-no-parallel | 92/121 (0.7603) | 96/121 (0.7934) | 93/121 (0.7686) | 0.7566 | 9 |

El pareo de exactitud da 83 eventos exactos en ambos, 17 solo en `bank`, 9 solo en `bank-no-parallel` y 12 en ninguno. Con el mismo diseño/PMU y los gates congelados, retirar la ruta produce determinísticamente estos cambios de salida y score en esta implementación y cohorte CAL; no es una comparación recalibrada. La diferencia neta de ocho exactos a favor de `bank` se descompone así: clase 7, +13 para `bank`; clase 3, −4; clase 6, −2; clase 4, +1; clases 1, 2 y 5, empate. En conteos por clase: c3 exacta 9→13, c6 12→14 y c7 13→0 al retirar la ruta; c4 14→13. El resultado agregado favorece `bank`, mientras que c3/c6 favorecen la variante en esta muestra.

## Qué significa `no-parallel`

El snapshot sellado de la ablation dice explícitamente que son variantes de un factor, con gates fijos, y que retirar una ruta retira las capacidades que aporta; el propósito es medir dependencia, no comparar superioridad al mismo punto de falsas alarmas (`models/bank_review_variants.py`, líneas 1–6). La implementación define `NoProposals.predict()` como `[]` (líneas 21–23) y en `build("bank-no-parallel")` reemplaza `observer.previous` por `NoProposals()` (líneas 71–73). El manifiesto confirma `ablation_gates_recalibrated=false`.

La retirada elimina directamente la capacidad de propuesta c7: `bank` emite 13/13 alarmas exactas c7 por `network_parity`; la variante no emite alarma para ninguno de esos 13 eventos. El contraste sí atribuye el cambio de salida al cambio de ruta bajo esta implementación, estos inputs y gates fijos. Para c3/c6, las filas revisadas muestran que quitar propuestas competidoras cambia cuál alarma recibe el primer match y, con ello, la métrica. Esto no convierte esos aciertos en una mejora intrínseca de inferencia de fuente fuera de esta cohorte. Los extras caen de 20 a 9, pero el cambio de capacidad y la falta de recalibración impiden leer esa caída como una mejora a presupuesto de falsa alarma igual.

## Interacción del emparejamiento temporal con el código de familia

El evaluador sellado (`release.py`, snapshot, líneas 188–211 y 245–268) procesa cada evento por onset; entre alarmas elegibles selecciona la menor tupla `(reporte detectado, fin de publicación, índice)`. Una alarma es elegible si se detecta desde onset hasta +45 reportes y la publicación cae antes del deadline. Después de asignar esa alarma, verifica la familia y la fuente; las alarmas no usadas pasan a `extras`. No optimiza la asignación para maximizar familia o fuente exacta.

En nueve filas, la alarma elegida primero tiene familia incorrecta, pero existe una alarma posterior exacta para el mismo sitio y evento dentro de la ventana. El ledger cuenta la primera como alarma asociada (fallo de familia) y la exacta posterior como extra. En `bank-no-parallel`, en esas mismas nueve filas, desaparece la alarma competidora y la exacta pasa a ser la asociada. Las nueve exactas tardías usan `forced_swing_innovation`, con fuente BUS31; cuatro son c3 y cinco c6.

| Fila / verdad | Primera asignación por tiempo (publicación) | Alarma exacta posterior (publicación) | Resultado no-parallel |
|---|---|---|---|
| 2 / c3 BUS31 | c2 LINE2-25, r237 | c3 BUS31, r245 | exacta |
| 3 / c6 BUS31, PMU10 | c2 LINE11-12, r237 | c6 BUS31, PMU10, r245 | exacta |
| 34 / c3 BUS31 | c2 LINE2-25, r531 | c3 BUS31, r539 | exacta |
| 35 / c6 BUS31, PMU39 | c2 LINE2-25, r531 | c6 BUS31, PMU39, r539 | exacta |
| 49 / c3 BUS31 | c4 BUS18, r321 | c3 BUS31, r325 | exacta |
| 50 / c6 BUS31, PMU5 | c2 LINE2-25, r315 | c6 BUS31, PMU5, r325 | exacta |
| 64 / c3 BUS31 | c2 LINE2-25, r552 | c3 BUS31, r561 | exacta |
| 95 / c6 BUS31, PMU39 | c4 BUS27, r558 | c6 BUS31, PMU39, r561 | exacta |
| 116 / c6 BUS31, PMU2 | c4 BUS27, r234 | c6 BUS31, PMU2, r245 | exacta |

Los reportes publicados son índices equivalentes de la traza de 30 Hz; cada línea también satisface el control de tiempo de publicación registrado. El orden es observable en las alarmas publicadas y en el score: la primera candidata de familia incorrecta precede a la posterior exacta. En esas nueve filas, retirar la ruta competidora elimina esa primera candidata y desplaza el match a la alarma exacta posterior. El cambio de puntuación queda demostrado para estos datos; no debe reinterpretarse como mejora general de la estimación de sitio, pues el resultado depende del matching temporal y de esta cohorte.

La diferencia de 11 extras también se puede contabilizar: nueve alarmas tardías exactas (cuatro c3 y cinco c6) salen de la categoría extra y pasan a exactas; quedan dos extras de `bank` que no aparecen en `bank-no-parallel`: fila 74, c4 BUS18 y fila 101, c2 LINE1-2. El extra c1 BUS34 de fila 48 permanece en ambos.

## Extras y tiempo quieto

`bank` tiene extras por código `{1:1, 2:1, 3:12, 4:1, 6:5}`; `bank-no-parallel`, `{1:1, 3:8}`. En ambos, ocho extras c3 llegan después de una liberación física/evento c1, c2 o c4: dos en fila 9 (BUS36 y BUS39), dos en fila 18 (BUS36 y BUS39), y uno por fila en 33 (BUS32), 42 (BUS32), 63 (BUS32) y 82 (BUS32). Están después del fin del último evento programado en su fila. El ledger define esta asociación como temporal y advierte que no establece causalidad; la coincidencia no basta para atribuirla a la recuperación.

Hay diez filas sin eventos, cada una con 720 reportes a 30 Hz (24 s): 240 s (0.0667 h) de exposición quieta. Se observan cero extras quietos para ambos métodos. Esta exposición corta no sustenta una afirmación fuerte sobre tasa de falsas alarmas a largo plazo.

## Lectura y seguimiento proporcionado

En esta CAL pareada y con gates congelados, `bank` obtiene más exactos agregados y conserva la ruta c7, mientras que `bank-no-parallel` obtiene más exactos c3/c6 y menos extras. Para c3/c6, el ledger localiza nueve cambios de puntuación en el desplazamiento del primer match desde una alarma de familia incorrecta hacia una alarma exacta posterior. Eso cuantifica el efecto determinista de la ruta sobre la salida y el criterio temporal en esta cohorte; no equivale a una mejora general de inferencia de sitio. Una comparación a igual presupuesto de falsas alarmas requeriría recalibración común separada, freeze previo a labels y evaluación de una cohorte bloqueada con exposición quieta suficiente e intervalos pareados por bloque. Este archivo no ejecuta ese ensayo.
