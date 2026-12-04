# Revisión independiente R1 — matemática, física e inferencia

## Alcance y comprensión del manuscrito

Revisé las 13 páginas de `main.pdf` y cotejé sus formulaciones con `main.tex` y las secciones activas indicadas. Entiendo la propuesta como un observador de siete clases que conserva la historia de eventos aceptada tras la depuración, compara cambios eléctricos con respuestas nativas de ANDES y, para pulsos de torque, proyecta tendencias y modos de recuperación. El artículo presenta además una formulación de referencia MAP/Bayesiana de horizonte móvil, pero declara que el lector medido es una composición cronológica de bancos de respuesta, umbrales y una ruta paralela de propuestas a nivel de trayectoria; no se reportan las métricas del solucionador de referencia completo.

Los estados **PASS / WARN / BLOCK** califican la dimensión respecto de las afirmaciones actuales del artículo, no una arquitectura preferida. No encontré un error algebraico confirmado en las ecuaciones revisadas. Separo las omisiones de documentación de los errores matemáticos.

## Juicio por dimensión

| Dimensión | Juicio | Evaluación |
|---|---|---|
| Consistencia matemática y física | **PASS** | Las ecuaciones de red (5)–(6), dinámica clásica (7), potencia (8), secante finita (9)–(10), subespacio de fuentes (11), costo MAP (12), evidencia marginal (13)–(14), pérdida de información por proyección (15) y ajuste de respuesta (16)–(19) son coherentes con sus supuestos. La secante es exacta para el modelo clásico de fem fija y modo fijo; no se presenta como identidad exacta de la planta ANDES. |
| Correspondencia entre teoría, algoritmo y métricas | **WARN** | El manuscrito distingue con franqueza el posterior de referencia del algoritmo probado. Sin embargo, el resultado numérico evalúa heurísticas de ajuste y puertas, más una ruta paralela cuya lógica no está especificada suficientemente en el artículo para reconstruir qué decisiones producen las métricas. La exactitud de la formulación de referencia no valida automáticamente la composición medida. |
| Novedad de estimación | **WARN** | La contribución defendible es la especificación física de historias de recuperación, cambios topológicos y fallas de instrumento bajo un presupuesto de PMU/tiempo, acompañada de la evaluación en cohorte común. El texto la sitúa dentro de MHT/GLR; no demuestra un nuevo criterio óptimo ni una mejora frente a una implementación MHT/GLRT explícita. Esto limita la novedad algorítmica, aunque no invalida la contribución de aplicación/evaluación. |
| Identificabilidad, observabilidad y atribución causal | **WARN** | Se indican límites reales: catálogo conocido, operador de medición fijado, fase de corriente de PMU 39 excluida, 1.55% de energía retenida para una firma de torque difícil y baja atribución de segundos pulsos. No hay una caracterización de identificabilidad por pares de sitios/ventanas para la tarea completa. La evidencia sostiene inferencia de eventos simulados bajo esos supuestos; no identifica causalmente perturbaciones de un sistema real sin calibración y transferencia. |
| Claridad ejecutable | **WARN** | Las ecuaciones (16)–(19) y el Algoritmo 1 concretan parte del lector, pero el pseudocódigo omite la construcción y decisión de la ruta paralela de propuestas físicas e integridad, así como sus reglas de adjudicación. Una declaración de disponibilidad de código ayuda, pero el flujo publicado no se reproduce solo desde la descripción del artículo. |

## Fortalezas

1. La separación entre la planta clásica reducida y el modelo de producción ANDES está explícita: la secante exacta no se atribuye sin reservas a las dinámicas nativas; las respuestas evaluadas sí vienen de ANDES.
2. La derivación de la secante de ángulo finito evita truncar por Taylor la diferencia de potencia dentro del modelo clásico. El término `sinc(ϑ/2)` multiplica el coeficiente completo en (9), como requiere la identidad seno-coseno.
3. La formulación de horizonte móvil retiene el estado de llegada, las covarianzas, la topología y el fin del input. El artículo no atribuye a ese estimador las métricas de la ruta aproximada y expone los costos de recuperación, datos y transferencia.

## Hallazgos concretos

### 1. La derivación exacta es válida, con dominio acotado — PASS

- **Ubicación:** PDF p. 6, §III-B, (8)–(10); fuente `sections/atlas_method.tex`, `eq:atlas-secant` y `eq:atlas-increment`.
- **Evidencia original breve:** “same fixed-emf network mode”; “without Taylor truncation within the classical fixed-emf model”.
- **Tipo:** verificación favorable; sin error confirmado.
- **Por qué importa:** La fórmula de potencia compleja y su secante finita son matemáticamente consistentes. La multiplicación del coeficiente completo por `sinc(ϑ_e/2)` produce la diferencia exacta tanto de coseno como de seno. El paso a dinámica de incremento también incluye el cambio topológico por separado como `ΔP_top`.
- **Suficiencia / límite:** Suficiente para sustentar la identidad clásica y su uso como conexión física. No es evidencia de optimalidad ni de que la misma identidad rija directamente la planta nativa; el texto reconoce que ANDES provee sus propias ecuaciones/respuestas.
- **Corrección/evidencia necesaria:** Ninguna corrección matemática. Conviene conservar la restricción de dominio junto a cualquier afirmación que resuma esta identidad.

### 2. La subvariedad de consistencia no demuestra localización única — WARN

- **Ubicación:** PDF p. 7, §III-C, lema 2 y (11); fuente `sections/atlas_method.tex`, `eq:atlas-parity-invariance`.
- **Evidencia original breve:** “preserves the aggregate source space”; “individual columns and finite-horizon source distinguishability still depend on the model”.
- **Tipo:** límite de inferencia / duda no demostrada, no error confirmado.
- **Por qué importa:** El lema demuestra invariancia del rango conjunto ante una perturbación de admitancia con estructura `J D_G Jᵀ`. No demuestra que cada generador tenga una columna distinguible tras selección de PMU, blanqueo, observación polar, proyección o ruido. Por sí solo, el lema no identifica la causa ni garantiza que se resuelva el problema de sitio.
- **Suficiencia / bloqueo:** Para las afirmaciones acotadas actuales, el reconocimiento explícito del límite y los diagnósticos de ranking son adecuados como motivación. Sería bloqueante para afirmar identificabilidad general o localización única de torque con PMU escasas sin separar firmas bajo el operador y los parámetros usados.
- **Corrección/evidencia necesaria:** Añadir una matriz/tabla de separabilidad por pares de generadores y horizontes usando las covarianzas y selección de canales efectivas; reportar pares indistinguibles y una prueba de sensibilidad a incertidumbre de parámetros. Mantener separado el resultado de rango de cualquier afirmación sobre columnas individuales.

### 3. El estimador Bayesiano de referencia no es el lector puntuado — WARN

- **Ubicación:** PDF pp. 7–8, §III-D–F, (12)–(19); fuente `sections/atlas_method.tex` y `sections/executed_observer.tex`.
- **Evidencia original breve:** “The full nonlinear moving-horizon problem … remains to be integrated and evaluated”; “All reported seven-class metrics belong to this composed observer”.
- **Tipo:** diferencia explícita entre formulación y evaluación; omisión de detalle de implementación, no falsa atribución en el texto.
- **Por qué importa:** (12) define una optimización de trayectoria y (13) compara hipótesis mediante evidencia marginal. Las métricas, en cambio, usan perfiles LS de amplitud, proyecciones, puertas calibradas, veto por onsets cercanos, reglas de pico y una ruta paralela. Maximizar la reducción de residuo sobre respuesta, activo, onset y ventana se parece a una prueba GLRT perfilada; no equivale a la probabilidad posterior marginal. La búsqueda sobre muchos sitios/onsets además requiere calibrar el efecto de multiplicidad y la dependencia inducida por historial.
- **Suficiencia / bloqueo:** Es suficiente para un lector empírico heurístico si el artículo declara esa distinción —lo hace— y limita la afirmación a su cohorte y catálogo. Bloquea atribuir optimalidad Bayesiana/MHT o garantías del solucionador de referencia al resultado medido.
- **Corrección/evidencia necesaria:** Incluir un diagrama de flujo con las fórmulas de la ruta paralela, sus umbrales y cada regla de precedencia/asociación; añadir una comparación, al menos en una cohorte manejable, entre perfil de respuesta, GLR/MHT explícito y evidencia marginal. Si el alcance sigue siendo empírico, describir los scores como perfiles/gates calibrados, no como posterior.

### 4. Pseudocódigo insuficiente para reconstruir el flujo que genera las métricas — WARN

- **Ubicación:** PDF p. 8, §III-F, Algoritmo 1; fuente `sections/executed_observer.tex`.
- **Evidencia original breve:** “In parallel, obtain trajectory-level physical and instrument-integrity proposals”; “Adjudicate parallel proposals against accepted transitions”.
- **Tipo:** omisión de método.
- **Por qué importa:** El Algoritmo 1 deja como cajas negras justo dos pasos de la composición evaluada. No define entradas, puntuación, condiciones de aceptación, desempates ni ejemplos de cuándo se difiere/publica una propuesta. Como el artículo dice que esas propuestas forman parte de todas las métricas, no es posible saber qué parte de 413 diagnósticos exactos depende de la ruta formulada en (17)–(18) y cuál de la ruta no detallada. El número de umbrales registrados no sustituye a la regla de uso.
- **Suficiencia / bloqueo:** Es un bloqueo de reproducibilidad metodológica si la caja negra es indispensable para generar las cifras centrales. El código públicamente anunciado puede permitir auditoría externa, pero no elimina la omisión explicativa para el lector del artículo.
- **Corrección/evidencia necesaria:** Expandir Algoritmo 1 o añadir una tabla que liste por ruta: variables de entrada, ecuación/score, umbral, orden temporal, asociación con fallas PMU, desempate, y actualización de historia. Añadir ablación que quite la ruta paralela o separe sus propuestas aceptadas.

### 5. Alcance novedoso y validez causal deben quedar acotados — WARN

- **Ubicación:** PDF pp. 2–3 (contribución/related work), pp. 9–12 §§IV–V; fuente `sections/focused_intro.tex`, `sections/article_related.tex`, `sections/primary_results.tex`, `sections/closing_discussion.tex`.
- **Evidencia original breve:** “within multiple-hypothesis filtering”; “known asset catalogue”; “synthetic experiment fixes a known observation operator”.
- **Tipo:** alcance de la evidencia; no error confirmado.
- **Por qué importa:** El manuscrito presenta un problema relevante y una adaptación física concreta de historias sucesivas, pero la formulación estándar de GLR/MHT y la literatura de localización de fuentes delimitan la novedad. El ensayo usa un generador de eventos y un operador de medición fijados. Los 236/240 casos de fallas/aperturas sostienen localización en el panel nominal; las señales de torque muestran ambigüedad, y la observación no valida el cableado de PMU real. La llamada “causal” describe la clase simulada/conocida, no una identificación causal validada en registros reales.
- **Suficiencia / bloqueo:** Adecuado como prueba de concepto sintética y diagnóstico condicionado al catálogo. Sería bloqueante para afirmaciones de superioridad general, despliegue o atribución causal de datos de campo sin calibración de terminales, pruebas de desajuste y controles de ambigüedad.
- **Corrección/evidencia necesaria:** Enmarcar la novedad como especificación y evaluación de hipótesis físicas de recuperación bajo esta observación. Para afirmación algorítmica más amplia, comparar con MHT/GLRT y estimación de entrada-estado bajo idéntico reloj, catálogo y entrenamiento. Para transferencia, validar terminales/baselines y ejecutar barridos de inercia, controles, cargas, medición y filtrado PMU.

### 6. Riesgo operativo y falso positivo de recuperación — WARN

- **Ubicación:** PDF pp. 9–12, §IV y §V; fuente `sections/primary_results.tex` y `sections/closing_discussion.tex`.
- **Evidencia original breve:** “100 unmatched declarations”; “the joint 0.96 accuracy and seven-extra-alarm criterion is unmet”; “39 extras during electrical recovery”.
- **Tipo:** resultado adverso observado y límite declarado, no error matemático.
- **Por qué importa:** La tasa de acierto de eventos no basta para juzgar la utilidad de un monitor: la composición obtiene 413/510 exactos, pero produce 100 extras y incumple el criterio operativo definido por el propio estudio. El incremento de falsas alarmas en recuperación es coherente con la ambigüedad que formaliza (15), aunque la asociación temporal no prueba la causa de cada alarma. Tampoco debe confundirse el resultado con deltas de otros modelos/lectores.
- **Suficiencia / bloqueo:** Los datos son suficientes para una conclusión científica acotada sobre ganancia de localización acompañada por un costo de precisión. Bloquea recomendarlo como monitor listo para operación bajo el contrato de alarma que el propio artículo fija.
- **Corrección/evidencia necesaria:** Calibrar/seleccionar puertas en bloques de desarrollo con recuperación, congelarlas y medir por cohorte la sensibilidad/precision, latencia y extremos de alarmas; mostrar sensibilidad a umbrales. El artículo indica que una sensibilidad ±20% sigue pendiente.

## Contraargumento más fuerte al método y respuesta

El argumento más fuerte contra la propuesta es que el componente presentado como inferencia conjunta se evalúa con un pipeline compuesto de scores perfilados y puertas cuyos pasos clave de adjudicación no están formalizados; el lector referencia que sí tiene una interpretación Bayesiana no genera las métricas. La combinación de búsqueda de fuentes y onsets con proyección agresiva puede inducir tanto multiplicidad de alarmas como pérdida de señal de torque, justo los dos problemas observados. Por ello, la mejora sobre controles ajustados con pocos datos no demuestra superioridad sobre un detector estadístico/estimador de entrada más fuerte ni sobre la inferencia de referencia.

Lo que rescataría es la formulación explícita de que recuperación es estado y no evento nuevo por defecto; la derivación secante correcta dentro de su dominio; y la transparencia sobre la brecha de integración, exceso de alarmas y operador sintético. La mejor evidencia actual es la localización eléctrica en catálogo conocido sobre ANDES nominal, no una validación operacional general ni una mejora demostrada en optimalidad estadística.

## Recomendación científica

**Revisión mayor.** No recomiendo rechazar por invalidez matemática: las derivaciones principales son coherentes, el dominio de la secante está bien restringido y los límites importantes se declaran. Sí hace falta revisar la afirmación y exposición algorítmica: describir la ruta paralela que contribuye al resultado, separar con precisión perfil-GLRT de evidencia posterior, y sostener cualquier reivindicación de novedad contra una realización MHT/GLRT pertinente. El artículo ya presenta datos suficientes para una conclusión acotada de prueba de concepto; no cumple el propio contrato de alarmas para una afirmación de monitor operativo listo.
