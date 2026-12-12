# Validación forense conjunta de siete clases tras integrar la localización de torque

**Pregunta del piloto.** Al leer un archivo entero sin conocer los tiempos ni las clases, ¿una decisión de fuente por historia mejora la coincidencia conjunta de tiempo, clase y activos de V2? Se compara V2 original con dos integraciones que refinan el torque usando referencias de reconexión y usando la combinación congelada de física y referencias. [Síntesis matemática del estimador](../../docs/ESTIMADOR_FORENSE_P07.md)

## Diseño registrado

Código, dependencias, umbrales heredados, decisiones y semillas se publicaron en `0163b6d` antes de generar datos nuevos. Las observaciones y sus hashes se publicaron en `45221fb`. Son cuatro bloques independientes, con ocho archivos de 24 s y doce episodios por bloque. Los ocho archivos de cada bloque comparten inercia, estado previo y realizaciones de ruido. Las dos fuentes de torque comparten además amplitud, duración y reloj. Los 32 archivos pudieron generarse. En cada bloque se programaron los siguientes casos.

| Registro por bloque | Qué comprueba |
|---|---|
| Apertura de LINE16–17 seguida de torque en BUS35 y su par en BUS36 | Ocho oportunidades en total de mejorar la fuente tras la maniobra, dos por bloque. |
| Sólo apertura y reconexión de LINE16–17 | Si se confunde la recuperación con un segundo evento. |
| Apertura de LINE6–7 y torque en BUS35 o BUS36 | Si el especialista para LINE16–17 se activa en otra línea. |
| Carga en BUS8 y falla en derivación posterior | Persistencia del diagnóstico de carga y shunt con una historia anterior. |
| Pérdida de una PMU seguida de sesgo de otra | Ruptura de disponibilidad y alteración de magnitud en el instrumento correcto. |
| Torque con pérdida próxima de PMU | El acierto exige identificar el generador y el instrumento dentro de un solo episodio. |
| Tranquilo | Falsa declaración en operación sin evento. |

Se usan los ocho flujos fasoriales de P07 a 30 Hz, con ruido de medición y desajuste de inercia. El predictor queda aislado de ANDES. Los tres brazos comparten cronología y pesos de V2. Una historia puede cambiar la ubicación de torque si sus dos declaraciones son apertura temporal de LINE16–17 y torque simple en BUS35/BUS36, y cumplen los requisitos de tiempo y disponibilidad. La regla exige apertura en reportes 120–254, torque en 300–405, cierre estimado en el prefijo a ocho reportes o menos del cierre de la historia, y ventana PMU completa. La regla comprueba los reportes desde el 119 hasta el 491 inclusive. Fuera de ese dominio se conserva la fuente de V2. El especialista sólo puede abrir un conjunto de dos barras en historias que satisfacen esos criterios. Una primera ubicación de V2 que se conserve fuera del dominio queda sin certificación de fuente única. [Protocolo](protocol.json) · [Regla y tensor](../../models/seven_reclosure.py)

El criterio primario de promoción exige aumentar el total de aciertos conjuntos frente a V2, preservar o mejorar cada clase sin incrementar extras, publicar al menos una única correcta por cada fuente y cero únicas erróneas. El emparejamiento temporal es uno a uno con tolerancia de ocho reportes y se fija antes de verificar la clase y los activos. El criterio de ranking califica la primera barra incluso al publicar dos. La validación de los conjuntos restringidos reporta aparte el número de consultas elegibles en la historia ganadora, las oportunidades totales y el alcance de cada declaración. Las unidades independientes para una comparación pareada son los cuatro bloques. [Código de puntuación](../../cli/seven_reclosure_trial.py)

## Resultado ciego y decisión

Las predicciones quedaron selladas en `d62c2a9` antes de consultar las verdades para puntuar. El híbrido pasó la regla registrada para avanzar a una réplica más amplia. En 32 archivos encontró los 48 inicios dentro de ocho reportes, clasificó los 48, acertó el conteo en los 32 y emitió cero extras. V2 y el control de referencias obtuvieron los mismos resultados temporales y de clase. Las diferencias corresponden a ubicación. [Predicciones selladas](predictions.json) · [Resultados por registro, brazo y clase](results.json)

| Métrica sobre idénticos archivos | V2 | V2 y pronóstico por referencias | V2 y pronóstico físico con referencias |
|---|---:|---:|---:|
| Tiempo, clase y todos los activos correctos | 43/48 | 46/48 | **46/48** |
| Falla en derivación | 4/4 | 4/4 | 4/4 |
| Apertura temporal de línea | 16/16 | 16/16 | 16/16 |
| Torque simple | 8/12 | 11/12 | 11/12 |
| Carga | 4/4 | 4/4 | 4/4 |
| Pérdida PMU | 4/4 | 4/4 | 4/4 |
| Torque con pérdida de PMU, generador y PMU correctos | 3/4 | 3/4 | 3/4 |
| Sesgo PMU | 4/4 | 4/4 | 4/4 |
| Primera barra en los ocho torques objetivo tras LINE16–17 | 5/8 | 8/8 | **8/8** |
| Únicas correctas / únicas publicadas por el especialista | Sin regla de conjunto para este torque | 5/5 | **5/5** |
| Dos barras publicadas por el especialista | Sin regla de conjunto para este torque | 3 | 3 |

El especialista se activó en la historia ganadora de los ocho archivos objetivo y en cero de los otros 24 archivos. En tres bloques corrigió un BUS35 que V2 colocaba en BUS36. El cuarto empató. Los cuatro totales de V2 fueron 12, 11, 9 y 11 de 12. Ambas integraciones alcanzaron 12, 12, 10 y 12. Hubo tres únicas correctas en BUS35 y dos en BUS36. Las tres decisiones dobles incluyeron la verdad. El rango de ocho aciertos incluye esas tres dobles. Los cuatro controles de sólo maniobra y los cuatro tranquilos recibieron el conteo correcto.

Los dos errores restantes se concentran en el bloque 2 y ambos corresponden a BUS35 como BUS36. Uno ocurrió tras la apertura de LINE6–7 y el otro durante un torque con pérdida de PMU29. La PMU del mixto se identificó correctamente. Ambos casos quedan fuera del contexto admitido por el especialista. Aquí la siguiente comparación informativa es un pronóstico específico de maniobra y terminal que tolere máscaras, con pruebas en líneas excluidas del ajuste y bloques independientes que incluyan ambas fuentes. Un primer paso sería contrastar, bajo la misma máscara, el error de pronóstico y el de localización frente a referencias por línea y al clasificador sin sustracción. El resultado actual respalda la integración condicionada en LINE16–17 y deja abierta la contribución incremental de la física a ese pronóstico.

El piloto usa cuatro bloques y un catálogo limitado de ubicaciones, relojes y topologías. La tasa 5/5 se refiere a decisiones únicas de torque efectivamente publicadas. Las otras decisiones de V2 conservan sus reglas previas. La cohorte histórica de 39/44 episodios y el ensayo especializado de 41/48 torques siguen teniendo denominadores propios. [Auditoría de invariantes y de los ocho torques](audit.py)

## Reproducción

En el brazo de referencias, la predicción de la *reconexión* usa únicamente maniobras sin torque. El lector de siete clases y el discriminante espectral posterior se comparten con el híbrido. Ese discriminante incluye un centro previo procedente de las firmas físicas. La comparación aísla la contribución de la física al pronóstico de fondo. [Ajuste del discriminante compartido](../../cli/spectral_torque_trial.py)

Desde la raíz del proyecto, con el entorno de P07 y sus bancos originales disponibles, los siguientes comandos comprueban los archivos observados y sus resultados sellados. El tercero procesa desde cero el registro indicado, sin etiquetas.

~~~powershell
python cli/seven_reclosure_trial.py verify
python reproducibility/seven_reclosure_20261211/audit.py
python cli/read_seven_reclosure.py registro_pmu.npy
~~~

La salida del lector incluye las llamadas de la historia ganadora, activación del especialista, score, peso total de las historias que lo emplean, cotas inferior y superior de presencia por celda, marginal de conteo y tabla del mixto. Los conjuntos de shunt se conservan en su declaración individual. La evidencia de las tres etapas está disponible en el [manifiesto de observaciones](generation.json), el [archivo de las ocho PMU](observations.zip) y las [predicciones](predictions.json).
