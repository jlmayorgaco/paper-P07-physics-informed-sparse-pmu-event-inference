# Torque en BUS35 o BUS36 después de la reconexión de LINE22–23

**Resultado prospectivo.** Mantener dos continuaciones y aprender la incertidumbre del fondo recuperó 17 diagnósticos de tiempo y primera fuente en 128 vistas con torque. También produjo 18 ubicaciones únicas equivocadas. El criterio registrado exigía mejorar el primer resultado sin aumentar las únicas equivocadas ni las falsas alarmas. El método incumplió esa condición. [Método, teoría y alcance](../../docs/P07_PROPUESTA_INFERENCIA_20261212.md) · [Resultados completos](results.json)

## Qué se congeló

Se eligió LINE22–23 por su posición entre las ramas 22–35 y 23–36. Los registros de esta línea quedaron excluidos del ajuste y de la calibración de este experimento. Es una prueba interna con nuevas semillas de ANDES en una red conocida. El [protocolo](protocol.json), los [factores de error](residuals.npz) y el código se publicaron en b2e0b80. Los [registros](observations.zip), el [manifiesto](generation.json) y las [predicciones](predictions.json) se publicaron en cf21e49 antes de calcular los resultados.

Cada uno de 32 bloques independientes aporta tres trayectorias con maniobra común, con torque en BUS35, con torque en BUS36 y sin torque. Se comparten estado previo, ruido e inercia. Los dos pulsos comparten intensidad, duración e inicio. La inercia varía entre 0,95 y 1,22 veces la nominal y el error RMS adicional entre 0,0005 y 0,0015. Hay tres vistas correlacionadas de cada trayectoria, con ocho PMU, con PMU29 ausente todo el tiempo y con una pérdida temporal de 24 a 42 muestras cerca del pulso. Las 96 simulaciones y las 288 lecturas se completaron.

El lector usa un registro individual de ocho flujos con su disponibilidad y una ventana amplia prefijada. Compara ausencia de torque y pulsos en dos generadores, con 36 inicios de 300 a 405 cada tres reportes, duraciones de 24, 30 y 36, tres inercias y tres dosis. La línea y el instante verdadero del torque permanecen fuera de la entrada. La rama con recuperación busca una apertura en 120–254 con 24 reportes de duración. La coincidencia temporal requiere un error máximo de ocho reportes. ANDES se bloquea durante la predicción. Las firmas empíricas de entrenamiento proceden de simulaciones anteriores.

## Separación de ajuste, calibración y prueba

Se reutilizaron las firmas históricas en ángulos relativos y el pronóstico empírico de ocho direcciones. Se estimó el segundo momento del error de continuación con 54 controles históricos sin torque de LINE16–17, LINE21–22 y LINE28–29. Para pronosticar cada línea se ajustaron las bases de recuperación con las otras dos. Se marginalizaron los coeficientes gaussianos de los 54 errores mediante un complemento de Schur. Las dos continuaciones usan pesos iniciales iguales. Los términos de densidad del fondo se conservan al sumar las alternativas. [Implementación](../../models/modal_torque.py)

La [relectura exploratoria](../modal_replay/comparison.json) incluye once variantes. Las cuatro primeras, con media cero y diferentes hipótesis de covarianza, llegaron a cero detecciones en las condiciones examinadas tras calibrar. Los errores de fondo y las puntuaciones de los controles varían ampliamente entre líneas. El segundo intento agregó la media empírica y los dos fondos rivales. El tercero aprendió las direcciones del error. Se seleccionó el contraste principal después de conocer estos archivos históricos. Para cada variante y máscara se tomó el rango 36 de 39 bloques anteriores de calibración, tanto del control para detección como del peor déficit de fuente del par para publicar el conjunto. Esa calibración incluye LINE6–7. Sus métricas históricas son exploratorias. Las únicas trayectorias de prueba prospectiva del presente estudio son las nuevas de LINE22–23.

## Resultados del contraste registrado

Los dos lectores principales detectaron 128/128 torques en las vistas primarias. Ambos permanecieron en silencio en 64/64 vistas de control. El primer puesto se puntúa también cuando se publica el par. Una única requiere detección y una sola fuente publicada. El primer puesto con inicio correcto y la única correcta son indicadores distintos.

| Alternativa sobre las dos vistas primarias | Inicio y primera fuente /128 | Única correcta | Única errónea | Ambas | Alarmas /64 |
|---|---:|---:|---:|---:|---:|
| Umbral histórico de maniobra | 87 | 45 | 0 | 83 | 0 |
| Mezcla de continuaciones | 98 | 41 | 0 | 87 | 0 |
| Umbral con incertidumbre aprendida | 105 | 104 | 19 | 5 | 0 |
| **Mezcla con incertidumbre aprendida** | **104** | **101** | **18** | **9** | **0** |
| Acuerdo de las dos mezclas para única | 104 | 41 | 0 | 87 | 0 |
| Mezcla con modos de red | 7 | 0 | 0 | 13 | 0 |
| Referencias reajustadas del ensayo anterior | 87 | 68 | 8 | 52 | 0 |
| Física reajustada del ensayo anterior | 87 | 35 | 0 | 93 | 0 |

La mezcla con modos de red detectó 13/128. Son modos obtenidos del Jacobiano reducido alrededor del equilibrio, con direcciones espaciales estimadas a partir del segundo anterior al barrido. Esa ablación prueba esta construcción concreta de covarianza. Las tres últimas columnas de conjunto suman el número de detecciones.

| Vista | Umbral, inicio y barra /64 | Mezcla aprendida, inicio y barra /64 | Únicas correctas / erróneas de la mezcla aprendida | Únicas correctas / erróneas por acuerdo |
|---|---:|---:|---:|---:|
| Ocho PMU | 43 | 51 | 50 / 10 | 21 / 0 |
| Sin PMU29 | 44 | 53 | 51 / 8 | 20 / 0 |
| Pérdida temporal, secundaria | 40 | 51 | 50 / 9 | 24 / 1 |

La prueba de signos bilateral en los 32 bloques dio diez mejoras, cero retrocesos y 22 empates para el indicador primario de inicio y primera fuente, con p = 0,001953. La diferencia fue +13,28 puntos porcentuales, IC del 95 % [6,25, 20,31] por 20 000 remuestreos de bloques. Las vistas correlacionadas permanecen juntas. Estos resultados pertenecen a una consulta binaria de torque con un control de ausencia. El artículo evalúa las siete clases con otro reloj y otro denominador.

## Por qué sigue fallando la barra única

En las dos vistas primarias la mezcla aprendida situó primero a BUS35 en sus 64 casos y a BUS36 en 40/64. Sus 18 únicas equivocadas corresponden a BUS36 declarado como BUS35. Exigir acuerdo entre las dos mezclas dio 41 únicas correctas, todas de BUS35. Esa política deja a BUS36 sin una única acertada en estas vistas.

![Puntuaciones de los dos torques pareados por bloque y máscara](pares.png)

La figura ordena los bloques por el centro del par dentro de cada vista. Cada fila une los resultados de dos archivos distintos. En los 32 pares de cada vista, BUS35 recibió una puntuación de fuente más alta bajo el torque en 35 que bajo el torque en 36. Ambos extremos cruzaron el umbral de decisión en 19 y 21 pares, respectivamente. El mejor umbral global por vista, elegido con las etiquetas ya abiertas, llegaría a 62/64 en cada vista. Estas comprobaciones usan los pares para diagnosticar el mecanismo. [Datos de la auditoría](pairs.json) · [Código](pair_audit.py)

Una regresión posterior a la apertura, entrenada sobre 39 pares previos por máscara, intentó predecir el centro con el prefijo de un registro individual. Pasó de 51 a 52 primeras barras correctas con ocho PMU y de 53 a 52 sin PMU29. No mejoró el total. [Diagnóstico exploratorio](center_probe.json)

## Reproducción

Desde la raíz del proyecto, con las dependencias de P07, los siguientes comandos vuelven a leer los archivos publicados y verifican resultados. El último regenera la figura diagnóstica.

~~~powershell
python cli/modal_replay.py
python cli/modal_holdout.py verify
python reproducibility/modal_holdout_20261212/pair_audit.py
python reproducibility/modal_holdout_20261212/center_probe.py
python -m pytest -q tests/test_modal_torque.py tests/test_continuation_torque.py tests/test_heldout_line_torque.py
python reproducibility/modal_holdout_20261212/plot_pairs.py
~~~

Para producir una réplica desde destinos limpios se requiere además el entorno nativo ANDES de P07. El orden es modal_replay.py --write y las acciones freeze, generate, predict y grade de [modal_holdout.py](../../cli/modal_holdout.py). Los archivos originales se crean en modo exclusivo.
