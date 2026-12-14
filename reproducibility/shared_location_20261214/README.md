# ¿Qué gana P07 si todos pueden localizar las mismas fuentes?

Ensayo exploratorio del 14 de diciembre de 2026. Se mantienen separados los resultados anteriores del manuscrito, el análisis retrospectivo de errores y una réplica en otro archivo histórico de ANDES. Todos los lectores nuevos son forenses. Pueden ver muestras futuras. La prueba causal del artículo exige entrega en 1,5 s y no es comparable con este ejercicio.

## 1. Intercambiar únicamente el localizador

Se conservaron las llamadas guardadas del [estudio 70/30](../seven_7030/README.md). La prueba verifica que se mantienen tiempos, clases, PMU afectadas y cantidad de llamadas, incluidas las sobrantes. Cada lector propone ventanas diferentes. Se controló el acceso al mismo banco durante la localización, sin igualar los disparadores ni la información previa de entrenamiento.

Para cada llamada se examinan desplazamientos enteros de hasta ocho reportes respecto al inicio predicho. Ninguno cambia el tiempo que se puntúa. Para falla, línea y carga se usan cuatro incrementos con terminales válidos. Para torque y mixto se usan los diez generadores, una ventana fija desde 20 reportes antes hasta 24 después, terminales completos y un proyector que elimina una recta por canal de la observación y de cada firma. La proyección es una aproximación local de la recuperación. Se escoge la firma de la familia predicha con mayor reducción de error al ajustar una amplitud positiva libre.

\[
g(s,x)=\|x\|^2-\min_{a\geq 0}\|x-as\|^2
      =\frac{\max(0,s^\top x)^2}{s^\top s}.
\]

Una firma de energía cero no contribuye. Un empate sin ganancia positiva conserva la fuente del lector. Se utiliza el [banco de firmas anterior](../seven_unified_20261210/forcing_bank.npz), que incorpora respuestas nominales y aproximaciones físicas. La comparación se refiere a la primera fuente, sin asignar a las nuevas decisiones probabilidades del estimador anterior.

[Reproducción del análisis](../../cli/shared_location_audit.py) · [Resultados por clase y bloque](results.json)

| Panel amplio anterior, 510 eventos | Original | Compartir fallas, líneas y cargas | Compartir también torque | Extra |
|---|---:|---:|---:|---:|
| P07 70/30 | 63 | 71 | 97 | 215 |
| P07 con atlas | 260 | 268 | 294 | 169 |
| ExtraTrees | 79 | 208 | 257 | 12 |
| GNN | 110 | 214 | 270 | 70 |
| Transformer | 99 | 148 | 156 | 0 |

El acceso al banco cambia la comparación. Con el localizador compartido, ExtraTrees alcanza F1 conjunto de 61,8 % frente a 57,9 % para el atlas. En el catálogo de desarrollo conocido, ampliar la localización del torque reduce el resultado de P07 de 312 a 286 sobre 312. Se debe evaluar la ambigüedad entre fuentes competidoras. El cambio de método también modifica la representación de la recuperación y no permite atribuir la caída sólo a tener más candidatos.

## 2. Combinar los lectores

El [protocolo](protocol.json) y la [implementación](../../cli/shared_fusion.py) quedaron en el commit 36523b1 antes de ejecutar la combinación en el archivo de recuperación. El primer panel sirvió para elegir las reglas. La réplica usa el archivo histórico torque_recovery, semilla 1660230701, con el mismo simulador y las mismas familias de fuentes. Es otra realización del mismo entorno, ya usada en P07. No es una validación externa ni una prueba frente al estado del arte.

La variante mínima mantiene ExtraTrees salvo para líneas, donde usa el atlas y exige un cambio posterior de signo opuesto entre 8 y 90 muestras. La variante completa conserva las propuestas del bosque para falla, carga y sesgo, detecta la pérdida mediante la disponibilidad, pide al menos un voto mixto cercano a una caída y exige coincidencia de dos de los tres lectores aprendidos para un torque aislado. Ambas usan el localizador compartido. Son reglas de decisión diseñadas sobre errores observados, sin demostración de optimalidad. La comparación incluye un coste de inferencia mayor para la combinación.

La condición principal exige superar a ExtraTrees y a la GNN con el mismo localizador en aciertos completos, sin aumentar las llamadas extra frente a ninguno. El análisis abarca las siete clases y todos los registros, incluso los tranquilos. Para una conclusión sobre publicación se necesita una prueba prospectiva con ubicaciones y condiciones nuevas, presupuesto de alarmas fijado en calibración y reloj de entrega común.

## 3. Réplica retrospectiva en 555 registros

El commit 5eaa8cc contiene las [predicciones](calls.json) guardadas antes de puntuar. Se usaron los pesos y umbrales del ensayo 70/30 sin reentrenamiento. El programa de predicción no importa ANDES. Los ocho terminales aportan magnitud y ángulo de tensión y corriente, con una máscara de disponibilidad. El algoritmo de evaluación empareja tiempos uno a uno con tolerancia de ocho reportes a 30 Hz. Sólo entonces comprueba la clase y los activos, incluidos ambos extremos de línea o el generador y la PMU del evento mixto.

| Localizador común, 510 eventos | Emparejados | Clase correcta | Completos | Extra | F1 conjunto |
|---|---:|---:|---:|---:|---:|
| ExtraTrees | 310 | 304 | 232 | 15 | 55,6 % |
| GNN | 400 | 317 | 242 | 69 | 49,4 % |
| Transformer temporal | 188 | 188 | 137 | 1 | 39,2 % |
| P07 con atlas | 339 | 319 | 279 | 163 | 55,1 % |
| ExtraTrees con cambio de detector de líneas | 386 | 380 | 309 | 24 | 67,2 % |
| Combinación completa | 399 | 399 | 327 | 14 | 70,9 % |

El [resultado completo](replication.json) cumple la regla frente a ExtraTrees y GNN. La combinación gana en aciertos completos en 29 de 30 bloques frente a ExtraTrees, con un empate, y en 27 frente a GNN, con dos empates y una derrota. El Transformer tiene menos llamadas extra. La GNN empareja un evento más. La regla no garantiza una tasa de falsas alarmas fuera de esta población.

El F1 conjunto se calcula como dos veces los aciertos completos dividido por la suma de eventos reales y llamadas emitidas. La combinación entrega 413 llamadas. De ellas, 327 aciertan el diagnóstico completo, 72 fallan en la ubicación y 14 quedan sin pareja temporal. Hay 111 eventos sin detectar. La precisión conjunta es 79,2 % y la sensibilidad conjunta 64,1 %. Las 14 llamadas sobrantes aparecen en archivos con actividad. Ninguno de los 165 archivos tranquilos recibe una llamada.

| Clase | Eventos | Detecciones de la combinación | Completos con ExtraTrees | Completos con la combinación | Extra de la combinación |
|---|---:|---:|---:|---:|---:|
| Falla en barra | 120 | 119 | 89 | 89 | 0 |
| Maniobra de línea | 120 | 104 | 24 | 101 | 9 |
| Torque | 120 | 53 | 40 | 33 | 4 |
| Cambio de carga | 60 | 33 | 24 | 24 | 1 |
| Pérdida de PMU | 30 | 30 | 9 | 30 | 0 |
| Torque y pérdida de PMU | 30 | 30 | 16 | 20 | 0 |
| Sesgo instrumental | 30 | 30 | 30 | 30 | 0 |

El cambio de detector de líneas explica 77 de los 95 aciertos adicionales frente al bosque. La comprobación de inversión presupone reconexión dentro de la ventana y podría perder aperturas sostenidas. Las otras reglas suman 18 aciertos netos y retiran diez llamadas extra frente a la variante mínima. La votación pierde siete torques aislados frente al bosque. El siguiente ensayo debe distinguir el pulso de la recuperación y comparar la votación con una decisión calibrada.

## 4. ¿Se mantiene la mejora?

En la [comprobación posterior](../../cli/shared_stress.py) se reutilizaron las llamadas del catálogo conocido y sus dos enmascaramientos. En RAW0001 se ejecutaron de nuevo todos los lectores con la secuencia positiva, las ventanas y la convención de simultaneidad del ensayo 70/30. El programa exige que los resultados de cada lector original coincidan con los históricos. Las reglas de la combinación permanecieron fijas. Cada celda muestra aciertos completos y, entre paréntesis, llamadas extra. Las dos retiradas de PMU conservan el subconjunto físico del protocolo original. Son vistas de las mismas trayectorias.

| Datos | P07 70/30 original | ExtraTrees compartido | GNN compartida | Combinación |
|---|---:|---:|---:|---:|
| Catálogo conocido, 312 eventos | 312 (0) | 275 (0) | 286 (0) | 284 (0) |
| Sin PMU29, 240 eventos | 240 (0) | 213 (0) | 213 (0) | 213 (0) |
| Sin PMU39, 240 eventos | 231 (0) | 217 (3) | 219 (6) | 217 (1) |
| RAW0001, 12 etiquetas | 4 (9) | 0 (3) | 1 (61) | 4 (3) |

Los [resultados por clase](stress.json) muestran dos problemas distintos. En el catálogo conocido los 312 inicios y clases son correctos, pero el localizador de la combinación falla en 27 torques y un mixto. En RAW0001 sólo recupera las cuatro pérdidas de datos. No identifica ninguna de las cuatro perturbaciones puramente físicas, el mixto ni los tres sesgos. La variante previa con secuencias ABC adicionales alcanzó 7/12 y siete llamadas extra. Las doce etiquetas de un único registro no bastan para estimar la generalización. Se conserva el lector anterior.

## 5. Hipótesis para el próximo ensayo

Se propone conservar el detector de líneas como generador de candidatos y que compitan en cada inicio la fuente del lector anterior y las alternativas del banco amplio. Un candidato h especifica inicio, clase y activos. Para evitar elegir el lector conociendo el panel, estimar sus dos probabilidades con predicciones de validación cruzada por bloques, reservando ubicaciones completas. Las entradas z incluirían máscara, margen entre las dos mejores firmas, evidencia durante el pulso y la recuperación, error del ajuste previo y acuerdo de los lectores.

\[
U(h\mid z) = P(\text{diagnóstico completo de }h \mid z)
              -\lambda P(\text{llamada sin pareja de }h \mid z).
\]

Con utilidad uno por acierto, coste \(\lambda\) por llamada sobrante y cero por ubicación errónea o silencio, esta es la utilidad esperada de una propuesta aislada. Un error de ubicación no es necesariamente una llamada sin pareja. Para candidatos mutuamente excluyentes se elige el de mayor utilidad positiva o se guarda silencio. La calibración debe fijar el coste y la resolución de duplicados antes de evaluar eventos superpuestos. Esta decisión local no demuestra optimalidad global. El estudio anterior no ha entrenado este selector.

Para comparar con métodos recientes, [PI-MSA, IEEE TII 2026](https://doi.org/10.1109/TII.2026.3682628) es la referencia prioritaria para inferencia conjunta en barras y ramas. [MTL-GNN, IEEE TPWRS 2025](https://epublications.marquette.edu/comp_fac/97/) sirve para contrastar el subconjunto de fallas con parámetros físicos. Hay que identificar claramente las adaptaciones al IEEE-39 y a las ocho PMU. Ninguno de los dos se ejecutó en este estudio. Una comparación justa debe controlar las ubicaciones de ajuste y prueba, referencias físicas disponibles, presupuesto de ajuste y cómputo, ventana futura y alarmas permitidas. Conviene separar aperturas sostenidas de reconexiones e incluir normales largos y eventos con sensor ausente. Las métricas prioritarias son F1 conjunto, aciertos por clase, llamadas extra por hora y cobertura de ubicación única a riesgo fijo.

## Reproducción

Desde la raíz, con el entorno, los archivos históricos de ANDES y los CSV de competencia descritos en el [ensayo 70/30](../seven_7030/README.md), ejecutar los comandos siguientes. Los archivos externos requeridos no se redistribuyen aquí.

    python -m cli.shared_location_audit
    python -m cli.shared_fusion grade
    python -m cli.shared_stress
    python -m pytest -q tests/test_panel7030.py tests/test_shared_location.py

Para generar el protocolo y las predicciones desde cero en una copia de laboratorio con las salidas correspondientes vacías, ejecutar primero «python -m cli.shared_fusion freeze» y después «python -m cli.shared_fusion predict» antes de puntuar. Ambos pasos crean archivos de forma exclusiva. La comparación con las predicciones selladas debe incluir su huella en replication.json.
