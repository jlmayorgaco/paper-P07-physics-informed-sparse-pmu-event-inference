# Siete clases en IEEE-39 con ocho PMU

**Prueba forense de catálogo conocido, 12 de diciembre de 2026.** Se congelaron los cuatro lectores en `3f33e70` antes de generar la prueba y se sellaron las predicciones en `fcb21f8` antes de puntuar. Se usaron 180 registros de entrenamiento, 54 de calibración y 108 nuevos de prueba en 12 bloques independientes. Cada archivo de 24 s se leyó sin conocer los instantes ni el número de eventos. No hubo fallos de generación ni de lectura. [Ecuaciones, entradas y supuestos](method.md) · [Diseño](design.json) · [Congelación](freeze.json) · [Predicciones](predictions.json) · [Resultados y errores](results.json)

## Resultado principal

Un acierto completo exige tiempo dentro de ocho reportes, clase y activo exactos. Para una línea se exigen los dos extremos. Para la clase mixta se exigen el generador y la PMU. Se puntúa la primera opción aunque se devuelva un conjunto.

| Método | Detectados / 156 | Clase correcta | Aciertos completos | Omisiones | Clase errada | Activo errado | Alarmas extra | F1 conjunto |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| P07 con contrastes | 156 | 156 | 156 | 0 | 0 | 0 | 0 | 100 % |
| Transformer temporal (TNN) | 155 | 155 | 153 | 1 | 0 | 2 | 0 | 98,39 % |
| GNN | 153 | 153 | 141 | 3 | 0 | 12 | 0 | 91,26 % |
| ExtraTrees con 1320 características | 151 | 151 | 138 | 5 | 0 | 13 | 1 | 89,61 % |

Los cuatro lectores dejaron en silencio los 12 registros tranquilos. P07 acertó el contenido completo de 108/108 archivos y no produjo falsas cargas en BUS8. La diferencia frente al Transformer procede de dos bloques. En el bloque 2 omitió un torque en 35 y asignó a 35 el torque en 36. En el bloque 9 eligió 36 para el torque en 35 previo a una carga. Con 10 000 remuestreos de bloques, el intervalo descriptivo del 95 % para la ventaja en aciertos de P07 es [0, 8] frente al Transformer, [9, 23] frente a la GNN y [12, 24] frente a ExtraTrees. El empate con el Transformer sigue siendo compatible con este ensayo pequeño.

| Clase | Casos | P07 | TNN | GNN | ExtraTrees |
|---|---:|---:|---:|---:|---:|
| 1 Falla en derivación | 24 | 24 | 24 | 24 | 24 |
| 2 Maniobra de línea | 36 | 36 | 36 | 36 | 36 |
| 3 Pulso de torque | 36 | 36 | 33 | 22 | 20 |
| 4 Cambio de carga | 24 | 24 | 24 | 24 | 24 |
| 5 Pérdida de PMU | 12 | 12 | 12 | 12 | 10 |
| 6 Torque y pérdida de PMU | 12 | 12 | 12 | 12 | 12 |
| 7 Sesgo de medición | 12 | 12 | 12 | 11 | 12 |

El aporte observable está en el torque. P07 eligió una sola barra en los 48 torques simples o mixtos y acertó las 48, incluidos los 12 casos de BUS35 y los 12 de BUS36 después de una maniobra. El error absoluto máximo de inicio fue de tres muestras en los 156 eventos. En esta prueba no se observó cómo se comporta la regla de dos barras ante un caso realmente ambiguo con ocho sensores.

## Qué cambió el resultado

| Variante sobre los mismos archivos | Exactos | Extra |
|---|---:|---:|
| Modelo completo | 156 | 0 |
| Sin refinamiento temporal en ventana común | 141 | 15 |
| Covarianza aprendida únicamente en reposo | 146 | 56 |

El refinamiento permite comparar el inicio y la duración sin cambiar las muestras que favorecen cada posible fuente. La segunda ablación muestra el coste de tratar una recuperación como si fuera ruido de régimen normal. Nueve alarmas extra se produjeron en maniobras solas. La combinación es específica del banco de firmas. Este experimento no separa por sí solo el aporte del grafo, del prior o de cada canal.

Sobre los 32 archivos históricos de la prueba de reconexión, la repetición obtuvo 48/48 frente a 43/48 de V2 y 46/48 de la versión con pronóstico. Esta comparación histórica queda separada de la prueba prospectiva.

## Disponibilidad y falsas alarmas

Al quitar PMU29 durante todo el registro, la prueba secundaria prefijada tiene 84 archivos y 120 eventos físicos. Se excluyen las dos familias con anomalías de instrumento. P07 obtuvo 120/120 sin sobrantes, TNN 91/120, GNN 66/120 y ExtraTrees 75/120 con 330 sobrantes. P07 resolvió explícitamente cada máscara de una ausencia. Los demás modelos recibieron la máscara como entrada y carecían de entrenamiento específico con un terminal permanentemente desconectado. Esta comparación mide transferencia directa sin reentrenamiento.

La [auditoría exploratoria](audit.json) repitió esa eliminación para cada PMU. El primer activo elegido fue correcto en 120/120 para cada retirada. Sin PMU19 y sin PMU39 se emitió una pareja de barras en un caso por máscara. Al retirar PMU39 hubo tres torques adicionales atribuidos a BUS35. Los tres aparecen en el reporte 294, después de LINE21–22 en 248, y comparten la misma recuperación en un solo bloque. Se conservan como errores del estimador original.

Al añadir ruido AR(1) independiente a los fasores de tensión y corriente en 600 variantes tranquilas por nivel de RMS adicional de tensión (0,001 y 0,003), no aparecieron alarmas. Es una perturbación de las mismas 12 trayectorias tranquilas. Con 0/12 archivos independientes, el límite superior binomial unilateral del 95 % para la probabilidad de alarma por archivo tranquilo es todavía \(1-0.05^{1/12}=22.1\%\), suponiendo intercambiabilidad e independencia. No se ha medido una tasa en servicio continuo.

## Réplica de la corrección de amplitud

La auditoría sin PMU39 encontró tres veces el mismo prefijo de una maniobra. El máximo grueso en 312 pasó la selección de amplitud positiva. En el ajuste temporal posterior, el máximo de la barra 35 retrocedió al reporte 294 con amplitud posterior media de aproximadamente −1,11. El modelo original permitía amplitudes de cualquier signo en esa etapa. La separación entre barras por sí sola no acredita que haya ocurrido un pulso compatible.

El [sucesor experimental](../../models/seven_support.py) calcula la masa posterior en el intervalo \(I=[0.45,1.65]\) que ya usaba la selección inicial. Con \(q=(b,d,h)\), \(m_q=\hat a_q\) y \(\sigma_q=(v_q+\lambda)^{-1/2}\), se usa

\[
 p_I=\frac{\sum_q e^{\ell_q}\left[\Phi((1.65-m_q)/\sigma_q)-\Phi((0.45-m_q)/\sigma_q)\right]}{\sum_q e^{\ell_q}}.
\]

Se conserva la propuesta si \(p_I>1/2\) y se pondera cada celda por su masa dentro de \(I\). Es una decisión de compatibilidad condicional al banco y al centro detectado. No estima la probabilidad global de presencia de un evento. En la repetición exploratoria sobre las mismas ocho máscaras se eliminaron los tres avisos extra sin perder aciertos. Esta repetición motivó el diagnóstico y no cuenta como réplica independiente.

El [plan](support_plan.json) de la réplica se congeló en 4c5d79d y sus [predicciones](support_predictions.json) en 270e41d. Se planearon 36 registros adicionales en 12 bloques de LINE21–22. ANDES no alcanzó 24 s en nueve registros de tres bloques. Ambas versiones, con ocho terminales y sin PMU39, lograron 45/60 en el denominador programado y 45/45 en los archivos disponibles, con cero sobrantes. El fallo del lector original no reapareció en los casos válidos. La reducción independiente de falsas alarmas sigue pendiente de demostrar. [Manifiesto de simulación](support_manifest.json) · [Resultados de la réplica separados de la repetición](support_results.json)

La [repetición numérica](step256.json) mantuvo las semillas, la planta y las intervenciones originales. Se redujo el paso de integración de 1/128 a 1/256 s al inicializar ANDES. Las nueve simulaciones siguieron sin converger. El [diagnóstico](step256_results.json) describe los mismos 15 eventos sin observaciones. No son 15 eventos adicionales. El archivo step256.zip queda vacío porque no se produjo ninguna trayectoria completa.

## Uso y verificación

Desde la raíz, el lector principal acepta uno o más archivos NumPy de P07. Lee [los pesos precalculados](contrast.npz) y comprueba el resumen criptográfico de las matrices contra el sello original. No ejecuta ANDES. El índice de inicio comienza en cero. Para leer el tiempo en segundos se divide por 30. El archivo de ejemplo forma parte de test.zip.

```powershell
python -m zipfile -e reproducibility/seven_compare_20261212/test.zip output/seven_compare_example
python -m cli.seven_locate output/seven_compare_example/3237b706dec3534b7362a2fd.npy
```

Se verificó que el lector individual reproduce las llamadas selladas en los 108 registros. Para auditar los resultados publicados, con las versiones de freeze.json y desde la raíz, se pueden ejecutar los siguientes comandos.

```powershell
python -m cli.seven_compare check
python -m cli.seven_score
python -m cli.seven_compare_audit
python -m cli.seven_support_trial grade
python -m cli.seven_support_step replay
python -m pytest -q tests/test_seven_compare.py tests/test_seven_integrated.py tests/test_seven_successor.py
```

La generación original usó el entorno ANDES de P07 y los comandos siguientes en orden. La generación protege los archivos originales mediante creación exclusiva. Para regenerar, usar una copia de trabajo de laboratorio con los resultados nuevos en blanco y las dependencias históricas disponibles. Los archivos del ensayo publicado se conservan intactos.

```powershell
python -m cli.seven_compare_data design train cal
python -m cli.seven_compare_ml trees gnn tnn
python -m cli.seven_compare freeze
python -m cli.seven_compare_data test
python -m cli.seven_compare predict
python -m cli.seven_score
```

La réplica usó por separado los subcomandos freeze, generate, predict y grade de cli.seven_support_trial. En ambos ensayos se guardaron los identificadores de congelación y sellado antes de puntuar. Para interpretar el alcance, consúltese [el método y sus límites](method.md). No se modificaron las cifras ni las figuras del manuscrito.
