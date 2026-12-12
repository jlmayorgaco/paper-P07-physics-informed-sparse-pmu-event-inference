# P07 con división por bloques 70/30

[Informe de seis gráficas para la defensa](defensa.pdf) · [Protocolo y huellas](freeze.json) · [Puntuación completa](results.json) · [Diagnóstico por duración, fuente y tiempo](diagnosis.json) · [Auditoría de PMU39](mask39.json)

## Decisión

P07 reconoce las siete clases dentro del catálogo controlado. Empata con la versión anterior. La evidencia no permite recomendar el reemplazo general del lector previo ni declarar resuelta la transferencia. En el panel más amplio, las referencias de inicio mejoran la localización de fallas y maniobras. El coste principal sigue siendo inventar un torque durante una recuperación. En el registro largo, la señal trifásica adicional recupera anomalías instrumentales y sigue pendiente la atribución física.

## Qué se congeló

La unidad de partición es una realización de planta y ruido, con nueve archivos relacionados. El [diseño](design.json) reserva bloques completos. Semillas nativas, semillas de ruido añadido y archivos no cruzan la separación. Las vistas con otras máscaras y los ejemplos superpuestos quedan en el grupo del que se generaron.

| Etapa | Bloques | Archivos previstos | Archivos disponibles | Eventos disponibles |
|---|---:|---:|---:|---:|
| Entrenamiento | 46 | 414 | 411 | 593 |
| Calibración | 10 | 90 | 84 | 120 |
| Prueba nueva | 24 | 216 | 216 | 312 |

El 70 % incluye la calibración. Se reutilizaron 38 bloques de la [campaña previa](../seven_compare_20261212/README.md), incluido su antiguo examen, exclusivamente para entrenar esta versión. Se generaron 42 bloques nuevos, ocho de ajuste, diez de calibración y 24 de prueba. ANDES no completó tres archivos de entrenamiento y seis de calibración. Se conservan sus [recibos de ajuste](train.json) y [calibración](cal.json). La prueba nueva se ejecutó íntegra. Las doce etiquetas SGSMA y el panel ANDES histórico no intervienen en el nuevo ajuste empírico. Ambos habían sido examinados anteriormente en el proyecto.

Se congelaron código, parámetros, umbrales, semillas, archivos y reglas antes de simular la prueba en el commit a74b88e. Las llamadas se guardaron antes de puntuarlas en b735104 para los archivos históricos, 15fa0fd para la prueba principal y ee93008 para las máscaras. El adaptador de evaluación del panel histórico se corrigió para leer la barra de la clase 6 de su campo source, que en ese formato reemplaza al campo bus. No cambió ninguna predicción.

### Lectores

- **P07 70/30** recalcula firmas y segundo momento de recuperación con 411 archivos. Conserva la proyección sobre el grafo eléctrico reducido y evalúa la [masa posterior de amplitud compatible](../../models/seven_support.py) tras integrar tiempo, fuente y duración. Se adopta un umbral de 125 por el desempate de la [calibración](p07.json). Las [ecuaciones](../seven_compare_20261212/method.md) explican las hipótesis del estimador. El filtro de amplitud complementa el ajuste normal de esas ecuaciones. La inferencia completa sigue teniendo búsqueda discreta y umbrales.
- **P07 anterior** mantiene su banco, regla de amplitud y umbral de 100. Es el comparador directo de continuidad.
- **P07 + atlas** incorpora una biblioteca histórica independiente de 39 fallas, 46 maniobras y 19 cambios de carga. Compara los cuatro incrementos del inicio por proyección de amplitud. Esto habilita más activos y relaja la coincidencia con una duración concreta. Mantiene las dos fuentes de torque. Su ventaja mezcla cobertura y algoritmo. No debe presentarse como una comparación con igual información previa.
- **GNN y Transformer temporal (TNN)** promedian probabilidades de dos semillas por arquitectura, con 24 épocas por semilla, objetivos de clase y activo, ventanas negativas aleatorias y de cambio brusco, y ejemplos de indisponibilidad permanente de un terminal. **ExtraTrees** usa 600 árboles y 1320 características por ventana. Los cuatro lectores principales reciben el mismo archivo completo de ocho PMU y ninguna hora de inicio. La plantilla física, las referencias por pares y la selección de candidatos difieren entre métodos.
- **Atlas + ABC** es una sensibilidad exclusiva de RAW0001. Utiliza además desequilibrio de secuencias negativa y cero sobre las tres fases, normalizado en los primeros 90 reportes. La prueba utiliza un criterio histórico de P07. Esta variante tiene entradas adicionales.

### Medición

Cada evento se empareja una sola vez por distancia temporal de inicio de hasta ocho reportes (267 ms a 30 Hz) antes de mirar clase y ubicación. Para clase 2 se exigen los dos extremos y para clase 6 la barra y el instrumento. Se evalúa la primera opción aunque el lector entregue varias. Una salida sin pareja cuenta como extra, incluso si corresponde a un evento fuera de tolerancia. Una ubicación errada dentro de tolerancia se registra como error de activo. Las llamadas extra no equivalen necesariamente a falsas alarmas en reposo. El análisis es forense y usa mediciones posteriores al evento. La precisión de la fecha no mide latencia de entrega.

## Evidencia

| Registros | Método | A tiempo | Clase correcta | Completos | Extra |
|---|---|---:|---:|---:|---:|
| ANDES nuevo, 312 eventos | P07 70/30 | 312 | 312 | 312 | 0 |
| | P07 anterior | 312 | 312 | 312 | 0 |
| | P07 + atlas | 312 | 312 | 312 | 0 |
| | Transformer | 309 | 309 | 294 | 0 |
| | ExtraTrees | 307 | 305 | 283 | 0 |
| | GNN | 312 | 312 | 281 | 0 |
| ANDES histórico, 510 eventos | P07 70/30 | 132 | 108 | 63 | 215 |
| | P07 anterior | 157 | 111 | 64 | 350 |
| | P07 + atlas | 337 | 316 | 260 | 169 |
| | Transformer | 186 | 185 | 99 | 0 |
| | ExtraTrees | 310 | 304 | 79 | 12 |
| | GNN | 392 | 314 | 110 | 70 |
| RAW0001, 12 etiquetas | P07 70/30 | 4 | 4 | 4 | 9 |
| | P07 anterior | 6 | 6 | 4 | 15 |
| | P07 + atlas | 4 | 4 | 4 | 9 |
| | Atlas + ABC | 8 | 7 | 7 | 7 |
| | Transformer | 0 | 0 | 0 | 0 |
| | ExtraTrees | 0 | 0 | 0 | 3 |
| | GNN | 5 | 4 | 1 | 61 |

En la prueba de catálogo conocido P07 acertó los 24 torques de BUS35 y los 24 de BUS36 tras maniobra. Eligió una sola barra en los 96 torques simples y mixtos. El percentil 95 del error de inicio fue de dos muestras, con máximo de tres. En los 24 archivos tranquilos hubo cero avisos. La cota superior binomial unilateral de 95 % con 0/24 es aún 11,7 % por archivo si las realizaciones son independientes e intercambiables. No cabe garantizar cero falsas alarmas futuras.

**Comparación pareada.** El intervalo descriptivo de 95 % de la ventaja en aciertos, remuestreando 24 bloques completos 10 000 veces, fue de 12 a 24 frente al Transformer, de 20 a 39 frente a ExtraTrees y de 24 a 38 frente a la GNN. Frente al lector anterior todos los bloques empataron. Las pruebas de signos con Holm de la página 2 comparan el sentido de la diferencia en bloques sin empates. Ninguna de estas cifras es un intervalo de seguridad sobre una red de operación real.

**Sensibilidad.** La retirada continua de PMU29 dejó 240/240 para P07. Sin PMU39 bajó a 231/240, con nueve torques omitidos. El lector anterior logró 240/240 en ambas vistas. La [ablación posterior](mask39.json) encontró 240 con el banco ampliado a umbral 100 y 231 a 125, con y sin el filtro de soporte. Los dos umbrales empataron en calibración. El umbral 100 no se promovió tras mirar la prueba. Hay que repetir con calibración específica por máscara y bloques nuevos.

**Cambio de distribución.** El examen nuevo contiene cuatro barras de falla, cuatro líneas, dos generadores y tres cargas. En el panel de 555 archivos, 344 de 510 fuentes quedaron fuera de ese catálogo. La cota para exactitud de un lector cerrado en esta población era 166/510 incluso con tiempos y clases perfectos. Además, 411/420 intervenciones de clases 1 a 4 tenían duraciones distintas de las nominales. El atlas resolvió 175/344 fuentes externas y 85/166 internas. De sus 169 llamadas adicionales, 133 fueron de torque. Los 165 registros tranquilos de este panel quedaron sin alarmas para los seis lectores. Las extras se concentran en archivos con eventos.

**RAW0001.** Se verificó la sincronía de las ocho series de 161 379 reportes cada una. La [lectura](../../models/transfer7030.py) excluye Event, convierte ABC a secuencia positiva, resta el incremento angular común y une segmentos mediante interiores consecutivos de 480 muestras con contexto. Los extremos usan el valor de borde. Frecuencia y ROCOF no se incorporan como observaciones independientes. El evaluador usa la guía SGSMA y puntúa generación y episodio mixto coincidentes por separado. La presencia de una pérdida durante una llamada de generación induce también una llamada mixta. El cambio de generación en BUS2 es distinto del pulso mecánico modelado en BUS35/36. La falla de BUS39, la maniobra 23–24 y la carga de BUS7 también exceden el catálogo inicial. Los siete aciertos con ABC fueron cuatro pérdidas y tres corrupciones. Las cinco etiquetas restantes, incluidas las dos simultáneas, quedaron sin acierto completo aun al ampliar retrospectivamente la tolerancia a 90 muestras. Las cifras históricas de otros atribuidores del artículo usan lectores y criterios diferentes. Este ensayo no las sustituye.

## Qué exigiría en una defensa

| Objeción | Evidencia actual | Siguiente experimento decisivo |
|---|---|---|
| ¿Se memorizaron realizaciones vecinas? | Páginas 1 y 2, separación por semilla y bloques completos | Reservar líneas y generadores completos y separar repeticiones por familia de planta. Comparar con el mismo catálogo físico en todos los métodos. |
| ¿Qué aporta la física sobre el aprendizaje? | El atlas mejora la cobertura, pero también introduce plantillas adicionales | Factorial de grafo real, sin grafo y grafo permutado, con idénticos candidatos, datos, tiempo de ajuste y umbrales calibrados sin prueba. |
| ¿Cuándo es fiable publicar una barra? | Página 3, pérdida de terminal. Las 96 elecciones únicas cubren sólo dos fuentes de torque | Curvas riesgo frente a cobertura, tamaño del conjunto, Brier y calibración por máscara. Validar sólo probabilidades normalizadas de la misma tarea. |
| ¿Puede operar sin falsas alarmas? | Páginas 4 y 6, omisiones y extras separadas. Los controles tranquilos son cortos | Ensayo de días completos con maniobras benignas y recuperación, tasa de alarmas por hora e intervalos por día, episodios superpuestos y fallas de reloj. |
| ¿Transfiere al registro de competición? | Página 5, inventario completo con disponibilidad, señales y tipos distintos | Generar escalones y cambios sostenidos de P y Q, pérdidas largas y asimetrías ABC. Validar en otro registro o simulador reservado. RAW0001 queda como desarrollo histórico. |
| ¿Es útil en línea? | El barrido es retrospectivo | Curva de aciertos conjuntos frente a retraso causal, presupuesto de cálculo y memoria por informe. Mantener el contrato temporal original del artículo. |

La verificación de preparación del manuscrito mantiene nueve requisitos parciales y dos abiertos. El resultado forense en catálogo conocido no cierra los requisitos del [contrato del artículo](../review_closure.json) ni reemplaza su prueba primaria.

## Uso

El [lector individual](../../cli/locate7030.py) funciona sin ANDES. Requiere el arreglo P07 de 720 × 8 × 5 descrito en [el formato anterior](../seven_compare_20261212/method.md). Desde la raíz se puede ejecutar este ejemplo.

```powershell
python -m zipfile -e reproducibility/seven_7030/test.zip output/seven_7030/example
python -m cli.locate7030 output/seven_7030/example/01f9c3b4659ca394cc9a1c7e.npy
```

Añadir --atlas activa el lector secundario. Para verificar las pruebas usar los siguientes comandos con el entorno registrado en freeze.json.

```powershell
python -m pytest -q tests/test_panel7030.py tests/test_seven_compare.py tests/test_seven_successor.py tests/test_seven_integrated.py
python -m cli.trial7030 check
python -m cli.score7030
python -m cli.audit7030
python -m cli.ablate7030
python -m cli.figures7030
```

La reproducción íntegra del puntaje requiere los CSV locales de SGSMA en el repositorio hermano sgsma_pmu_feature_detector/data/raw0001, su outputs/event_catalog/event_catalog.csv y el panel descrito en [datos ANDES](../../data/README.md) bajo output/andes7_comparison/blind. Los datos externos no se redistribuyen aquí. Las gráficas se regeneran con ReportLab desde results.json sin los CSV. Los scripts de entrenamiento y simulación crean archivos nuevos exclusivamente. La secuencia original, para otra copia de laboratorio con salida vacía y las dependencias históricas instaladas, es panel7030 design train cal, fit7030 gnn tnn trees p07, trial7030 freeze, panel7030 test, trial7030 predict, score7030 y audit7030. Cada módulo se ejecuta con python -m cli seguido de un punto y su nombre. La GNN se calibró cargando sus pesos guardados porque terminó de entrenar antes de completarse la simulación de calibración.
