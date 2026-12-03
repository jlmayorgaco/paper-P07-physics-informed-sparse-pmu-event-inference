# Auditoría de exposición de recuperación

Esta auditoría reconstruye ventanas desde los diseños públicos y las alarmas selladas de `andes7` y `torque_recovery`. No modifica el manuscrito, los lectores ni las salidas de resultados existentes. El cálculo reproducible está en [`scripts/audit_recovery_exposure.py`](../scripts/audit_recovery_exposure.py); sus resultados, hashes de las fuentes y vectores por bloque están en [`tables/generated/recovery_exposure_audit.json`](../tables/generated/recovery_exposure_audit.json).

## Definiciones

Cada diseño del ZIP contiene 555 registros, 30 bloques, la verdad programada por registro y `simulation_audit.report_samples=720`. A 30 informes/s, cada registro dura 24 s. El tiempo de publicación para ubicar una alarma dentro de una ventana es `alarms[].published`, el prefijo PMU reportado. No se usa el reloj de pared ni `publish_call_end_seconds` para esa clasificación.

Para cada verdad se define la ventana posterior como `[end, min(next onset, fin del registro))`. Los intervalos se unen dentro de cada registro antes de sumar; las cronologías de registros diferentes se suman como exposiciones independientes. Se informan por separado: recuperación de sucesos transitorios (clases 1, 2 y 4), mantenimiento de la entrada sostenida (3 y 6) y su recuperación posterior (3 y 6), y despeje del instrumento (5, 6 y 7). Las familias pueden solaparse en la clase 6, por lo que sus duraciones no se deben sumar entre sí. La unión global de recuperación sí cuenta cada informe una sola vez.

El emparejamiento que reconstruye el total de extras sigue la regla primaria de tiempo: asignación greedy por onset, detección entre onset y onset+45 y publicación real archivada (`actual_published_report_equivalent`, o `published` si falta) no posterior a onset+45. Después se usa `published` para saber en qué exposición cayó cada extra. La atribución semántica usa código y fuente verdaderos: las alarmas tardías correctas y las duplicadas correctas quedan separadas de las alarmas espurias o con clase/sitio incorrectos. La asociación temporal no demuestra causalidad.

## Exposición reconstruida

| Cohorte | Observación total | Recuperación unión post-clearance | Transitorios 1/2/4 | Entrada sostenida 3/6 | Recuperación posterior 3/6 | Instrumentos 5/6/7 |
|---|---:|---:|---:|---:|---:|---:|
| ANDES-7 | 3.700 h | 1.370 h | 0.737 h | 0.065 h | 0.439 h | 0.301 h |
| Recuperación de torque | 3.700 h | 1.373 h | 0.724 h | 0.061 h | 0.460 h | 0.298 h |

La observación de 3.7 h corresponde a 555 registros de 24 s; incluye registros silenciosos y con eventos. Las ventanas de recuperación anteriores son otra exposición condicionada a que haya evento, no una tasa general de falsas alarmas.

## Tasas explícitas por lector

Cada celda muestra `n extras / exposición (h) / extras por hora`. Los cuatro grupos de ventanas post-clearance se cuentan independientemente. Si una alarma cae en familias solapadas, aparece en cada una que la contiene; dentro de cada familia, la unión por registro evita contar una alarma dos veces. “Todas” usa la unión post-clearance, así que cada extra aparece como máximo una vez. La última columna es la entrada sostenida activa, un contexto separado que no forma parte de una tasa post-clearance.

| Cohorte / lector | Transitorios físicos 1/2/4 | Post-torque 3/6 | Despeje instrumento 5/6/7 | Unión post-clearance | Entrada activa 3/6, aparte |
|---|---:|---:|---:|---:|---:|
| ANDES-7 / física | 39 / 0.737 / 52.89 | 10 / 0.439 / 22.76 | 9 / 0.301 / 29.92 | 56 / 1.370 / 40.87 | 30 / 0.065 / 460.55 |
| ANDES-7 / árboles | 6 / 0.737 / 8.14 | 0 / 0.439 / 0.00 | 0 / 0.301 / 0.00 | 6 / 1.370 / 4.38 | 0 / 0.065 / 0.00 |
| ANDES-7 / CNN-F | 7 / 0.737 / 9.49 | 0 / 0.439 / 0.00 | 0 / 0.301 / 0.00 | 7 / 1.370 / 5.11 | 0 / 0.065 / 0.00 |
| Torque / actual | 33 / 0.724 / 45.57 | 5 / 0.460 / 10.87 | 0 / 0.298 / 0.00 | 38 / 1.373 / 27.67 | 15 / 0.061 / 245.49 |
| Torque / candidata | 12 / 0.724 / 16.57 | 3 / 0.460 / 6.52 | 0 / 0.298 / 0.00 | 15 / 1.373 / 10.92 | 16 / 0.061 / 261.86 |

Los numeradores ubican cada extra por `alarms[].published`, el índice de prefijo PMU medido, no por un tiempo de callback o reloj de pared. Por eso una alarma tardía correcta puede contar como extra si el scorer no la emparejó; “extra” no significa necesariamente espuria. La tasa es el cociente descriptivo de conteo entre exposición. No se aplica automáticamente un modelo Poisson ni un intervalo de confianza.

## Alarmas extra y contraste por bloques

| Cohorte / lector | Extras reconstruidos | Atribuidas tardías | Duplicadas correctas | Espurias / clase o sitio incorrectos |
|---|---:|---:|---:|---:|
| ANDES-7, física | 100 | 32 | 15 | 53 |
| ANDES-7, árboles | 11 | 7 | 0 | 4 |
| ANDES-7, CNN-F | 10 | 6 | 0 | 4 |
| Torque, actual | 63 | 0 | 16 | 47 |
| Torque, candidata | 34 | 1 | 15 | 18 |

| Contraste (primero menos segundo) | Diferencia total de extras | BCa 95% por bloque pareado | IC percentil archivado | Prueba exacta bilateral de cambio de signo |
|---|---:|---:|---:|---:|
| Física − árboles | +89 | [70, 111] | [68.975, 111] | p = 2.98×10⁻⁸ |
| Física − CNN-F | +90 | [67, 114] | [66, 113] | p = 2.24×10⁻⁷ |
| Candidata − actual | −29 | [−41, −17] | [−41, −17] | p = 1.87×10⁻⁴ |

BCa usa 12,000 remuestreos pareados de los 30 bloques, con semilla fijada en el script; se conserva aquí junto al intervalo percentil archivado y no lo sustituye. BCa cubre únicamente diferencias pareadas en conteos totales de extras; no se calculó para detección, exactitud ni otros endpoints de accuracy. Con 30 bloques, BCa no garantiza cobertura nominal. La prueba exacta enumera el cambio de signo de las diferencias enteras por bloque y requiere intercambiabilidad bajo la hipótesis nula; no es una prueba causal de un efecto de recuperación.

La clasificación exclusiva por prioridad también se detalla en el JSON para reconciliar dónde se ubica cada alarma; no se usa para las tasas no exclusivas de la tabla. El límite post hoc de registros silenciosos ya informado, 2.72 alarmas/h, se mantiene intacto y responde a otra exposición.

## Fuentes y límites

Se leyeron únicamente `reproducibility/andes7/clocked-alarms.zip`, `reproducibility/andes7/results.json`, `reproducibility/andes7_protocol.json` y sus equivalentes en `reproducibility/torque_recovery/`. Los SHA-256 y tamaños de archivo están en el JSON generado. Ambos ZIP contienen `design.json`, todos los registros de alarmas y sellos; no se necesitó inferir extremos de evento, consultar datos runtime externos ni ejecutar simulaciones o entrenamiento. Los extras reconstruidos (100/11/10 y 63/34) coinciden con los recuentos de los `results.json` públicos. La auditoría no atribuye causalidad a ninguna alarma posterior a despeje.
