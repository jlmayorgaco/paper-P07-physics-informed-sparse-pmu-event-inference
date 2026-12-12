# Recuperación posterior al prefijo y localización de torque en LINE26–29

**La física reajustada dio menos ubicaciones únicas correctas.** En las dos vistas primarias juntas, el lector físico publicó 62 aciertos únicos de 192 vistas con torque. Las referencias reajustadas publicaron 94 y las referencias históricas, 73. La física redujo las declaraciones únicas erróneas de 37 a 24 frente a las referencias reajustadas. La primera barra fue correcta en 124, 121 y 123 vistas, respectivamente. Las 192 vistas proceden de 48 bloques con dos torques y dos máscaras por bloque. La prueba de superioridad se había fijado sobre bloques y dio resultado negativo. [Predicciones selladas en 6fa1638](test_predictions.json) · [Contrastes pareados](results.json)

| PMU29 | Lector | Primera barra correcta /96 | Única correcta /96 | Única errónea /96 | Ambas /96 | Alarmas en maniobra sola /48 |
|---|---|---:|---:|---:|---:|---:|
| Presente | Referencias históricas | 66 | 33 | 2 | 61 | 14 |
| Presente | Referencias reajustadas | 64 | 48 | 8 | 40 | 3 |
| Presente | Referencias y física reajustadas | 67 | 25 | 0 | 71 | 1 |
| Ausente todo el registro | Referencias históricas | 57 | 40 | 24 | 32 | 19 |
| Ausente todo el registro | Referencias reajustadas | 57 | 46 | 29 | 21 | 20 |
| Ausente todo el registro | Referencias y física reajustadas | 57 | 37 | 24 | 35 | 19 |
| Pérdida temporal | Referencias históricas | 64 | 36 | 2 | 58 | 13 |
| Pérdida temporal | Referencias reajustadas | 60 | 48 | 10 | 38 | 3 |
| Pérdida temporal | Referencias y física reajustadas | 63 | 25 | 0 | 71 | 1 |

Los tres lectores detectaron los 96 torques en cada vista. Se generaron y leyeron las 144 trayectorias de prueba, equivalentes a 432 vistas. Para física frente a referencias reajustadas, las primeras barras correctas aumentaron en tres casos sobre las dos vistas primarias (+1,56 puntos porcentuales, prueba de signos por bloque \(p=0,25\)). Las únicas correctas cayeron en 32 casos (−16,67 puntos, IC bootstrap por bloques del 95 % [−21,88, −11,98], \(p=2,98\times10^{-8}\)). Las únicas erróneas cayeron en 13 y las alarmas en tres. Frente a la referencia histórica hubo una primera barra correcta adicional y once únicas correctas menos (\(p=0,0127\) para esta última diferencia).

## Dónde se pierde la ubicación

1. **Con ocho PMU, la maniobra se reconoció en 48/48 controles.** La mediana del cociente pareado de energía residual posterior al prefijo fue 1,0066 con física frente al reajuste empírico. El lector físico acertó el primer lugar en 19/48 torques de BUS35 y 48/48 de BUS36. En calibración necesitó una diferencia de evidencia mayor para emitir una sola barra (33,53 frente a 12,81 con referencias reajustadas). En prueba publicó ambas en 71/96 casos.
2. **Al retirar PMU29 desde el inicio, ninguna de las 48 maniobras superó el umbral de activación.** La intensidad medida en el prefijo estuvo entre 26,63 y 27,92, por debajo del umbral fijo 33,93. Con las ocho PMU estuvo entre 34,60 y 37,22. Al cerrarse esta decisión binaria, la recuperación pronosticada vale cero. Las puntuaciones de fuente de ambos lectores reajustados coincidieron en 144/144 registros sin PMU29. Las diferencias en sus conjuntos publicados provienen de sus umbrales de calibración.
3. **El efecto de abrir esa decisión se midió después de puntuar.** Al forzar la rama de maniobra, conservando los pesos y dejando al lector inferir qué línea y cuándo, reconoció LINE26–29 en 48/48 controles sin PMU29 y subió de 57/96 a 71/96 primeras barras correctas (23/48 BUS35 y 48/48 BUS36). En las tres vistas el salto observado apareció un reporte después de la apertura nominal en los 48 controles. Esta intervención posterior sólo diagnostica el mecanismo. No se calibraron declaraciones únicas con ella. [Diagnóstico del prefijo](prefix_diagnostic.json)
4. **Al restar el control gemelo sin torque**, que comparte condiciones y ruido, la misma comparación de firmas situó primero la barra verdadera en 95/96 casos en cada vista, incluidos 48/48 BUS35 y 47/48 BUS36. Es una referencia asistida con información privilegiada de simulación. Indica que la firma medida conserva separación entre fuentes cuando se conoce el fondo de estos pares. La resta gemela también cancela componentes compartidas de ruido. [Diagnóstico de controles gemelos](recovery_audit.json)

La próxima hipótesis comprobable consiste en mantener dos explicaciones del prefijo, con maniobra y sin ella. La probabilidad de la primera debe depender de los canales disponibles. Se puede integrar la verosimilitud del torque sobre ambas explicaciones y calibrar las decisiones con maniobras solas y periodos sin maniobra. El contraste entre 71/96 y 95/96 deja una segunda pregunta sobre el error de extrapolación que se proyecta sobre la diferencia de firmas BUS35–BUS36. Un ensayo prospectivo de ese sucesor requerirá otra línea excluida.

## Qué se puso a prueba

Tras abrir y reconectar LINE26–29 en el IEEE-39, ¿mejora la ubicación de un torque en BUS35 o BUS36 si se elige cuánto confiar en la recuperación física por su error futuro en otras líneas? Se reservó la línea 26–29 completa, con un terminal en la PMU que se retira. Su conexión, impedancia y modelo reducido pertenecen al caso estático conocido. Sus registros ANDES se usaron por primera vez en la prueba final de este ensayo. El lector recibe los fasores y los indicadores de reporte. Infiere la maniobra del prefijo y busca el torque en una ventana forense fijada de antemano. ANDES 2.0.0 genera las observaciones. La inferencia usa el modelo reducido de P07 y el banco empírico congelado.

## Qué se ajustó

El prefijo termina en la muestra 299 y la continuación abarca las muestras 300 a 500, inclusive, a 30 reportes/s. El predictor extrapola desde los fasores previos al corte. Cada candidato se centra respecto a las últimas 18 muestras del prefijo usando la máscara real. En el desarrollo, los controles sin torque permiten observar la recuperación que el lector tendrá que predecir en un registro nuevo.

Sea \(f_{ikt}\) la recuperación que pronostica el candidato \(k\) en el control \(i\). Se consideran una base conjunta de tiempo y canales aprendida de referencias, seis modos temporales empíricos con coeficientes por canal, la base conjunta ampliada con trayectorias del modelo de red, y seis modos temporales de ese modelo. Las curvas físicas se calculan a tres inercias y se selecciona la línea comparando el salto de apertura observado con el calculado en sus terminales.

Sea \(A x_t=x_t-0.65x_{t-1}\). En cada muestra se conservan los canales presentes en dos reportes consecutivos. Sobre ese subconjunto, \(W_t^\perp\) es la inversa de la covarianza marginal tras proyectar la rotación angular común. Con \(e_{ikt}=A(y_i-f_{ik})_t\), el ajuste usa

$$
G_{i,kj}=\sum_{t=300}^{500} e_{ikt}^{\mathsf T}W_t^\perp e_{ijt},
\qquad
\widehat w=\arg\min_{w\ge0,\ \mathbf1^\mathsf T w=1}
\bigl[w^\mathsf T\bar G w+0.005\|w-e_1\|^2\bigr].
$$

Para construir \(\bar G\), se divide cada matriz por la energía del primer candidato en ese control y vista, se promedian las tres vistas y los controles dentro de cada línea, y se da el mismo peso a las cuatro líneas. Cada línea se puntúa con bases empíricas entrenadas en las otras tres. El banco de torque y la covarianza proceden del ensayo anterior y son comunes a las tres alternativas. El mínimo del problema cuadrático es único por la penalización positiva. Su optimalidad se refiere al objetivo de desarrollo dentro de esta familia de pronósticos. La precisión de ubicación en otra línea requiere medición independiente.

Se programaron 104 maniobras históricas de desarrollo sin torque. Hubo 102 utilizables, distribuidas entre LINE16–17 (20), LINE21–22 (16), LINE28–29 (18) y LINE6–7 (48). Las tres alternativas fueron las siguientes.

| Lector | Base espacial empírica | Modos temporales empíricos | Base ampliada con física | Modos temporales físicos |
|---|---:|---:|---:|---:|
| Referencias históricas | 100 % del banco histórico | — | — | — |
| Referencias reajustadas | 98,22 % | 1,78 % | — | — |
| Referencias y física reajustadas | 95,98 % | 2,15 % | 0,42 % | 1,45 % |

La referencia histórica conserva su banco original. Las dos alternativas reajustadas reconstruyen las bases con los mismos controles disponibles. En cada alternativa se sustrae el pronóstico al registro antes de comparar las dos fuentes con la misma verosimilitud, marginalizada sobre inicio, duración, amplitud e inercia. [Modelo](../../models/continuation_torque.py) · [Pesos y matrices por línea](method.json)

## Calibración y diseño pareado

Se generaron 39 bloques independientes para calibración en las cuatro líneas de desarrollo y 48 bloques nuevos para la prueba en LINE26–29. Cada bloque incluye un torque en BUS35, otro en BUS36 y un control de maniobra sola, con las mismas condiciones e iguales semillas de ruido. Cada trayectoria genera tres vistas. Una conserva las ocho PMU, otra retira PMU29 durante todo el registro, y la tercera la retira entre 24 y 42 reportes cerca del inicio nominal del torque. Los resultados primarios agregan las dos primeras vistas dentro de cada bloque. La pérdida temporal constituye un análisis adicional.

Para cada lector y vista, el umbral de detección es el valor en la posición 36 de los 39 controles de calibración, de menor a mayor. El umbral de fuente se obtiene en la misma posición tomando el peor déficit de la fuente verdadera entre los dos torques de cada bloque. Se puntúan la primera barra, la detección y la decisión operativa por separado. Una barra única correcta exige declarar torque y publicar únicamente la barra verdadera. Se registran asimismo las barras únicas equivocadas y las alarmas en controles. Los intervalos remuestrean bloques enteros. [Protocolo](design.json) · [Umbrales](calibration.json)

El ajuste se congeló en 5601160. Durante la verificación con un registro histórico se detectaron 45 filas iniciales sin adquisición, comunes a todos los terminales. El primer selector de umbral confundía este relleno con una pérdida de PMU29. Se conservó su archivo de calibración y se congeló la definición corregida en 0c864ae. Las puntuaciones de las tres alternativas son idénticas antes y después de corregir el selector en las 351 vistas de calibración. Los umbrales definitivos se publicaron en 67c6bc4 antes de generar el primer registro de prueba. [Definición de disponibilidad](availability.json) · [Predicciones anteriores a la corrección](cal_predictions_before_availability_fix.json)

## Reproducción

Desde la raíz, con el entorno de P07 y los archivos publicados, se pueden verificar los resultados y el diagnóstico de control gemelo.

~~~powershell
python cli/continuation_mask_trial.py verify
python reproducibility/torque_continuation_holdout_20261211/recovery_audit.py
python reproducibility/torque_continuation_holdout_20261211/prefix_diagnostic.py
python -m pytest -q tests/test_continuation_torque.py
~~~

El orden de generación desde un destino limpio es diseño y ajuste con continuation_trial.py, sello de disponibilidad con continuation_mask_trial.py, generación ANDES de calibración, lectura y calibración con el selector corregido, generación ANDES de prueba, lectura ciega y puntuación. Los archivos de cada etapa son de escritura exclusiva. [Generador](../../cli/continuation_panel.py) · [Ajuste y puntuación](../../cli/continuation_trial.py) · [Lector calibrado](../../cli/continuation_mask_trial.py)
