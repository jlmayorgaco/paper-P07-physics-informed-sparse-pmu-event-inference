# P07 ante IEEE Transactions on Power Systems

**Evaluación editorial del 17 de diciembre de 2026.** El tema encaja en el análisis y la operación de sistemas eléctricos. La pregunta con mayor valor es cuánto mejora la identificación de un segundo evento cuando la primera maniobra todavía domina las mediciones. La evidencia necesaria incluye el coste en alarmas adicionales. Por ahora mantendría el artículo largo como informe de investigación. [IEEE PES limita el primer envío a diez páginas](https://ieee-pes.org/publications/transactions-on-power-systems/) y distingue ese límite del que aplica a los cargos por extensión tras la aceptación.

## Qué cambió con los dos ensayos del 17 de diciembre

El [primer ensayo](../reproducibility/joint_motion/README.md) pasó de 0/36 a 32/36 diagnósticos completos de BUS39 después de la reconexión. En la [réplica independiente](../reproducibility/timing_shift/README.md) pasó de 0/36 a 33/36. Ambas comparaciones usan el lector anterior en los mismos registros. El 1/36 histórico pertenece a otro conjunto. Hubo una y dos alarmas tardías, respectivamente, por lo que el criterio conjunto falló. Ambas pruebas de siete clases tuvieron cero alarmas adicionales. El promedio sobre duraciones perdió tres aciertos y mantuvo una alarma tardía en la réplica.

El dato que cambia la interpretación es el [desglose por pareja](../reproducibility/timing_shift/tiempos.png). BUS39 encabezó las 36 comparaciones con pulso en cada ensayo. También encabezó cuatro de las 36 maniobras sin pulso en la réplica, todas por debajo del umbral. Identificar el candidato con mayor puntuación es una tarea más sencilla que emitir un diagnóstico completo en el intervalo exigido. En el bloque 19 el retorno quedó a un reporte de su valor real, pero la duración estimada fue nueve reportes demasiado corta. La evidencia favorece estudiar cómo identificar conjuntamente los dos extremos del pulso. No justifica ajustar la tolerancia sobre estos datos.

## Delimitación de la contribución

La revisión fue dirigida a interferencia estructurada, estimación de entradas desconocidas, eventos sucesivos, localización de oscilaciones y diagnóstico conjunto. No constituye una búsqueda sistemática de prioridad.

| Precedente | Qué ya se conoce | Qué debe demostrar P07 |
|---|---|---|
| [Scharf y Friedlander, 1994](https://doi.org/10.1109/78.301849) | Detección de señales frente a interferencia estructurada. | Que el modelo de recuperación aprendido y las respuestas de torque funcionan en un escenario eléctrico definido. El filtro adaptado y la eliminación cuadrática son herramientas conocidas. |
| [Li y Wang, 2019](https://sites.ecse.rpi.edu/~wang/pub/TPWRS19_2.pdf) | Identificación de sucesos solapados mediante predicción, sustracción de la respuesta previa y clasificación. | Separar el efecto de estimar la recuperación del de cambiar el clasificador. Comparar en los mismos registros, con tiempos desconocidos, fuente exacta y controles sin segundo evento. |
| [Qu et al., 2023](https://doi.org/10.1109/TNSE.2022.3206720) | Estimación conjunta del estado y entradas desconocidas en sistemas multimáquina. | El ajuste actual reconstruye movimiento en terminales. No identifica por sí solo todo el estado diferencial. El objeto estimado incluye el generador, el comienzo y la amplitud de un pulso finito. |
| [Liu, Zhu y Kekatos, 2024](https://doi.org/10.1016/j.epsr.2024.110759) | Localización de oscilaciones forzadas mediante respuestas impulsionales inferidas de PMU. | Cuantificar qué permite identificar una excitación de duración finita en presencia de una maniobra. El lector P07 conoce un modelo nominal y no puede atribuirse independencia de parámetros. |
| [Sima et al., 2026, PI-MSA](https://doi.org/10.1109/TII.2026.3682628) | Detección, localización y clasificación integradas con codificación de la red y sus admitancias. | Unificar las tres tareas con física y grafos ya tiene antecedentes. Haría falta una reproducción comparable para afirmar superioridad. |
| [Sun, 2026, prepublicación](https://arxiv.org/abs/2610.00356) | Identificabilidad de una fuente sinusoidal con amplitud y fase desconocidas bajo un diccionario de intervenciones. | Estudiar el conjunto de pulsos que todavía se confunden al variar inicio y duración, con la recuperación en la misma ventana. Una cota para una sinusoide no certifica este caso. |

**Aporte que defendería.** En el mismo tramo de seis segundos posterior a una reconexión, cada pulso candidato compite con la hipótesis de que la red solo se recupera. El ajuste usa ángulos de corrientes disponibles, un modelo nominal de las máquinas y una covarianza calculada con maniobras anteriores sin torque. Permite comprobar con pares de simulaciones qué parte de la respuesta quedaría atribuida al movimiento previo. El contraste tiene valor metodológico si la ventaja permanece al cambiar la línea, la planta y el modelo de medición.

## Qué prueba la identidad de atenuación

Sean $K$ el segundo momento de la recuperación, $R$ la covarianza del error, $C=K+R$ y $s$ una firma de amplitud nominal. Si se ajusta la recuperación **a toda la ventana** bajo la hipótesis nula, se obtiene $r_0=KC^{-1}y$. Después, ajustar la firma original al residuo con pesos $R^{-1}$ da

$$
\widehat\alpha_{\rm sec} =
\frac{[s^\top R^{-1}(y-r_0)]_+}{s^\top R^{-1}s}
=\frac{s^\top C^{-1}s}{s^\top R^{-1}s}\,\widehat\alpha_{\rm conjunta}.
$$

La igualdad usa $I-KC^{-1}=RC^{-1}$. El cociente está en $(0,1]$ para una firma visible y $R\succ0$. Describe una pérdida relativa de información frente al ruido de referencia. No mide por sí mismo la probabilidad de detectar o confundir barras. Un ajuste secuencial que corrija también el denominador reproduce el resultado. El pronóstico antiguo basado solo en el prefijo obedece otra ecuación. Sería incorrecto atribuirle esta atenuación.

El mínimo es exacto para una firma fija, el modelo linealizado y los momentos elegidos. La duración se perfila sobre una grilla. La decisión de inicio optimiza el peso agregado dentro de la tolerancia de evaluación. Los pesos, el parámetro de temperatura y los umbrales se eligieron en desarrollo. No son probabilidades calibradas ni una demostración de optimalidad global.

## Qué pediría como revisor

1. **Aislar el mecanismo.** Comparar con la misma librería de pulsos y el mismo lector previo. Medir la detección a iguales tasas de alarmas por hora. La ablación con el mismo umbral numérico cambia la escala del estadístico y por sí sola no demuestra superioridad a igual riesgo.
2. **Romper la dependencia del calendario.** Variar separaciones, duraciones, amplitudes, signo, número de pulsos y posición dentro de registros largos. El estimador actual comienza la nueva búsqueda después de una apertura declarada y contiene una banda finita de inicios y duraciones. Verificar los casos fuera de esa banda y el efecto de errores en la primera declaración.
3. **Generalización eléctrica.** Excluir una línea completa del aprendizaje, de la elección de escalas y de las pruebas de desarrollo. Repetir en otra red, con generadores y topología distintos. Las mismas dos líneas en otra realización de ANDES miden generalización paramétrica.
4. **Comparación reproducible.** Proporcionar las mismas ocho series y restricciones de causalidad. Dar a cada método un presupuesto de ajuste documentado. Incluir un estimador de entrada desconocida, un método sucesivo, PI-MSA si puede reproducirse y los baselines GNN y ExtraTrees. Distinguir réplicas fieles de adaptaciones locales.
5. **Exposición y observabilidad.** Reportar registros sin torque, periodos largos con maniobras y alarmas no emparejadas por hora, con intervalos por bloque. Un caso temporalmente mal asignado puede producir tanto una omisión como una llamada extra. Variar máscaras incluso antes de estimar el punto de operación. Auditar las convenciones de corriente con datos externos.
6. **Cobertura de afirmaciones.** La nueva etapa añade pulsos después de llamadas de línea. Las otras clases permanecen a cargo del lector anterior. El ensayo es forense. Las pérdidas y sesgos observados no identifican la intención o el vector de un ataque.

## Una versión de diez páginas

| Páginas | Propósito |
|---|---|
| 1 | Definir una pregunta única y contrastarla con eventos sucesivos, estimación de entradas y PI-MSA. |
| 2–3 | Sistema IEEE-39, terminales, siete clases, correspondencia temporal y ambas figuras protegidas. |
| 4–5 | Modelo de recuperación, superposición de escalones, estimación conjunta e identidad de atenuación. |
| 6 | Búsqueda, decisión temporal, coste, máscaras y protocolo prospectivo. |
| 7–8 | Resultados por bloque, superposición, controles, errores y exposición sin evento. |
| 9 | Generalización, límites de identificabilidad y conclusión. |
| 10 | Referencias. |

El [protocolo congelado](../reproducibility/joint_motion/protocol.json) delimita qué pruebas pertenecen a esta versión. La [evaluación del lector en tiempo real](../reproducibility/review_closure.json) permanece separada.
