# Auditoría técnica y editorial del 3 de diciembre de 2026

Objeto: artículo principal de siete clases con ocho PMU, entrega a 1,5 s y localización de todos los activos requeridos. Dos revisiones independientes con agentes Luna separaron estadística y método. Una tercera reconstruyó la Figura 5. La revisión no entrenó modelos ni generó una nueva cohorte. Los resultados científicos permanecen iguales.

## Dictamen

No recomiendo enviarlo todavía como demostración de un diagnóstico de siete clases que mantiene 0,96 en las cuatro métricas y ≤7 extras. Los ensayos ANDES no cumplen ese criterio. Reescribir el artículo hace sus afirmaciones más precisas, pero no corrige esos fallos experimentales.

La idea útil es comparar una nueva intervención con la recuperación física desde el estado alcanzado y separar el activo físico del instrumento afectado. Esto es una especificación de inferencia con múltiples hipótesis. No prueba que MHT no pueda representar esas historias ni que los clasificadores aprendidos sean incapaces de resolver el problema.

## Reviewer 1: evidencia y estadística

| Observación | Corrección incorporada | Límite que permanece |
|---|---|---|
| Confusión entre replicación y bootstrap | Sección IV distingue los 30 bloques por planta de las 12 000 réplicas de remuestreo. Los estudios reducidos con dos gobernadores conservan 15 bloques independientes. | Los eventos y reportes dentro de un bloque no proporcionan nuevas réplicas independientes. |
| Riesgo de selección de resultados | El texto identifica lectores, plantas, cohortes y relojes. Retiene transferencia fallida, extras y pérdida de sensibilidad de la variante condicional. | Congelar antes de un nuevo sorteo protege ese ensayo frente a reajustes posteriores, pero no borra el desarrollo realizado sobre otros paneles o activos. |
| Incertidumbre de Monte Carlo no explícita | Nuevo script reconstruye tasas y diferencias pareadas por bloque desde los CSV publicados. | Las estimaciones dependen del generador, las condiciones y la política ensayada. No constituyen validación de campo. |
| Múltiples comparaciones | Los intervalos se presentan como puntuales, sin corrección por multiplicidad. | No permiten una declaración simultánea de superioridad de todos los lectores o variantes. |
| Poca calibración de recuperación | Se conserva el dato de cuatro pulsos físicos de calibración y el resultado negativo del ensayo posterior. | Hace falta ampliar calibración antes de congelar otra variante. No usar el ciego actual para escoger un nuevo umbral. |
| Éxito puntual frente a garantía | Se distingue cumplir el criterio de punto estimado de demostrar una precisión poblacional ≥0,96. | El intervalo del estudio reducido cruza 0,96 y sus extras exceden el presupuesto. |

### Recuento independiente de la Figura 5

La figura corresponde al observador **step-arbitrated basado en la planta reducida**, probado en dos paneles de 30 bloques. Cada planta aporta 555 registros, 510 eventos y 165 registros tranquilos.

| Planta | Detectados | Familia | Exactos | Macro-F1 | Extras | Sin coincidencia a tiempo |
|---|---:|---:|---:|---:|---:|---:|
| Reducida | 485 | 480 | 477 | 0,9118 | 55 | 25 |
| ANDES, transferencia | 381 | 260 | 204 | 0,5388 | 254 | 129 |

Las matrices coinciden celda por celda con los JSON publicados y con el registro archivado. En ANDES los extras por clase son `[7, 11, 165, 42, 15, 14, 0]`, en orden falla, apertura, torque, carga, PMU perdida, mixto y corrupción. Todos aparecen en registros con eventos. 181 se entregan después del fin del último evento. Los registros totalmente tranquilos tienen cero extras. Esto no demuestra ausencia de falsas alarmas durante recuperación.

Los 100 extras del lector con respuestas ANDES nativas y la comparación condicional 63→34 proceden de otros ensayos y lectores. No sustituyen los 254 de esta figura. La figura sucesora conserva los conteos, identifica el lector y la transferencia e indica los dos totales. El sombreado se normaliza por fila, de modo que la comparación entre filas debe hacerse con los números.

### Precisión de Monte Carlo

Para tasas con igual número de eventos por bloque se usa `MCSE = SD(tasa por bloque) / sqrt(30)`. Para contrastes se usa la desviación de las diferencias entre lectores dentro de cada bloque.

| Cantidad | Reducida | ANDES |
|---|---:|---:|
| MCSE de detección, puntos porcentuales | 0,70 | 0,98 |
| MCSE de familia, puntos porcentuales | 0,80 | 1,39 |
| MCSE de localización exacta, puntos porcentuales | 0,81 | 1,50 |
| Ganancia exacta frente a ExtraTrees, puntos porcentuales | +36,47 | +2,94 |
| MCSE de esa ganancia, puntos porcentuales | 1,90 | 1,87 |

La pequeña ganancia exacta en la transferencia ANDES tiene un intervalo que incluye cero. Su macro-F1 es inferior al del bosque. No sustenta superioridad general. El MCSE de la media de macro-F1 por bloque no es el del macro-F1 de la matriz agregada, por lo que el script no los confunde.

Comandos sin simulación ni entrenamiento:

```shell
python scripts/audit_primary_statistics.py
python scripts/render_primary_confusion.py --check
python scripts/render_primary_confusion.py
```

El primer comando genera `tables/generated/primary_statistics_audit.json`, con hashes de entradas y validaciones de conteos, matrices y macro-F1 agregado. El segundo valida las fuentes de la figura. El tercero regenera su sucesora, conservando la figura anterior.

## Reviewer 2: método, comparadores y afirmaciones

| Observación | Corrección incorporada | Límite que permanece |
|---|---|---|
| No se reconoce qué lector produce cada resultado | Nueva tabla de lectores en la sección III distingue el banco de firmas calibrado, history refit, recursive, step-arbitrated y plant-matched. | No hay un único algoritmo inalterado detrás de todos los resultados históricos. |
| Posterior físico insuficientemente especificado | Se explicitan priors de familia/sitio, cuadratura, duración, hazard, normalización condicional y calibración logística evento/quietud en 96 registros de desarrollo. | La probabilidad final de evento es calibrada discriminativamente. No es un posterior generativo exacto. |
| Confusión entre óptimo local y global | La política de un intervalo y sus costos fijos quedan separados de MAP de fuente, actualización gaussiana local y ajuste convexo. | No se ha demostrado parada óptima global ni se ha ejecutado sensibilidad a los costos. |
| Comparadores poco explicados | Se describen votos de ExtraTrees, Kalman–GLR, mezcla IMM y CNN temporal, con entradas, modos, ajuste y calibración. | Son implementaciones y adaptaciones concretas, no una evaluación exhaustiva del estado del arte. |
| Li y Wang tratados como reproducción completa | Se aclara que la CNN-F adapta espectro y sustracción, comparte el trigger de los árboles y tiene 40 ventanas físicas, tres de apertura y tres de torque. | Un fallo del trigger impide intentar la clasificación. El resultado no desacredita la arquitectura original ni las CNN en general. |
| Transferencia atribuida a una sola causa | Se explicita el cambio conjunto de dinámica, operación y parametrización del evento. | Hace falta separar esos factores mediante experimentos controlados. |
| Resultados y prosa como bitácora | Resumen e introducción se centran en problema, mecanismo, comparación y límites. Se compactan controles históricos sin alterar sus cifras. | La contribución sigue requiriendo evidencia más fuerte de utilidad bajo desajuste físico. |

El código revisado confirma que el banco Student acumula razones de verosimilitud por trayectoria. Normaliza las masas para inferir familia y sitio condicionados al evento. La política de siete clases desplaza las odds calibradas por un factor 1/16. Los costos 10, 1, 0,5, 1 y 0,06 definen una política de horizonte de un intervalo, con 96 continuaciones y hasta 192 trayectorias retenidas. Ninguno de estos cálculos convierte la secuencia completa de alarmas en un estimador globalmente óptimo.

La dependencia de Ybus, las corrientes orientadas y la propagación dinámica ya hace al estimador sensible al grafo eléctrico. No requiere una GNN para tener esa propiedad. Su novedad debe contrastarse con los modelos de recuperación, atribución e integridad de otros estimadores, sin asumir que combinar nombres de técnicas establece una contribución nueva.

## Experimentos pendientes antes de una afirmación fuerte de superioridad

1. **Congelar una sola implementación candidata y el contrato de comparación.** Fijar parámetros, definición de evento, emparejamiento, reloj, presupuesto de extras y criterio principal antes de nuevos sorteos. Reservar una evaluación final después de terminar el desarrollo.
2. **Ampliar el desarrollo sin abrir ese examen final.** Más torque/recuperación y carga, distintos puntos de operación, estados iniciales y duraciones. Mantener juntas todas las vistas y máscaras de una trayectoria padre. Ampliar los cuatro pulsos de calibración de la variante condicional.
3. **Repetir comparaciones pareadas bajo un plan de precisión.** La unidad es el bloque independiente. Elegir el número de bloques mediante la variación piloto y un MCSE objetivo preestablecido, por ejemplo `B >= (SD_diferencia / epsilon)^2`, con un mínimo por condición y sin detenerse cuando aparezca un resultado favorable. Publicar todos los sorteos y fallos de simulación. No sumar cohortes de lectores diferentes.
4. **Separar las causas de transferencia.** Variar operación, dinámica de máquinas/gobernadores y modelo de falla/carga por separado antes de combinarlas. Evaluar observaciones corruptas o perdidas durante la recuperación en el mismo ensayo de siete clases.
5. **Fortalecer los controles aprendidos.** Igualar datos de desarrollo, entradas, plazo, acceso a la red y criterio de calibración. Evaluar por separado el trigger y la clasificación condicionada al mismo trigger, sin sustituir con esta última el resultado completo. Una comparación a igual presupuesto requiere curvas y selección en calibración, no umbrales escogidos en test.
6. **Ablaciones en el mismo panel.** Mantener estado frente a reinicio, física de red frente a firma sin red, tratamiento conjunto frente a ausencia de PMU ignorada y respuestas nativas frente a reducidas. Usar diferencias pareadas e intervalos por bloque.
7. **Robustez y disponibilidad.** Ruido angular, errores de sincronización, otros puntos de operación, activos reservados y topología errónea. Reportar abstenciones, alarmas tardías, extras por hora y por episodio perturbado, y latencia de cola además del tiempo de observación.

Estas tareas no figuran como ejecutadas. Más simulaciones pueden reducir la incertidumbre; por sí solas no elevan la exactitud ni eliminan las falsas alarmas observadas.

## Fuentes metodológicas verificadas

- Geurts, Ernst y Wehenkel, *Extremely randomized trees*, 2006, [DOI](https://doi.org/10.1007/s10994-006-6226-1).
- Li y Wang, *Identifying Overlapping Successive Events Using a Shallow Convolutional Neural Network*, [texto de los autores](https://sites.ecse.rpi.edu/~wang/pub/TPWRS19_2.pdf).
- Willsky y Jones, método GLR para cambios abruptos, [texto de los autores](https://willsky.lids.mit.edu/publ_pdfs/14_pub_IEEE.pdf).
- Morris, White y Crowther, *Using simulation studies to evaluate statistical methods*, 2019, [texto completo](https://pmc.ncbi.nlm.nih.gov/articles/PMC6492164/). Se añadió al artículo para el diseño y la precisión de Monte Carlo.

## Verificación de la revisión

- PDF principal compilado con pdfLaTeX y bibliografía actualizada, 20 páginas. Se revisaron visualmente la portada, la tabla de lectores, el protocolo estadístico, la Figura 5, la ecuación de evidencia de fuente y la página de referencias y biografías.
- `python scripts/verify_protected_figures.py --pdf main.pdf` comprobó 16 hashes protegidos y la presencia de las figuras de eventos y unifilar en las páginas 4 y 5. No se modificaron sus originales ni sus copias congeladas.
- Los recuentos públicos de ANDES y recuperación condicional coinciden con los resultados archivados, incluidos 100 extras y la comparación 63→34. La revisión no seleccionó otro emparejamiento ni cambió umbrales.
- La segunda lectura independiente de las correcciones estadísticas no encontró errores materiales en las unidades, MCSE ni alcance de los intervalos. Los límites experimentales anteriores siguen abiertos.
- La segunda lectura del método confirmó las descripciones de los comparadores y pidió identificar también el lector inicial por firmas. Esa fila se añadió a la tabla de lectores, con enlace al resultado en tiempo PMU y a la política de odds calibradas.
