# Qué cambiar en el diagnóstico de siete eventos con PMU dispersas

Revisión técnica del 2 de diciembre de 2026. El objetivo sigue siendo detectar, clasificar y localizar siete clases en la red de 39 barras. La salida normal es el silencio. Un evento mixto exige identificar el generador y la PMU perdida. La pregunta que mejor conecta el artículo con los diez documentos es **qué parte de una nueva lectura exige una intervención adicional cuando ya se conoce algo de la recuperación de la red**.

## Dónde se pierde el diagnóstico

Reconté las declaraciones del panel ANDES ya abierto. Los tres lectores recibieron las mismas 555 trayectorias. El límite de 1,5 s incluye procesamiento y cola. El observador con catálogo ANDES conoce las ecuaciones nominales de esa planta. Se reservaron trayectorias y etiquetas de evaluación, mientras que el catálogo físico sí contiene las identidades de activos. [Protocolo](../tables/generated/v3_andes_protocol.json) · [Resultados y diferencias pareadas](../tables/generated/v3_andes_results.json) · [Declaraciones por evento](../tables/generated/v3_andes_events.csv)

| Lector | Detectó / 510 | Familia / 510 | Familia y todos los activos / 510 | Macro-F1 | Extras |
|---|---:|---:|---:|---:|---:|
| Observador con catálogo ANDES | 470 | 455 | 447 | 0,882 | 75 |
| Observador original | 380 | 238 | 183 | 0,512 | 242 |
| ExtraTrees congelado | 369 | 318 | 183 | 0,683 | 181 |

**Dos decisiones para un único inicio.** En las ocho trayectorias cuyo primer evento fue un torque en la barra 32, el observador publicó primero «carga en 27», entre 0,58 y 0,68 s, y después «torque en 32», entre 0,85 y 0,95 s. El protocolo empareja la primera declaración elegible. En los ocho casos se perdió la familia y la declaración correcta contó como extra. Se puede reproducir con los registros 22, 58, 112, 166, 350, 445, 502 y 521, restando a cada tiempo de entrega el inicio en reportes dividido por 30. La mejora aquí consiste en resolver la competencia entre hipótesis antes de emitir. Cambiar el emparejamiento después de abrir las etiquetas alteraría el examen.

**Falta de evidencia en parte de las recuperaciones.** Cuando el torque fue el segundo evento, el observador ubicó 27/60 tras una falla y 19/30 tras una apertura. En la barra 38 se perdieron 25 de 37 segundos torques, y otros 11 se ubicaron bien. En la barra 35 se perdieron 10 de 26 y se ubicaron bien 12. En la 32 se perdió uno de 27 y se ubicaron bien 23. En cambio, las fallas y aperturas se clasificaron correctamente en 240/240 casos y se ubicaron en 239/240. Es razonable conservar ese mecanismo como referencia para las pruebas de regresión.

**Qué deja pasar el propio filtro.** Recalculé las firmas del catálogo congelado de diez máquinas, con ocho PMU disponibles, inicio fijo y la ventana nativa de 12 reportes previos y 24 posteriores. Sea $s_j$ la firma escalada y sin tendencia y $U$ la base ortonormal de oscilación libre, escrita por columnas. La tabla da $100\|(I-UU^\top)s_j\|^2/\|s_j\|^2$. Es una fracción de energía en las coordenadas del observador. Su valor por sí solo no mide detectabilidad bajo ruido.

| Máquina | Base ordinaria (20 modos) | Base tras transición eléctrica (34 modos) |
|---|---:|---:|
| 32 | 14,28 % | 2,69 % |
| 35 | 2,65 % | 1,55 % |
| 36 | 2,85 % | 1,59 % |
| 38 | 5,69 % | 0,99 % |

Con la segunda base, el coseno de las firmas proyectadas de 35 y 36 vale 0,956. Sin embargo, entre los 26 segundos torques reales en 35 solo uno acabó etiquetado como torque en 36. Hay más pérdidas de detección que confusiones entre esas dos barras. La geometría orienta una prueba de sensibilidad y la frecuencia de errores se obtiene del registro. El cálculo usa `operators(255, after_electrical)`, `torque_history.npz` y `recovery_training.npz` del paquete congelado, cuyos identificadores figuran en el [protocolo](../tables/generated/v3_andes_protocol.json).

De las 75 extras, 49 son declaraciones de torque, 16 de carga, cinco mixtas, cuatro de apertura y una de corrupción. Incluso suprimiendo retrospectivamente las 49 de torque quedarían 26. Para alcanzar 0,96 en diagnóstico exacto en un panel de este tamaño harían falta al menos 490/510, 43 más que los observados. Estas cuentas explican por qué conviene probar conjuntamente la recuperación y la decisión de publicación.

## Una formulación que vale la pena probar

Para cada posible inicio, todas las causas deben explicar **los mismos reportes disponibles en el mismo instante**. La hipótesis nula prolonga el evento ya declarado, su despeje y la recuperación de las máquinas. Las alternativas cambian el shunt de una barra, el estado de una rama, la inyección de carga o el par mecánico. La pérdida de una PMU aporta evidencia mediante su bandera y retira sus fasores del ajuste. Un sesgo modifica la ecuación de medida de ese instrumento. La alternativa mixta aplica el torque y la pérdida en una sola predicción. Esto mantiene las siete etiquetas y permite que una lectura provisional de carga compita con una de torque para el mismo inicio.

El grafo interviene en la física de cada predicción. Para un estado de interruptores $q$, la ecuación algebraica $0=g_q(x,v,u)$ impone Kirchhoff con $Y_q$, y $\dot x=f_q(x,v,u)$ contiene la dinámica mecánica. En un tramo regular, una perturbación del estado modifica los voltajes según $v_x=-g_v^{-1}g_x$. Así, el Jacobiano dinámico efectivo es $A=f_x-f_vg_v^{-1}g_x$. La entrada de torque actúa primero en la aceleración. Una carga o una apertura puede cambiar el fasor en el mismo reporte. Después de un despeje deben propagarse los estados que dejaron la falla y sus controles. La secante de la nota de gran señal permite comprobar la aproximación lineal en el modelo clásico. Para las máquinas detalladas de ANDES, la referencia de esa comprobación debe ser un par de trayectorias no lineales de la propia planta.

**Cambiar la hipótesis de recuperación.** Hoy, después de cualquier transición eléctrica, el lector de torque proyecta sobre la misma base ampliada aprendida con seis fallas de desarrollo. Propongo que la historia PMU anterior al posible segundo evento determine una media de recuperación $\mu_0$ y una incertidumbre sobre el estado $P^-$. Si $O$ propaga esa incertidumbre a los fasores disponibles de la ventana, el modelo local de trabajo es

$$
r=y-\mu_0,\qquad \Sigma=R+OP^-O^\top,\qquad
r\mid H_0\sim\mathcal N(0,\Sigma),\qquad
r\mid H_{j,a,\tau}\sim\mathcal N(a g_{j,\tau},\Sigma).
$$

$R$ incluye ruido de medida y discrepancia predictiva restante, con correlación temporal cuando corresponda. $g_{j,\tau}$ compara la trayectoria recuperándose con la misma trayectoria sometida a una nueva entrada en el activo $j$ desde $\tau$. En coordenadas observadas, para una amplitud e inicio fijados y una covarianza compartida, la log-razón de verosimilitudes es

$$
\ell_{j,a,\tau}=a g_{j,\tau}^{\top}\Sigma^{-1}r
-\tfrac12 a^2g_{j,\tau}^{\top}\Sigma^{-1}g_{j,\tau}.
$$

Una oscilación compatible con la historia recibe poco peso en las direcciones donde la recuperación es incierta. Una dirección bien predicha sigue aportando evidencia, incluso si pertenece al espacio de oscilación libre. Esta es la diferencia comprobable con borrar todo ese espacio. Para incertidumbre de amplitud e inicio, se promedia $\exp(\ell)$ con sus distribuciones fijadas en desarrollo. Si una hipótesis cambia la covarianza, se usa la densidad predictiva completa, incluido el término de determinante. Las hipótesis de medida incorporan la probabilidad de la máscara una sola vez. Si varios estados previos o modos siguen siendo plausibles, se promedian sus predicciones con pesos calculados antes del inicio candidato.

**Una sola publicación por inicio, con derecho a silencio.** Con todas las alternativas evaluadas en el prefijo disponible, elegir la acción que minimice la pérdida posterior esperada permite penalizar por separado una extra, una omisión, una familia incorrecta y una localización incorrecta. Es óptima para ese instante bajo las distribuciones y costes especificados. La decisión de esperar otro reporte exige valorar cuánto puede cambiar el diagnóstico frente al coste de esperar y al plazo que queda. El registro de las causas que siguen activas debe permitir un segundo inicio genuino, incluso en el mismo activo. Bloquear todas las declaraciones durante un intervalo fijo comprometería esa capacidad.

**Qué se puede distinguir antes de 1,5 s.** A un tiempo de decisión y una máscara dados, comparar la predicción de cada causa con la alternativa admisible más cercana. Para dos medias fijas con ruido gaussiano de la misma covarianza, sea $d^2=(\mu_i-\mu_j)^\top\Sigma^{-1}(\mu_i-\mu_j)$. Con dos hipótesis equiprobables el error mínimo es $\Phi(-d/2)$, donde $\Phi$ es la distribución normal estándar acumulada. Esto permite separar dos preguntas con los mismos datos: si se distingue un torque en 38 de la recuperación sola y si se distingue un torque en 35 de uno en 36. Al variar inicio, estado o amplitud hay que recalcular la distancia. Admitir amplitudes arbitrariamente próximas a cero hace trivial la distancia mínima frente al silencio. El coseno 0,956 de las firmas mide semejanza de forma; para traducirlo a error también hacen falta amplitud y covarianza.

La proyección sobre subespacios, el estimador gaussiano y el uso de covarianza predictiva tienen antecedentes, también en el propio proyecto. La contribución que merece medirse es **qué intervenciones adicionales se pueden identificar desde las PMU supervivientes, condicionando la evidencia al despeje y resolviendo conjuntamente la causa física e instrumental antes del plazo**. Una implementación anterior que ajustaba la historia retuvo 16/16 torques verdaderos y también 10/10 extras en desarrollo. En otra planta reducida, condicionar la media a una carga anterior apenas cambió la clasificación. Ambas son referencias necesarias para juzgar el beneficio adicional. [Ensayo histórico de condicionamiento](../sections/article_history_conditioning.tex) · [Antecedente de filtrado en subespacios](https://doi.org/10.1109/78.301849)

## Qué aporta cada lectura

Páginas del archivo PDF, contando la portada. Las tres notas de métodos proponen formulaciones. Sus comprobaciones algebraicas y los resultados históricos que citan tienen un alcance distinto del de una evaluación prospectiva del estimador aquí descrito.

| Documento | Pasaje pertinente | Uso en este artículo |
|---|---|---|
| *Decodificación conjunta de eventos de red y fallas de PMU* | pp. 2–5, historia de recuperación, evidencia y decisión mixta | Formular una causa física y un estado instrumental por episodio. Mantener separadas la optimalidad a tiempo fijo y cualquier futura garantía secuencial. |
| *Large-signal event decoding* | pp. 2–5, elevación fasorial, secante y separación | Comparar la firma tangente con dos trayectorias no lineales. La identidad clásica depende de ambas trayectorias. Su comprobación numérica en seis barras verifica álgebra y deja abierta la mejora en ANDES. |
| *Inferencia física bayesiana para detectar, clasificar y localizar eventos* | pp. 1–5, operador de medida, eliminación algebraica, borrados | Usar las filas de los terminales disponibles y comparar trayectorias admitiendo variación de amplitud, inicio y estado previo. Con los mismos fasores, derivar frecuencia no crea una medida independiente. |
| Milano y Ortega Manjavacas, *Frequency Variations in Power Systems* | pp. 167–171, 176–179 y 253–271, divisor de frecuencia y estimación de velocidades | Comprobar la pauta espacial que predice cada máquina en las fases medidas. El divisor aproxima las frecuencias locales bajo hipótesis de red y carga. El retardo de la estimación PMU y el ruido deben reflejarse en la prueba. [Artículo original de los autores](https://doi.org/10.1109/TPWRS.2016.2569563) |
| Aksoy y Taft, *Connectivity, Centrality, and Bottleneckedness* | pp. 10–21 y 25, cortes, centralidades y alcance | Usar cortes como descriptores de las ramas en un mapa de errores. Para explicar qué activos distingue el instrumento se necesitan distancias entre firmas eléctricas observadas. |
| Daniel Duncan, *Power Grid Modeling Using Graph Theory and Machine Learning Techniques* | pp. 15–27, subgrafos y agrupación por distancia eléctrica | La distancia eléctrica sirve para estratificar pares de activos al presentar resultados. Los ejemplos comparan redes estáticas y dejan abierta la identificación dinámica. |
| Ding, Han y Ning, *Distributed Control and Optimization of Networked Microgrids* | pp. 59–81 y 83–101, comunicación activada por eventos, retardos | Distinguir tiempo de medición, comunicación y decisión. Su evento decide cuándo transmite un controlador de microrred. La magnitud inferida en este artículo es una perturbación física o instrumental. |
| *Desarrollo del paper A v4*, sobre generación GFL | pp. 1–5 y 8–9, límites de inercia y de lazos PLL | La mezcla de máquinas y convertidores puede definir un futuro cambio de planta. Los teoremas del modelo de control y las pruebas sintéticas no demuestran detectabilidad en la IEEE-39. |
| Marcos Masip, *Graph Theoretic Framework of Dynamical Systems Through the Boundary Polynomial* | pp. 2–8, equilibrios y ciclos en sistemas planos | No ofrece una relación entre las siete causas, $Y_q$ y los terminales observados. No lo incorporaría a la derivación. |
| *Advanced Theory of Dynamical Systems*, hoja de ejercicios | pp. 1–2, recurrencia, ergodicidad y mezcla | No permite asumir independencia de ventanas sucesivas. Mantendría el remuestreo por bloque de operación ya adoptado en el artículo. |

## Experimento decisivo y edición del artículo

1. **Distinguir señal física y error de modelado.** En desarrollo, simular por pares la misma falla o apertura seguida de recuperación sola o de un segundo torque. Repetir para 32, 35, 36 y 38, alternando signo cuando el protocolo lo admita, amplitud, intervalo y punto de operación. Incluir controles con cambios de carga genuinos, en particular en la 27, y segundas intervenciones genuinas con poca separación. La diferencia entre simulaciones gemelas mide la señal disponible. Cada lector en evaluación solo recibe una trayectoria y sus PMU.
2. **Separar tres efectos.** Comparar el lector congelado, el mismo lector con decisión común de publicación, este último con media de recuperación condicionada, y finalmente con media y covarianza condicionadas. Contrastar tangente y secante donde el modelo lineal discrepe del par simulado. Medir en qué reporte se distingue el torque de la recuperación y de la mejor carga alternativa. Comprobar si se conservan los 240 diagnósticos de familia de falla/apertura por cada 240 casos comparables en desarrollo. Evaluar las máscaras de PMU, ruido angular, sincronismo e impedancia de falla fuera del valor nominal. Las diferencias de fase o de frecuencia obtenidas de los mismos canales requieren un modelo conjunto de sus errores.
3. **Congelar y abrir una única prueba confirmatoria nueva.** Fijar distribuciones, umbrales, pesos de pérdida y regla de publicación antes del sorteo. Comparar el observador actual, el sucesor, el bosque congelado y un bosque con acceso al mismo desarrollo ANDES. Usar las mismas siete clases, activos reservados de las etiquetas de ajuste, controles tranquilos y de recuperación, y 1,5 s de reloj con la cola incluida. Evaluar las predicciones en su orden real. Informar las cuatro métricas, las extras por familia, las tasas por hora de exposición y los intervalos pareados por bloque. El criterio sigue siendo ≥0,96 en cada métrica y ≤7 extras en un panel de igual exposición.
4. **Hacer legible la sección III.** Abrir con una trayectoria que muestre qué habría publicado el lector en tiempo real. La secuencia de la barra 32 ilustraría cómo una primera explicación plausible puede costar simultáneamente un acierto y una extra. Después, presentar el modelo de medida, la competencia entre causas y la regla de emisión. En resultados, colocar al lado un segundo torque omitido de la barra 38 para que se vea la diferencia entre un fallo de arbitraje y uno de detección. Los resultados de una nueva formulación pertenecen a esa comparación prospectiva cuando exista. El artículo actual ya puede sostener una mejora de 51,8 puntos porcentuales en diagnóstico exacto frente al bosque congelado en la planta nominal conocida, con intervalo pareado del 95 % de 47,5 a 55,7 puntos.
