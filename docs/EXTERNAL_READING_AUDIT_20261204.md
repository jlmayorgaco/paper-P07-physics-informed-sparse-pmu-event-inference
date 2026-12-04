# Auditoría externa de lectura y contenido — 4 de diciembre de 2026

**Manuscrito:** *Detection, Classification, and Localization of Seven Grid and Measurement Events With Sparse PMUs*.

**Versión examinada:** `main.pdf`, 13 páginas; SHA-256 `5cb46a61c83939aea823fa35b5dc579c76eac0bc8335106301fcb5f122fc79af`. Fuentes del repositorio en `8c24005`. Las páginas indicadas son las del PDF.

Esta es una simulación de revisión solicitada por los autores, no un dictamen de IEEE. Se hizo una lectura completa del PDF, un contraste con sus fuentes activas y comprobaciones de los resultados primarios archivados. Dos revisores independientes recibieron primero únicamente título, área y criterios de evaluación; después leyeron el artículo sin la conversación ni las auditorías anteriores. Un tercer lector examinó evidencia y reproducibilidad. La síntesis contrasta sus informes con verificaciones adicionales. No se modificó el manuscrito, no se entrenaron modelos y no se ejecutaron nuevas simulaciones.

Los informes completos son [R1: matemáticas y método](external_reading_audit_20261204/reviewer1_math.md), [R2: lectura y exposición](external_reading_audit_20261204/reviewer2_reading.md) y [evidencia experimental](external_reading_audit_20261204/evidence_review.md). Los dos addenda verifican [calibración comparativa](external_reading_audit_20261204/calibration_fairness_check.md) y [precisiones matemáticas](external_reading_audit_20261204/math_clarifications.md).

## 1. Dictamen y razón principal

**No lo enviaría todavía con la ambición de presentar un nuevo estimador óptimo que resuelve las siete clases.** Pediría cambios sustanciales en la especificación del método y en la demostración de su contribución. En el procedimiento de IEEE Access, mi recomendación simulada sería «Reject, updates required before resubmission». Esa revista utiliza decisiones de aceptación o rechazo, con una opción de reenvío tras cambios. [Guía oficial de IEEE Access](https://ieeeaccess.ieee.org/reviewers/reviewer-guidelines/).

La razón principal no es una mala gramática ni que IEEE exija macro-F1 de 0,96. Ese corte es la meta del proyecto, no un criterio universal de la revista. La dificultad central es esta:

> La formulación más atractiva del artículo es un estimador conjunto de estado, evento e instrumento; la evidencia principal mide un observador compuesto de bancos de respuestas, ajustes y reglas. El texto reconoce la diferencia, pero todavía no demuestra qué ventaja específica de la formulación se conserva en esa realización.

Esto tiene tres consecuencias. La optimalidad demostrada es condicional y no pertenece al pipeline completo. La novedad del estimador no queda aislada frente a MHT/GLRT ya existentes. Y una parte indispensable de las decisiones de las siete clases se describe como una ruta paralela, sin suficiente especificación en el PDF.

**El trabajo tampoco está vacío ni sus cifras primarias son inválidas.** El problema se entiende, hay una evaluación reproducible bajo condiciones nominales, la localización de fallas y aperturas es fuerte y el análisis de pérdida de señal por proyección es útil. Los informes independientes no confirmaron un error algebraico central. R2 considera que el argumento puede seguirse; el revisor de evidencia considera defendible una afirmación estrecha sobre esos pipelines y ese panel. La recomendación de no enviar hoy responde a la contribución más fuerte que se quiere sostener y a los detalles metodológicos que aún faltan.

## 2. Qué entiende un profesor que llega sin conocer el proyecto

El artículo plantea una tarea concreta: recibir ocho pares de canales de tensión/corriente y disponibilidad, distinguir una perturbación nueva de la recuperación de una anterior, identificar la clase y entregar el bus, la línea o la PMU afectada. El caso mixto exige dos ubicaciones.

La idea física que organiza el trabajo es buena: al despejar una falla o terminar una entrada, la red o la entrada pueden volver a su configuración normal mientras los rotores siguen moviéndose. Por tanto, la continuación de esa trayectoria debe competir con una intervención nueva. Una proyección que elimine indiscriminadamente la recuperación puede eliminar también una respuesta mecánica auténtica.

El lector encuentra tres objetos distintos:

| Objeto | Qué hace | Evidencia que le corresponde |
|---|---|---|
| Formulación de referencia, (12)–(15) | Estima una trayectoria e integra incertidumbre para comparar hipótesis físicas/instrumentales | Derivación y verificación lineal gaussiana; no es el solver completo que generó la tabla principal |
| Observador evaluado, III-F, (16)–(19), Algoritmo 1 | Combina respuestas ANDES, perfiles de amplitud, proyección, propuestas y adjudicación cronológica | Panel nominal de 510 eventos, 413 exactos y 100 extras |
| Lector nativo autónomo desarrollado después | Intenta integrar estado e inputs de forma más directa | Tiene otros ensayos; sus resultados no sustituyen las cifras de este PDF |

El texto distingue los dos primeros explícitamente. El tercero no debe introducirse en una revisión del PDF como si sus resultados fueran los del artículo. Una caída de otra implementación en otra cohorte no cambia retrospectivamente el 0,794 del panel publicado.

La dificultad de lectura restante es de jerarquía: el artículo dedica mucho espacio a la referencia, mientras que su algoritmo efectivo tiene dos pasos centrales descritos con verbos generales. El profesor puede comprender la intención, pero todavía no reproducir todas las decisiones desde el texto.

## 3. Diagnóstico verificado de los resultados del PDF

Se contrastaron `reproducibility/andes7/results.json`, la tabla principal y los ledgers de `clocked-alarms.zip`. Estos son los datos de la comparación principal, sin mezclar otras cohortes.

| Clase | Eventos | Detectados a tiempo | Familia correcta | Clase y ubicación exactas |
|---|---:|---:|---:|---:|
| Falla en barra | 120 | 120 | 120 | 120 |
| Apertura de línea | 120 | 119 | 119 | 116 |
| Pulso de torque | 120 | 76 | 64 | 57 |
| Cambio de carga | 60 | 51 | 50 | 49 |
| PMU perdida | 30 | 21 | 21 | 21 |
| Torque y PMU perdida | 30 | 24 | 20 | 20 |
| PMU con magnitudes sesgadas | 30 | 30 | 30 | 30 |
| **Total** | **510** | **441** | **424** | **413** |

Las fracciones globales son 86,47% en detección, 83,14% en familia y 80,98% en diagnóstico exacto; macro-F1 es 0,7936. Hay 100 declaraciones no emparejadas.

### El principal cuello de botella no es únicamente el localizador

De los 97 eventos que no terminan en un diagnóstico exacto:

- 69 no tienen una detección elegible a tiempo.
- 17 tienen una detección, pero la familia es incorrecta.
- 11 tienen familia correcta y ubicación incorrecta.

La ubicación exacta condicionada a acertar la familia es 413/424 = 97,41%. Es un diagnóstico de etapas, no una nueva métrica principal ni una manera de excluir los fallos. Muestra que la pérdida global ocurre sobre todo antes de llegar a la decisión de ubicación. En torque, además, la ubicación condicionada a familia es 57/64: esa familia sí conserva un problema espacial específico.

El ledger identifica los 11 errores espaciales: seis confusiones BUS35→BUS36, una BUS38→BUS31, tres LINE7–8→LINE6–7 y una BUS16→BUS18. Así, la elección del par 35/36 en la Figura 7 tiene una justificación verificable: explica seis de los siete errores espaciales de torque. No corresponde descalificar esa figura como ejemplo arbitrario.

Los 100 extras se distribuyen en 56 declaraciones de torque, 22 de carga, nueve de PMU perdida, diez mixtas y tres de línea. El artículo distingue 32 anuncios correctos pero tardíos, 15 duplicados y 53 erróneos o sin evento correspondiente. No deben sumarse estos últimos grupos con los primeros: son dos clasificaciones diferentes de las mismas 100 declaraciones.

La comparación primaria sí demuestra 236/240 localizaciones exactas de fallas/aperturas bajo el modelo nominal. No demuestra rendimiento uniforme en las siete clases.

### Cobertura del experimento

Los eventos primarios recorren nueve barras de falla, ocho líneas, tres buses de torque —32, 35 y 38— y cuatro buses de carga. Se incluyen las ocho identidades de PMU en las clases de integridad. Los onsets varían. Por tanto, existe variación de escenarios; no es un único ejemplo repetido 510 veces. Tampoco se ha probado cada activo del catálogo completo.

Los 510 eventos están agrupados en 30 bloques independientes declarados. Los 12.000 remuestreos bootstrap no son 12.000 simulaciones independientes. La elección del bloque como unidad del intervalo es apropiada; su interpretación sigue condicionada al generador, a la selección previa de políticas y a esas 30 réplicas.

## 4. Revisor 1: método, física, optimalidad y novedad

### R1-1. Hay que cerrar la conexión entre la referencia y el algoritmo medido

**Ubicación:** pp. 5–8, especialmente III-D y III-F.

El artículo afirma correctamente que el solver no lineal de horizonte móvil queda por integrar y evaluar. Esto evita una atribución falsa. Sin embargo, llamar a la realización una «aproximación» exige especificar qué se aproxima y qué queda fuera: integración de amplitud frente a perfil, tratamiento de la incertidumbre de llegada, construcción de propuestas y decisiones temporales.

Las ecuaciones (16)–(18) derivan un ajuste escalar útil. No derivan el veto de onset, la regla de pico, la asociación de eventos ni las prioridades de la ruta paralela. Son decisiones de ingeniería legítimas si se identifican y validan como tales. No heredan por cercanía la optimalidad de (12)–(14).

**Cambio necesario:** mostrar una tabla «referencia → realización → aproximación → consecuencia», y vincular cada componente a una ablación en la misma cohorte. Si una regla no procede de la función objetivo, presentarla como regla calibrada, con su procedencia. El núcleo de siete clases debe permanecer; no se resuelve ocultando las clases difíciles.

### R1-2. La ruta paralela sigue siendo una caja negra importante

**Ubicación:** p. 8, Algoritmo 1, pasos 5 y 8.

Las frases «obtain trajectory-level physical and instrument-integrity proposals» y «Adjudicate parallel proposals» no especifican sus cálculos. Importa especialmente para la PMU corrupta, la composición mixta y las propuestas que no nacen del perfil eléctrico/torque descrito.

**Cambio necesario:** definir por ruta sus entradas, estado retenido, score, umbral, reglas de precedencia, desempate, aplazamiento y actualización. Una tabla de 40 constantes ayuda a auditar valores, pero no sustituye esa lógica. Añadir una ablación que retire la ruta paralela y un recuento del origen de las declaraciones aceptadas. El lector debe poder explicar quién genera cada una de las siete etiquetas.

### R1-3. La optimalidad está bien acotada, pero es más modesta que la ambición del proyecto

**Ubicación:** p. 7, (12)–(14), y p. 8, (17).

| Resultado | Optimalidad que sí se puede sostener | Lo que no demuestra |
|---|---|---|
| Ajuste de amplitud en (17) | Mínimo de la pérdida cuadrática con ventana, canales y plantilla fijados; comparación dentro del catálogo considerado | Óptimo global del detector secuencial, de las siete clases o del presupuesto de alarmas |
| Referencia lineal gaussiana | Solución condicional MAP; la media gaussiana también minimiza error cuadrático bajo ese modelo | Exactitud del problema no lineal, con selección de propuestas y modelos imperfectos |
| Máxima probabilidad posterior de etiqueta | Minimiza el error de clasificación bajo pérdida 0–1, posterior y candidatos especificados | Tiempo óptimo de parada o garantía de entrega a 1,5 s |

La frase sobre normal equations únicas es defendible en el caso lineal gaussiano indicado, con priors y covarianzas adecuados. El problema no es que esa propiedad sea falsa; es que no convierte al observador medido en un filtro óptimo nuevo.

### R1-4. La novedad frente a MHT debe probarse como capacidad específica

**Ubicación:** pp. 2–3, contribuciones y trabajo relacionado.

El manuscrito ya reconoce que pertenece a múltiples hipótesis. Es correcto. La combinación de Bayes, red, historia y física no basta por sí sola para reclamar un nuevo principio de estimación:

- Las historias de modos y filtros por hipótesis ya forman parte de [Boers y Driessen](https://www.sciencedirect.com/science/article/abs/pii/S0005109804003243).
- La relación entre proyección de paridad, GLR y prior del estado inicial está desarrollada por [Törnqvist y Gustafsson](https://www.control.isy.liu.se/research/reports/2008/2862.pdf).
- La predicción y sustracción del primer evento antes de clasificar el siguiente ya aparece en [Li y Wang](https://sites.ecse.rpi.edu/~wang/pub/TPWRS19_2.pdf).
- La localización bayesiana con incertidumbre de generador aparece en [Chevalier y colaboradores](https://arxiv.org/abs/1807.02449), para otra clase de excitación.

La diferencia potencialmente propia es cómo se construyen y conservan las hipótesis físicas y de instrumento, qué información queda disponible tras una pérdida de PMU y cómo se evita confundir recuperación con intervención. Esa diferencia debe quedar vinculada a una decisión matemática o mecanismo identificable y a su comparación directa. Hoy se expone mejor la necesidad de ese mecanismo que su ventaja completa.

**Cambio necesario:** contrastar el mecanismo propuesto con una referencia MHT/GLRT física claramente definida bajo el mismo catálogo, canales, ruido y reloj. No hace falta una colección de redes neuronales para responder esa pregunta.

### R1-5. Hay definiciones pequeñas que un revisor técnico sí preguntará

**Ubicación:** pp. 5–8.

- Definir las dimensiones de `J`, `C_q`, `S_v`, `M_t`, `C_m`, `η` y los priors de los parámetros. Especificar si `u(δ)` representa inyección Norton, para que no se interprete como una tensión aplicada directamente.
- Explicar cómo `C_q` apila selección de tensiones y corrientes de terminal. Este paso haría visible dónde entra el grafo y qué mide cada canal.
- Después de (12), «All covariance dimensions follow the selected observations» es impreciso: `R_t` vive en el espacio observado; `P_a` y `Q_t` viven en el estado. Deben indicarse ambos espacios.
- En II-A se admite que, en un borde de switch archivado, tensión y corriente pueden representar lados distintos. Especificar el operador de reporte por canal o el tratamiento de esas filas. Dos desplazamientos globales no explican por sí solos una observación mixta pre/post.

Estos son problemas de definición y correspondencia, no pruebas de que las cifras estén mal. El addendum matemático separa esa distinción.

## 5. Revisor de evidencia: qué falta validar

### E1. El contraste principal compara puntos de operación muy distintos

**Ubicación:** pp. 9–10, Tabla 5 y Figura 5.

El incremento de 61,8 puntos es aritméticamente correcto: `(413−98)/510`. Pero los comparadores no detectan cinco de las siete clases. La CNN se ajusta con 40 ventanas físicas, incluidas solo tres aperturas y tres torques, y hereda el disparo y las decisiones de integridad de ExtraTrees. El resultado mide esos pipelines concretos, no el límite de los árboles o del método original de Li y Wang.

El manifiesto congelado de ExtraTrees registra un presupuesto de un extra en sus 70 streams de calibración; selecciona 27/97 eventos con cero extras. Para el método físico hay evidencia de calibración de algunas puertas, pero no se encontró un registro equivalente de selección bajo el mismo presupuesto. Esto no demuestra una comparación fraudulenta ni invalida el recuento. Impide atribuir toda la diferencia a la calidad intrínseca del estimador.

**Cambio necesario:** controles reforzados y una comparación a presupuesto de alarmas equivalente, o curvas de sensibilidad/diagnóstico frente a extras en desarrollo, con un punto seleccionado antes del test. Desglosar el clasificador condicionado a un disparo común además del pipeline completo. Así se distingue fallo del trigger, familia y localizador.

### E2. Falta un protocolo de generación autosuficiente en el artículo

**Ubicación:** IV-A–B, p. 9.

Se informa planta, duración, frecuencia de reporte, PMU y variación de carga. Falta una tabla compacta de distribuciones/rangos de amplitud, duración, onset, separación entre eventos, activos de cada partición, ruido temporal/espacial, corrupción y periodos de pérdida. También debe explicarse la inicialización y el intervalo saludable disponible.

La reproducción numérica desde el paquete es posible; reconstruir el experimento desde el PDF es otra cuestión. La descripción de los datos es parte del argumento científico y no debería depender de reconocer nombres de campañas del repositorio.

**Cambio necesario:** una tabla de siete clases y protocolo, más un diagrama de particiones por padre físico y por activo. Un reparto 70/30 de ventanas no es una solución automática: mezclar ventanas de la misma trayectoria puede introducir dependencia. Aquí interesa preservar padres y prueba final independientes.

### E3. Recuperación, falsos anuncios y detección de segundos eventos siguen sin resolverse conjuntamente

**Ubicación:** pp. 10–12.

La ausencia de extras en 1,10 h de registros totalmente quietos es real, pero la unión de intervalos posteriores a finales/restauraciones tiene 56 extras en aproximadamente 1,370 h: 40,9/h en ese contexto experimental. La asociación temporal no identifica la causa de cada anuncio, y el artículo lo dice correctamente.

La ablación de prior finito baja los extras de 63 a 34, pero también reduce exactos de 434 a 414 y segundos torques de 46 a 41. Es evidencia de un compromiso, no de que el prior haya resuelto ambos objetivos. Las cifras pertenecen a otra cohorte y no deben combinarse con 413/510.

**Cambio necesario:** una ablación del mecanismo central en la misma cohorte de siete clases: estado/historia conservados, proyección y prior finito, con las mismas entradas y criterio de calibración. Reportar qué genera los extras de torque/carga y qué falla en la retirada del input. Ni más simulaciones sin diagnóstico ni bajar un umbral garantizan resolverlo.

### E4. La robustez está delimitada con honestidad, pero todavía es estrecha

**Ubicación:** IV-F, p. 11; V-B, p. 12.

Las pruebas con onset/familia dados caen de 48/60 a 26/60 con 0,1% de error fasorial RMS añadido y a 7/60 con 1%. Eso señala sensibilidad incluso antes de evaluar disparo y clasificación. No equivale a un ensayo streaming de siete clases. Tampoco debe confundirse un límite TVE de un estándar con una desviación típica gaussiana.

La prueba principal mantiene parámetros nominales y usa el mismo tipo de planta para las respuestas y los datos. La transferencia histórica cambia varias cosas a la vez; permite detectar una caída, pero no adjudicarla a una sola causa.

**Cambio necesario para el alcance pretendido:** flujo completo con ruido/calibración/filtros de medida justificados, y desajustes controlados que alteren una familia de parámetros cada vez. La primera pregunta es qué incertidumbre necesita representar el método. Añadir física que nunca interviene en el score no responde a esa pregunta.

### E5. El reloj debe tener un presupuesto verificable

**Ubicación:** pp. 3, 9 y 12.

Contar cómputo y cola es una fortaleza. Aun así, faltan una distribución de latencias por clase, desglose de espera de datos/cálculo/cola, crecimiento con candidatos y estabilidad de memoria. El reinicio de un worker y el recuento conservador de cuatro streams están correctamente expuestos; no constituyen una demostración de servicio sostenido.

**Cambio necesario:** medir esos componentes en una realización congelada. Distinguir reloj de decisión sobre muestras, retorno en el host y latencia real de adquisición/transporte, si esta última no se modela. El nuevo estimador de referencia necesita su propia medición: no puede heredar el reloj del banco.

## 6. Revisor 2: auditoría de lectura

### El problema se entiende; la jerarquía de la contribución debe mejorar

La introducción ya tiene problema, ejemplos, contribuciones y mapa del artículo. No corresponde repetir críticas antiguas como «no hay contribuciones» o «todo es incomprensible». Tampoco hay base para inferir autoría automática a partir de una frase. El problema editorial actual es más concreto: el lector recuerda varios mecanismos y no sabe cuál define la innovación principal.

| Parte | Lo que funciona | Dónde se interrumpe la lectura | Ajuste concreto |
|---|---|---|---|
| Título/abstract, p. 1 | Alcance de siete clases y conflicto recuperación/evento claros | Se suceden secante, horizonte móvil, solución gaussiana y banco evaluado en pocas líneas | Una frase de aporte central y una separación inequívoca entre teoría y algoritmo medido |
| Introducción, pp. 1–2 | Ejemplos relevantes y contribuciones explícitas | «Joint inference» puede hacer esperar una única posterior calculada online | Explicar la unidad del método y nombrar sus decisiones efectivas antes de la derivación |
| Related work, pp. 2–3 | Reconoce MHT y antecedentes pertinentes | El margen de novedad queda distribuido entre varias familias | Tabla breve de capacidades y una conclusión específica sobre el gap restante |
| Problema, pp. 3–5 | Taxonomía y criterio exacto definidos | Hay convenciones de terminal, referencia angular y borde de switch que cargar a la memoria | Tabla de observación: cantidad física, terminal, unidad, calibración y disponibilidad |
| III-A–C, pp. 5–7 | Física y supuestos clásicos explicitados | El lector aún no sabe cómo produce una decisión la maquinaria que acaba de leer | Anticipar un ejemplo operativo y marcar qué ecuación se usa en qué etapa |
| III-D–F, pp. 7–8 | Distingue referencia y realización | La realización llega tarde y conserva dos cajas negras | Especificar primero el algoritmo efectivo; después justificar sus componentes y límites |
| Experimentos, p. 9 | Reloj, matching, bloques y cohortes separados | Parámetros del generador y ajuste de puertas incompletos en el PDF | Tabla de escenarios y particiones, con calibración comparable |
| Resultados, pp. 9–11 | Da exactos, misses, errores y extras | El contraste con baselines muy débiles domina el titular | Tabla por clase, descomposición de etapas y compromiso acierto/alarma |
| Discusión, pp. 11–12 | Límites precisos y resultados negativos visibles | Se repiten cautelas y referencias a etapas anteriores | Organizar por causas y consecuencias, con una sola delimitación clara por claim |
| Conclusión, p. 12 | No atribuye la tabla al MHE completo | El lector puede terminar recordando el solver pendiente | Cerrar sobre el mecanismo demostrado y el resultado que lo sostiene |

### Ejemplos de prosa que conviene cambiar

Son sugerencias de la auditoría, no cambios aplicados al manuscrito.

1. **“chronological response-bank approximation”**: usar una descripción física antes del nombre, por ejemplo: “The evaluated algorithm compares PMU measurements with ANDES-generated responses and updates the accepted event history after each decision.”
2. **“native dynamic responses”**: explicar en su primera aparición que son trazas generadas con las ecuaciones de máquinas y controles de ANDES. “Native” no identifica por sí solo una propiedad científica.
3. **“The parameter register specifies the calibrated gates…”**: indicar cuáles se explican en el cuerpo, dónde se seleccionaron y qué mecanismo gobierna cada una. Evitar que la disponibilidad de un registro sustituya la explicación.
4. **“All covariance dimensions follow the selected observations.”**: reemplazar por las dimensiones explícitas de covarianzas de estado y de observación.
5. **“The principal reader remains the reference operating point…”**: identificar el observador elegido y el compromiso medido. “Reader”, “reference” y “operating point” tienen aquí significados que pueden confundirse.
6. **“The earlier six-reader control…”**: organizar el párrafo por su pregunta científica de transferencia, sin que el lector necesite seguir la cronología del proyecto. Conservar las cifras y las limitaciones del control.

No recomiendo reescribir por reescribir. Varias aperturas y explicaciones del problema ya son directas. Las mejoras más valiosas son de orden, definición y trazabilidad, no de sustituir cada palabra por un sinónimo.

## 7. Auditoría de las ecuaciones

No se confirmó un error algebraico central. La tabla distingue una identidad válida de una contribución nueva y de una implementación efectivamente ensayada.

| Ecuación | Lectura técnica y condición | Qué aclarar o demostrar |
|---|---|---|
| (1) DAE | Marco estándar adecuado para máquinas/red | Dimensiones y parámetros conocidos frente a inciertos |
| (2) switch | Continuidad diferencial y nueva solución algebraica coherentes | Relación con el instante de reporte archivado |
| (3) PMU | Define ocho ubicaciones de tensión | No implica ocho pares V/I físicamente colocados |
| (4) medición | Unidades y referencias de las magnitudes relativas explicitadas | Calibración de referencias y transformación de covarianza |
| (5) Kirchhoff | Separa PQ nativo del caso de admitancia fija | Definir `J`, `u(δ)` y la inyección interna |
| (6) Sherman–Morrison | Exacta bajo las hipótesis declaradas de carga/fuentes fijas | No atribuirla sin transformación a cargas PQ nativas |
| (7) swing/gobernador | Modelo clásico especificado, distinto del nativo | Conectar parámetros y bases con la generación de respuestas |
| (8) potencia | Expansión coherente con acoplamientos complejos | Definir grafo reducido y dimensiones de sus operadores |
| (9) secante | Identidad trigonométrica correcta dentro de ese modelo | Su utilidad computacional no se mide en el observador principal |
| (10) incremento | Incluye el término topológico y depende de las trayectorias | No suministra por sí sola el iterador aplicado online |
| (11) invariancia | Prueba del rango agregado bajo invertibilidad | No prueba distinguibilidad de cada generador |
| (12) MHE | Objetivo MAP de referencia | Definir `η`, `C_m`, priors, espacios de covarianza y reporte de bordes |
| (13) evidencia | La marginalización corresponde a comparación bayesiana | No es la operación usada por todos los gates medidos |
| (14) Bayes factor | Fórmula gaussiana coherente con sus priors | Distinguir integración de amplitudes del perfil en (17) |
| (15) información | Explica correctamente la pérdida por proyección dura | La energía retenida no equivale a una tasa de diagnóstico |
| (16) coordenadas | Proyección de nuisance interpretable si los subespacios se construyen como se declara | Especificar construcción y ajuste de `U` |
| (17) perfil | Solución cuadrática condicionada a ventana y catálogo | No extiende optimalidad a selección/alarma secuencial |
| (18) score | Estadístico ejecutado con suelo de varianza y vetos | Procedencia de constantes y calibración de búsqueda múltiple |
| (19) recierre | Ajuste distinto, con dos coeficientes y restricciones | Explicar su elección y relación con la regla general |
| (20) separación | Error de dos hipótesis gaussianas simples | No es una garantía de siete clases con amplitud/onset/estado inciertos |

La representación por grafo existe: las admitancias, los sellos de rama y los operadores de observación dependen de la topología. No necesita una GNN para ser consciente de la red. La parte bayesiana del PDF es clara como referencia; la realización medida utiliza en gran parte perfiles y decisiones calibradas. Los subespacios y puertas se construyen o calibran con respuestas/datos de desarrollo; la covarianza empírica ensayada en la ablación pertenece a otra realización. Eso no demuestra un nuevo modelo neural physics-informed. La terminología debe reflejar estas diferencias.

## 8. Figuras y presentación

La presentación gráfica ya es legible y consistente. No recomendaría rehacer todo el estilo.

- **Figura 1, p. 2:** los ejemplos explican bien el problema. Mantener visible que están fuera de las cohortes puntuadas y que el reloj de los puntos es el de las mediciones.
- **Figura 2, p. 4:** nueve paneles, incluidos normal y desconocido. La leyenda aclara la parte ilustrativa y el alcance de la evaluación. No hay una ausencia de siete clases en esta versión. Conservar el archivo protegido.
- **Figura 3, p. 5:** el unifilar es útil; la tabla de terminales es esencial. La coloración de candidatos históricos no debe confundirse con el catálogo completo de siete clases. Conservar la topología protegida.
- **Figura 4, p. 6:** buen overview conceptual. La caja “Compare histories” necesita referencias a los scores y una distinción entre historia retenida y posterior de estado realmente estimado.
- **Figura 5, p. 10:** la matriz existe y es informativa. Los extras se muestran por separado, con un denominador correcto de 510 eventos. Añadir a su lectura la tabla por clase y el compromiso a igual presupuesto de alarmas sería más útil que ampliar a nueve paneles decorativos.
- **Figura 6, p. 11:** aporta un diagnóstico físico real de la proyección. Conviene conectar explícitamente las pérdidas de información con la ablación del método, sin convertirlas en exactitud empírica.
- **Figura 7, p. 11:** el par 35/36 es pertinente según el ledger. El ruido se ensaya con onset y familia dados; mantener esa condición en cualquier resumen de la figura.

Las ecuaciones y tablas son legibles. La foto provisional de Yessica sigue siendo un pendiente de producción autorizado, no un fallo de la evidencia científica. No se encontraron rótulos de trabajo como WIP, R02 o “The user” en las secciones activas; los nombres de proyecto aparecen en enlaces técnicos, no como parte de la narración científica.

El contraste bibliográfico fue focal, sobre antecedentes que delimitan la novedad y el comparador principal. Se verificaron sus fuentes primarias; esta revisión no se presenta como una certificación exhaustiva de cada entrada bibliográfica ni como una búsqueda sistemática de toda la literatura. Por ejemplo, el trabajo de [Le y colaboradores](https://arxiv.org/abs/2611.10468) citado en el PDF sí existe y trata estimación dinámica con PMU escasas; su salida de estado no equivale por sí sola a resolver las siete etiquetas y ubicaciones.

También hay que fijar la versión al reproducir inferencias: el código actual de `models/andes_controls.py` tiene otro hash que el freeze primario. La copia cuyo hash sí coincide se conserva en el commit `ee10027`; el cambio posterior consultado corrige los retornos de una función auxiliar. Esto no invalida las predicciones archivadas ni implica pérdida del código, pero el protocolo de reproducción debe apuntar a esa versión, no asumir que el último `main` es idéntico al ejecutado.

## 9. Cambios necesarios para cerrar la revisión

| Prioridad | Acción | Criterio de cierre verificable |
|---|---|---|
| 1 | Identificar una única contribución central, conservando las siete clases | Un lector puede describir qué decisión nueva aporta y dónde se mide |
| 2 | Completar el algoritmo efectivo, incluida integridad y ruta paralela | Cada etiqueta tiene entradas, score, precedencia, umbral y actualización especificados |
| 3 | Alinear teoría y realización | Cada paso derivado se usa o se identifica como referencia; ninguna métrica se atribuye al solver pendiente |
| 4 | Hacer comparable la calibración de alarmas y reforzar controles | TRAIN/CAL comunes y curvas/puntos congelados bajo una regla operativa equivalente |
| 5 | Probar el mecanismo de recuperación en la misma cohorte de siete clases | Ablación pareada que cuantifique acierto de segundos eventos, ubicación, extras y reloj |
| 6 | Completar el protocolo de datos e inicialización | Rangos/distribuciones, fuentes, máscaras, ruido y particiones están descritos sin contexto privado |
| 7 | Ejecutar robustez que corresponda al alcance pretendido | Ensayos end-to-end con ruido/filtros y desajuste controlados, sin confundir ranking condicionado con diagnóstico completo |
| 8 | Cerrar coste y estabilidad temporal | Latencias por etapa/clase, memoria sostenida y recursos declarados de la implementación final |
| 9 | Congelar y evaluar una prueba final independiente | Sin reajuste posterior ni selección repetida de tests hasta superar el corte |
| 10 | Hacer la pasada editorial final | Jerarquía, notación, figuras y conclusiones corresponden al mismo algoritmo y evidencia |

Los puntos 1, 2, 3, 6 y parte del 10 exigen trabajo de exposición/especificación. Los puntos 4, 5, 7, 8 y 9 necesitan evidencia adicional; no se cierran redactando mejor. Tampoco todos son requisitos universales para cualquier paper de prueba de concepto: su importancia depende de las afirmaciones finales. Sí son centrales para la contribución robusta, novedosa y operativa de siete clases que se busca aquí.

No recomendaría empezar añadiendo Transformer, particle filter, tensores, THD o una segunda red. El diagnóstico actual apunta primero a conservar información útil, modelar correctamente recuperación y fin del input, explicar decisiones y calibrar la competencia entre hipótesis. Los fasores fundamentales de esta evaluación tampoco proporcionan automáticamente medidas de THD: una ampliación armónica requeriría observaciones y un modelo distintos.

## 10. Síntesis final de la auditoría

El PDF actual tiene un problema claro, física relevante, matemáticas mayormente coherentes y cifras primarias trazables. Es comprensible para un lector externo. Su mejor resultado es la atribución eléctrica nominal; su diagnóstico más útil es la pérdida de señal de torque causada por la proyección.

Todavía no demuestra el nuevo estimador óptimo integrado que se desea presentar. Las preguntas decisivas son qué parte nueva de la inferencia se ejecuta, qué mejora frente a una referencia física MHT/GLRT comparable, y si esa mejora conserva sensibilidad, precisión y plazo cuando el modelo y la medición no son ideales. El texto reconoce límites; ahora necesita que la descripción y las pruebas resuelvan esas preguntas.

**La escritura ya permite evaluar el trabajo. El cierre pendiente está en la correspondencia entre contribución, algoritmo y evidencia.**
