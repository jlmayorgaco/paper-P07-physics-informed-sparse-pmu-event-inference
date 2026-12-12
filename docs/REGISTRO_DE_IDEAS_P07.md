# Registro de ideas y métodos de P07

**Pregunta del proyecto.** Con ocho flujos PMU en IEEE-39, ¿qué intervención eléctrica, cambio de medición o combinación explica los reportes, cuándo ocurrió y hasta qué nivel podemos identificar su origen? La idea que conecta los métodos es conservar explicaciones rivales. Una explicación especifica la historia de la red y del instrumento. El estimador asigna evidencia a esa historia. El tensor permite consultar qué parte de la evidencia respalda una barra, una línea, una PMU o un episodio mixto.

**Corte documental del 11 de diciembre de 2026.** El historial de la rama principal hasta `3b64fd5` contiene 456 commits y empieza el 11 de septiembre de 2026. Este registro reconstruye las líneas identificables en ese historial, los expedientes de experimentos, conversaciones de P07 y los antecedentes que el proyecto incorporó. La fecha del primer commit marca el inicio de esta copia versionada, no el origen de la investigación. Los meses anteriores que el equipo recuerda carecen aquí de una cronología completa. Las ideas procedentes sólo de conversación se identifican como tales. [Notas técnicas históricas](../historical_notes.tex) · [Historial de resultados anterior al sucesor forense](RESULTS_HISTORY_20261203.md)

## Mapa de las 24 líneas y las seis preguntas abiertas

La [síntesis del estimador forense](ESTIMADOR_FORENSE_P07.md) conecta estas familias con las ecuaciones del lector, la decisión óptima bajo una pérdida especificada y una [validación integrada sobre siete clases](../reproducibility/seven_reclosure_20261211/README.md). El ensayo compara las decisiones de V2 con la localización por historia después de una reconexión estimada, leyendo los mismos registros completos.

Las cinco familias siguen las decisiones que hay que tomar desde que llega un fasor hasta que se publica un diagnóstico. Cada número conserva el identificador del registro histórico y aparece una sola vez en el catálogo detallado. Cada pregunta abierta figura bajo la familia que podría someterla a prueba. Los resultados se leen dentro de su cohorte y con su reloj de evaluación.

| Familia | Líneas | Qué produce |
|---|---|---|
| 1. Física de red y estado de recuperación | 02, 05, 06, 13 | Predicción y sensibilidad en los terminales efectivamente disponibles. |
| 2. Firmas eléctricas y aprendizaje con datos | 01, 09, 15, 19, 21 | Firma corregida por fuente y un modelo del error que depende del régimen. |
| 3. Inferencia bayesiana y búsqueda de historias | 03, 04, 10, 14, 17, 20 | Evidencia por historia, marginalización de severidad y control de la búsqueda. |
| 4. Detección e integridad en secuencias de eventos | 07, 08, 11, 22, 23, 24 | Hipótesis de continuación, nuevo evento, fallo de PMU o episodio mixto. |
| 5. Tensor, resolución espacial y decisión de publicación | 12, 16, 18 | Presencia por clase y activo, conteo, fuente única o conjunto, y momento de publicación. |

## El estimador bayesiano que queríamos construir

Desde septiembre existían **dos contratos con nombre propio**. $\mathcal E_B$ es el banco bayesiano por lotes que sí se ejecutó para cargas. $\mathcal E_J$ es la formulación más amplia que estima conjuntamente la trayectoria eléctrica y los eventos. Después se desarrollaron el observador causal `MET_BAYES_GRAFO`, estimadores por ventana y el lector forense con historias conmutadas. Cada uno resolvió una parte distinta del segundo contrato. [Definiciones históricas y relación entre ambos contratos](../sections/05_bayesian_inference.tex)

Una notación común ayuda a leer las versiones. Sea $H$ una historia que especifica tiempos, modos de red, activos y estados de integridad. Sean $x_{0:T}$ los estados eléctricos y $a$ las severidades. Denotemos el reporte por $D_k=(m_k,y_k^{\rm obs})$, donde $m_k$ identifica qué llegó. Una formulación conjunta es

$$
p(H,x_{0:T},a\mid D_{1:T})\ \propto\
p(H,a,x_0)\prod_{k=1}^T
p(x_k\mid x_{k-1},H,a)\,
p(m_k\mid x_k,H,a)\,
p(y_k^{\rm obs}\mid m_k,x_k,H,a).
$$

Kirchhoff, las admitancias de rama y las ecuaciones de máquina determinan cómo $H$ cambia la trayectoria. Los terminales orientados determinan dónde se mide. Una pérdida de reportes aporta información sobre el instrumento, incluso si los fasores de ese flujo faltan. En los lectores que extraen los huecos directamente de la máscara, la identificación del hueco es una regla observable. La expresión anterior es la referencia generativa que permitiría además puntuar probabilísticamente el mecanismo de pérdida. [Mapa de los terminales](terminal_operator_audit_20261203.md) · [Estados físicos e integridad en el observador](NATIVE_SEVEN_METHOD_20261204.md)

Para un banco fijo de historias completas con prior $\pi_h$, la actualización bayesiana se escribe

$$
w_{h,0}=\pi_h,\qquad
w_{h,k}=
\frac{w_{h,k-1}\,p(D_k\mid D_{<k},h)}
     {\sum_r w_{r,k-1}\,p(D_k\mid D_{<k},r)} .
$$

La verosimilitud predictiva integra la incertidumbre de estado y severidad bajo cada historia. Si las historias nacen o se ramifican, primero se reparte el peso de cada padre según sus probabilidades de transición. Dos historias con el mismo activo pueden llevar distintos estados de recuperación y predecir de forma distinta el reporte siguiente. **Conservar sólo los totales por celda pierde esa distinción.** La actualización cerrada de un tensor reducido que preserve toda esa información era una pregunta de investigación. P07 sí calcula los marginales a partir de los pesos y estados de las historias que su método conserva. [Banco forense y estadísticas de las innovaciones](../reproducibility/forensic_sweep/README.md)

La palabra *óptimo* tiene un significado preciso aquí. Dada una pérdida $L$, la acción de Bayes minimiza $\sum_h L(d,h)p(h\mid D)$. Bajo pérdida 0–1 por ubicación corresponde sumar sobre todas las severidades e historias de la misma ubicación antes de escoger la barra. Bajo pérdida por historia completa se elige la historia de mayor probabilidad. Una penalización por falsa alarma, demora o publicación de varias barras cambia la decisión. V2 ordena historias con una verosimilitud IEKF aproximada, penaliza los pulsos propuestos y guarda sus marginales. Su evaluación mide esa implementación. [Decisión por activo](asset_commitment.md) · [Ecuaciones y límites de V2](../reproducibility/seven_successor_20261210/README.md)

### La propuesta de introducir el tensor en la dinámica

Para escribir la idea del chat de forma comprobable, conviene distinguir **qué evento ocurre** de **cuánta evidencia hay de que ocurre**. En una rama que admite un solo modo físico activo por instante, sea $U^h_{ijc,k}$ un indicador binario de la intervención en esa rama. Sea $f_0$ el paso normal de la red y $f_{ijc}$ el paso con la modificación eléctrica correspondiente. Una escritura equivalente a seleccionar el modo es

$$
x^h_{k+1}=f_0(x^h_k)+\sum_{ijc}U^h_{ijc,k}\,[f_{ijc}(x^h_k)-f_0(x^h_k)]+w^h_k.
$$

Un índice diagonal de torque cambia la entrada de la máquina. Un índice de línea cambia la admitancia y el operador de corriente. Las variables de pérdida y sesgo actúan en la medición, de modo que una pérdida y un torque pueden coexistir. Esta ecuación traduce a notación tensorial la selección de modo. El código V2 la realiza con claves de modo e historias. Para intervenciones físicas simultáneas con interacción no lineal haría falta evaluar el modo conjunto. El tensor de presencia de una ventana, que incluye eventos ya terminados, tampoco equivale al indicador instantáneo $U^h_k$.

La actualización entre dos ubicaciones tiene una forma especialmente simple. Para dos historias fijas de falla en BUS35 y BUS23, con la misma historia previa y dentro del mismo modelo, cada reporte nuevo suma

$$
\log\frac{w_{35,k}}{w_{23,k}}
=\log\frac{w_{35,k-1}}{w_{23,k-1}}
+\log\frac{p(D_k\mid D_{<k},h_{35})}{p(D_k\mid D_{<k},h_{23})}.
$$

Esto permite atribuir el cambio de preferencia a la falla activa o a la recuperación. En el control con carga previa en BUS8 y falla verdadera en BUS35, la mediana del aporte de la recuperación a las log-odds de la barra verdadera fue −115,01 con covarianza fija y −51,14 al incluir incertidumbre física en el despeje. Las ocho decisiones siguieron favoreciendo BUS23. Sobre esos mismos registros, los centroides distinguieron las dos fuentes. En ese régimen había información en las PMU y el modelo de recuperación la ponderaba mal. [Evidencia por fase para BUS35 y BUS23](../reproducibility/fault_site_certificate/README.md)

## Qué significa una celda en cada tensor

| Objeto | Qué guarda una celda | Cómo se interpreta |
|---|---|---|
| **Tensor de episodios** $39\times39\times8$, exportador forense | Peso de que haya empezado al menos un episodio de clase $c$, con activo principal $(i,j)$, en la ventana consultada. Diagonal para barra o instrumento asociado a la barra. Una entrada $i<j$ para cada línea. | Las clases 1–7 codifican los episodios. El canal 0 del exportador significa ausencia de inicio en **esa celda**. La probabilidad de un archivo sin episodios es `count_probability[0]`. Varias celdas pueden tener presencia a la vez. `NaN` indica falta de representación en el catálogo evaluado. [Formato y cuatro ejemplos](../reproducibility/forensic_onset/tensor_examples/README.md) |
| **Marginales forenses V1 y V2** | Diccionario disperso de presencias por `i,j,clase`, tabla `generador,PMU` para el mixto y distribución del conteo por archivo. | Se suman los pesos de las historias retenidas después de aplicar su regla de declaración y localización. El tensor principal guarda el generador del mixto. La segunda tabla identifica con qué instrumento ocurrió. La salida dispersa de V2 y el exportador anterior tienen formatos diferentes. [Implementación de V2](../models/seven_successor.py) |
| **Tensor de discrepancia** $39\times3\times3$ | Firma física y corrección por barra, factor de impedancia y duración. Cada celda puede contener un vector de características. La evaluación produce una distancia por celda. | El grafo producto comparte la corrección entre barras y condiciones. La extensión armónica $\widehat d_U=-\mathcal L_{UU}^{-1}\mathcal L_{UA}d_A$ minimiza energía de Dirichlet con anclas fijas si cada componente tiene un ancla. El supuesto contrastable es que el error físico sea suave en ese grafo. [Derivación, datos y fallo BUS6/BUS31](../reproducibility/joint_discrepancy_20261210/README.md) |
| **Tensor de evidencia de una falla** $39\times3\times3\times3$ | Masa conjunta de $(b,R,X,d)$ bajo la hipótesis de una falla en derivación. Son 1.053 celdas. | Se integra la incertidumbre gaussiana de llegada, despeje y recuperación. Se ponderan las alternativas de severidad y duración por sus priors. Aquí las celdas son explicaciones mutuamente excluyentes de **un** evento y la masa total suma uno. Las 27 celdas de una barra dan su marginal. [Verosimilitud, priors y calibración](../reproducibility/stochastic_tensor_20261210/README.md) |

En los tensores de episodios, si $A_{ijc}$ es «ocurrió al menos un evento de esta clase en este activo», y $N(h)$ es el número de episodios declarados en la historia, las consultas son
$$
\mathcal T_{ijc}=\sum_h w_h\,\mathbf1_{A_{ijc}}(h),\qquad
p_n=\sum_h w_h\,\mathbf1\{N(h)=n\}.
$$
En V2 los pesos se normalizan sobre las historias retenidas con puntuación finita. **Una falla con dos barras plausibles y dos fallas distintas son diagnósticos diferentes.** Las historias y el marginal del conteo conservan esa diferencia.

Dos ejemplos archivados muestran por qué importa la semántica. En `nominal_mixed.npz` la celda mixta identifica BUS35 y PMU19 con peso numérico 1, y el peso de exactamente un episodio es aproximadamente 0,9999998. En `noise_quiet.npz` el mismo lector atribuyó una carga espuria a BUS8. En otra campaña, el tensor de severidad asignó 0,999718 a BUS29 pese a que la falla estaba en BUS38. El conjunto calibrado devolvió ambas barras. Una suma igual a uno comprueba normalización aritmética. La fiabilidad de esa cifra exige datos independientes. [Ejemplos del exportador](../reproducibility/forensic_onset/tensor_examples/README.md) · [Caso real de la simulación BUS29/BUS38](../reproducibility/stochastic_tensor_20261210/README.md)

## Registro de enfoques, decisiones y evidencia

### 1. Física de red y estado de recuperación

**¿Qué verían las ocho PMU si la red continuara recuperándose o si apareciera una nueva intervención?** Conservar el mapa de terminales, la topología vigente y el estado condicionado a cada historia. En el control BUS35 tras carga en BUS8, ampliar la incertidumbre redujo de −115,01 a −51,14 el aporte mediano adverso de la recuperación, y todavía se eligió BUS23 en los ocho casos BUS35. El control de centroides sí distinguió ambas fuentes sobre esos fasores. En ese dominio hay un error del predictor además de incertidumbre. Un modelo más detallado también elevó el coste de cómputo en el observador nativo.

| Línea | Idea y decisión documentada | Evidencia y alcance |
|---|---|---|
| 02 · B0–B3 y PMU virtuales | Comparar equilibrio, corrección con un reporte, filtro causal y suavizado retrospectivo para reconstruir voltajes ocultos. | Componente de reconstrucción evaluado por separado. Un buen voltaje reconstruido todavía admite varias causas del evento. [Contratos de reconstrucción](../sections/05_bayesian_inference.tex) |
| 05 · Identificabilidad del evento | Comparar imágenes del operador PMU tras máscara, ruido, tendencia y severidad. Dos barras pueden tener el mismo subespacio de salto aunque sus trayectorias posteriores difieran. | Derivaciones de separación, soporte y horizonte. Certificado estructural restringido para una isla sin camino de observación bajo una auditoría completa de controladores. [Geometría eléctrica](../reproducibility/recovery_research_20261210/theory.md) · [Certificado estructural](graph_observability_certificate.md) |
| 06 · Física de la recuperación | Separar el cambio de topología del movimiento que permanece tras despejar una falla. Probar representación descriptor, balance energético y covarianza de la recuperación. | Estudios de componentes y controles; la secante necesita sus dos extremos. La comparación del atlas identifica las piezas contrastadas y las que quedaron propuestas. [Atlas y controles](ATLAS_COMPARISON_20261203.md) · [Verificación del balance](../experiments/hbg_verification_20261112/verify_hamiltonian_graph_bayes.py) |
| 13 · Observador nativo de estado y entrada | Propagar la DAE nativa condicionada al modo, incertidumbre de estado, entradas de torque/PQ y ruido instrumental coloreado. | Desarrollo CAL, 105/121 diagnósticos completos, 102 extras y tres registros fallidos. La versión aportó diagnóstico de errores de modelo y latencia. [Ecuaciones](NATIVE_SEVEN_METHOD_20261204.md) · [Resultados](NATIVE_SEVEN_RESULTS_20261204.md) |

**Pregunta abierta. ¿Puede el tensor entrar en la ecuación diferencial?** El modo discreto de cada historia ya cambia la admitancia, la entrada de torque o carga y el operador de medición. Sigue abierta una recursión autónoma y de dimensión fija para las celdas que conserve además la distribución de estados, las asociaciones y el conteo con múltiples eventos. El banco y su marginal son el punto de comparación para probarla.

### 2. Firmas eléctricas y aprendizaje con datos

**¿Qué patrón medido distingue un activo de otro cuando también cambian la intensidad, duración y condición de operación?** Conservar la calibración de la diferencia entre firma física y observada, y permitir amplitud variable. En el mismo ensayo de 24 shunts y con amplitudes por fase, la firma reducida acertó 6 primeras barras y la nativa 21. Dentro del banco nativo, ajustar una amplitud común ya elevó el resultado de 16 a 21. Separar fases mantuvo esos 21 y redujo el tamaño medio del conjunto de 1,67 a 1,38. Es una mejora con referencias etiquetadas por barra. El grafo producto permite intentar extrapolación a barras sin referencia, pero BUS6/BUS31 mostró que la interpolación puede producir decisiones únicas erróneas.

| Línea | Idea y decisión documentada | Evidencia y alcance |
|---|---|---|
| 01 · Antecedente supervisado | Características temporales, eléctricas y espaciales para reconocer eventos. El esquema heredado de nueve etiquetas motivó separar causa física e integridad instrumental. | La correspondencia de etiquetas y los resultados históricos tienen su propio dominio. [Mapa de las nueve etiquetas](../tables/legacy_event_mapping.tex) |
| 09 · Comparadores de aprendizaje | ExtraTrees decide la familia mediante ventanas y rasgos. CNN-F procesa rasgos espectrales tras un disparo. El catálogo físico también da acceso a sitios candidatos a los comparadores. | Comparación directa en el panel causal. La GNN figura como referencia de arquitectura. El ajuste con más datos cambió el balance de aciertos y extras en desarrollo. [Métodos](../sections/comparison_methods.tex) · [Comparaciones por cohorte](RESULTS_HISTORY_20261203.md) |
| 15 · Búsqueda exhaustiva y atlas de firmas | Volver a incluir fuentes que el cribado eliminó y comparar firmas físicas frente a una referencia etiquetada por barra. | En una ablación exploratoria de shunt con seis fuentes verdaderas, buscar entre las 39 barras mejoró de 34/96 a 80/96. En otro ensayo nominal el atlas identificó 76/76 fallas detectadas de 78 programadas. BUS39 quedó debajo del umbral dos veces. [Ablación](../reproducibility/recovery_research_20261210/unpruned_complete.json) · [Atlas nominal](../reproducibility/recovery_site_atlas_20261210/atlas_results.md) |
| 19 · Barra, impedancia y duración | La severidad puede parecer otra fuente. Se exploraron perfil de amplitud, extensión armónica sobre grafo producto y ajuste físico con $R,X,d$ y complemento de Schur. | Hubo fallos de transferencia entre impedancias. El tensor armónico dio dos decisiones únicas BUS31 para una falla BUS6 en contextos emparejados. [Cambio de impedancia](../reproducibility/recovery_impedance_20261210/README.md) · [Grafo producto](../reproducibility/joint_discrepancy_20261210/README.md) · [Perfil físico](../reproducibility/physical_profile_20261210/README.md) |
| 21 · Firmas separadas por fase | Usar una firma etiquetada por barra y perfilar una amplitud positiva durante la falla y otra durante la recuperación. Calibrar el déficit de score de la fuente verdadera. | En otro ensayo pareado, el marginal anterior acertó 16/24 y las firmas por fase 21/24. Cobertura 24/24, 17 decisiones únicas correctas. Con el mismo banco nativo la amplitud común también obtuvo 21/24; separar amplitudes redujo el tamaño medio del conjunto. [Comparación por método](../reproducibility/phase_location_20261210/README.md) |

**Pregunta abierta. ¿Qué aportan Taylor, Kronecker, derivadas y atención?** El grafo producto con Kronecker, las sensibilidades por Jacobiano y el ajuste por mínimos cuadrados tienen realización identificada. La analogía con atención relaciona una consulta y una colección de firmas mediante productos internos. Convertir esos productos en evidencia exige ruido, priors y normalización por hipótesis. Backpropagation o descenso por gradiente podrían ajustar una discrepancia; su ventaja sobre el ajuste existente sigue abierta.

**Pregunta abierta. ¿Puede una huella temporal tipo Shazam ayudar?** En una conversación anterior de P07 se propusieron coincidencias coherentes en tiempo y por PMU, con un Transformer temporal pequeño y un catálogo físico para localizar. Quedó como propuesta frente a las firmas y a los comparadores ya ensayados.

### 3. Inferencia bayesiana y búsqueda de historias

**¿Cuánta evidencia queda a favor de cada historia después de integrar sus variables desconocidas y cuánto peso podemos descartar?** Conservar los priors normalizados, las innovaciones temporales y la auditoría de rivales excluidos. En una ablación con el mismo lector físico, volver a incluir las 39 barras recuperó 46 de 96 ubicaciones que el cribado había perdido. La marginalización sí tiene una derivación exacta bajo el modelo afín declarado. En el lote de recuperación estocástica, añadir los cuatro modos OU dejó iguales las 6/24 primeras barras y los conjuntos de las 24 fallas. La dispersión añadida por sí sola no corrigió el orden de fuentes. La cota de poda existe para el ensayo especializado.

| Línea | Idea y decisión documentada | Evidencia y alcance |
|---|---|---|
| 03 · Banco bayesiano $\mathcal E_B$ | Comparar ausencia de cambio, 16 cargas individuales y 120 pares. Integrar amplitudes para obtener evidencia por soporte y marginalizar para obtener cardinalidad. | Banco por lotes ejecutado, 137 hipótesis y familia de carga conocida. La auditoría encontró un factor $1/(2\pi)$ adicional para los casos de una carga. El prior efectivo de cardinalidad fue proporcional a $(0.20,0.50/(2\pi),0.30)$. El archivo conserva ese resultado y la corrección pendiente. [Nota sobre el prior efectivo](../historical_notes.tex) · [Derivación del banco](../supplement/appendix_e_estimator.tex) |
| 04 · Estimador conjunto $\mathcal E_J$ | Inferir estado, soporte, severidad e historia con restricciones DAE. Eliminar variables continuas por Schur y mantener la incertidumbre entre candidatos en las salidas virtuales. | Contrato teórico. MHE lineal, paridad, secante de ángulos e integración gaussiana tienen comprobaciones de componentes. La versión conjunta no lineal completa sigue abierta. [Contrato y reducción exigida](../supplement/appendix_e_estimator.tex) · [Comprobaciones algebraicas](atlas_core_verification.md) |
| 10 · Estadísticas suficientes y amplitud | Para firma e instante fijos, $u=s^\top\Sigma^{-1}r,\ v=s^\top\Sigma^{-1}s$. Si $v>0$, el ajuste libre da $u/v$. La evidencia bayesiana integra amplitud con prior propio e incluye la normalización. | Se derivaron variantes con amplitud positiva, covarianza finita, ventana compartida y prior de inicio. Las innovaciones condicionales permiten acumular evidencia sin contar dos veces un reporte correlacionado. [Estimador local](joint_predictive_estimator.md) · [Ventana compartida](shared_window_estimator.md) · [Amplitud positiva](positive_gaussian_derivation.md) |
| 14 · Forense fijo, móvil y barrido completo | Transportar el estado al cambiar la topología, buscar inicios por reporte, comparar historias en la ventana completa y revisar la trayectoria. Se pasó de trayectorias nativas a predicción con ecuaciones propias de P07. | Pruebas con inicios ocultos, comparación fijo/móvil y barrido afín de 122 candidatos con reevaluación no lineal. Conservar el estado introduce memoria de lo que la topología anterior dejó en las máquinas. [Topología](forensic_topology.md) · [Reloj](forensic_onset.md) · [Barrido y suavizado](../reproducibility/forensic_sweep/README.md) |
| 17 · Poda con cota | Acotar la masa omitida $Z_D$ por $U_D$. Si $Z_R$ es el peso retenido, el error absoluto de cualquier marginal de presencia es a lo sumo $U_D/(Z_R+U_D)$. | Confirmado contra enumeración en el experimento dedicado de shunt. Validez respecto de los pesos del catálogo puntuado. La extensión a todo el cribado de siete clases sigue abierta. [Demostración y auditoría](../reproducibility/fault_site_certificate/README.md) |
| 20 · Evidencia marginal y recuperación OU | Modelar incertidumbre dinámica de torque en cuatro modos del grafo. Integrar incertidumbre en la verosimilitud y marginalizar $R,X,d$. | En un ensayo de 24 shunts, con y sin OU acertaron 6 primeras barras. Los conjuntos cubrieron 24/24 sin decisiones únicas. La ablación no mostró ganancia de ranking por OU. [Tensor, parámetros y ablación](../reproducibility/stochastic_tensor_20261210/README.md) |

**Pregunta abierta. ¿Se puede usar el «truco de Feynman»?** Se discutió como vía de derivación. La conversación no fijó una única identidad. Diferenciar una integral con respecto a un parámetro y usar una representación de Feynman–Kac de pesos a lo largo de trayectorias son dos propuestas distintas. Falta especificar la integral, sus hipótesis y qué cantidad de P07 se computaría mejor.

### 4. Detección e integridad en secuencias de eventos

**¿Cuándo comenzó algo nuevo, qué flujo sigue disponible y pueden coexistir una intervención eléctrica y una pérdida de PMU?** Conservar la prueba contra la continuación del historial y la identidad del instrumento. Una máscara aporta evidencia directa de pérdida y además determina qué fasores sirven para localizar el evento físico. V2 mejoró de 36 a 39 diagnósticos completos sobre 44 programados frente a V1 en los mismos archivos. Cambiaron conjuntamente covarianza de torque, ventanas, propuestas y selección de la fuente. La comparación mide el paquete. La versión condicional de otro panel redujo extras de 63 a 34 pero perdió 20 diagnósticos completos, así que el balance depende del plazo y del coste de una alarma.

| Línea | Idea y decisión documentada | Evidencia y alcance |
|---|---|---|
| 07 · Observador causal `MET_BAYES_GRAFO` | Ajustar las firmas disponibles por fuente, seguir apertura y retorno, retirar recuperación y contrastar la nueva intervención con la continuación del historial. | Método del artículo. En 510 episodios ANDES, 441 detecciones, 424 familias y 413 diagnósticos completos dentro de 1,5 s, con 100 declaraciones extra. [Derivación ejecutada](EXECUTED_ESTIMATOR_DERIVATION_20261203.md) · [Panel y reloj](../sections/primary_results.tex) |
| 08 · Integridad y eventos mixtos | Usar disponibilidad y sesgo local por PMU. Asociar temporalmente torque y pérdida cercana, conservando las dos identidades. | En el panel causal se ubicaron ambos activos en 20/30 mixtos. Los datos permiten atribuir el efecto al instrumento. La intención maliciosa queda indeterminada. [Definición y panel de siete clases](../main.tex) |
| 11 · Segunda intervención frente a recuperación | Modelar la continuación del primer evento y comparar la hipótesis de otro pulso contra esa continuación. Medir también si el lector entrega la alarma a tiempo. | En un panel pareado, la variante condicional redujo extras de 63 a 34 y también redujo diagnósticos completos de 434 a 414 sobre 510. El reloj de reportes y el de entrega pueden cambiar la conclusión. [Torque condicional](conditional_torque.md) · [Comparaciones históricas](earlier_experiments.md) |
| 22 · Integración de siete clases V1 | Combinar cribado por evidencia marginal de amplitudes, 40 estados físicos y cuatro de recuperación, historia no lineal e integridad. | En el primer panel V1, 38 diagnósticos completos de 44 programados frente a 35 del lector previo. Se perdieron pulsos de BUS39 y una regla de fuente cambió una identificación correcta de BUS32. [Prueba V1](../reproducibility/seven_unified_20261210/README.md) |
| 23 · Integración de siete clases V2 | Inyectar ruido de torque en la ecuación mecánica, considerar ventanas completas, conservar candidatos por generador y mantener la fuente mecánica ganadora del modelo dinámico. | En el nuevo panel pareado, completos original/V1/V2 = 29/36/39 sobre 44. V2 detectó y clasificó los 42 episodios generados. Los tres errores de fuente fueron BUS35 → BUS36 en un bloque. Hubo 22 historias alternativas rechazadas numéricamente. [Informe sellado](../reproducibility/seven_successor_20261210/report.md) |
| 24 · Fusión entre PMU | Transmitir una hipótesis física validada, contexto, incertidumbre y procedencia para que cada receptor prediga sus propios terminales. | Diseño histórico de inferencia distribuida y transferencia al perder/incorporar PMU. Falta una evaluación conjunta que separe evidencia común y privada y controle la doble contabilización. [Propuesta original en el historial](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/blob/da50efc/sections/06_edge_knowledge.tex) |

**Pregunta abierta. ¿Podemos analizar un día completo, múltiples eventos superpuestos y datos ABC, frecuencia y ROCOF?** Es el objetivo de generalización planteado. V2 se probó en archivos de 24 s con hasta dos pulsos separados y pérdidas observadas. Los archivos ejecutados contienen cuatro coordenadas fasoriales y disponibilidad por flujo. Si se derivan frecuencia y ROCOF del mismo ángulo, su covarianza debe reflejar ese origen común.

### 5. Tensor, resolución espacial y decisión de publicación

**¿Qué podemos decir al operador sobre presencia, número de episodios, ubicación y riesgo de equivocarnos?** Conservar por separado presencia por celda, conteo y par generador–PMU. Para fallas BUS23/BUS35, una regla con contexto previo conocido dio 24 ubicaciones únicas correctas y ocho dobles en 32 registros. Un umbral de publicación demasiado exigente también puede perder alarmas útiles. En el ensayo de 86 eventos, el intercambio del score de fuente a tiempos fijos dejó 40 diagnósticos completos; los nuevos tiempos de publicación los redujeron a 30. Esto identifica un fallo de la regla de publicación en ese ensayo.

| Línea | Idea y decisión documentada | Evidencia y alcance |
|---|---|---|
| 12 · Liberación de la alerta | Acumular margen entre activos, permitir demora y comparar ajustes de inicio con retornos de signo opuesto al despeje o recierre. | Exigir margen sostenido redujo extras a costa de aciertos. Emparejar apertura con recierre ganó 21 diagnósticos en otro ensayo de desarrollo; dar prioridad al retorno después perdió siete ubicaciones. [Margen](asset_commitment.md) · [Emparejamiento](switch_pair.md) · [Contraprueba](recovery_return.md) |
| 16 · Tensor por historia, por celda y por conteo | Conservar el respaldo a varios episodios, distinguir ausencia local y global e identificar el segundo activo del mixto. | Exportador ejecutado, archivos consultables y ensayo de control con falsa carga en BUS8. [Esquema y ejemplos](../reproducibility/forensic_onset/tensor_examples/README.md) |
| 18 · Una barra o varias | Comparar familias de medias $s_b+B_bz$ con $\lVert z\rVert\le\rho_b$, derivando $B_b$ de las sensibilidades físicas y calibrando el radio. Contrastar también acuerdo entre fase activa y recuperación. | La regla pareada BUS23/BUS35 produjo 24 decisiones únicas correctas y ocho conjuntos dobles en 32 registros. En el estudio minimax de 15 pares sólo tres pares aislados admitieron decisión única y ninguno tras la carga previa. La regla puede ser conservadora. [Estudio pareado](../reproducibility/fault_site_certificate/README.md) · [Minimax](../reproducibility/minimax_sites/results.md) |

**Pregunta abierta. ¿Cuándo conviene esperar, publicar varias barras o detenerse?** Existen márgenes y reglas de conjuntos contrastados en dominios definidos. Quedan abiertas una pérdida común de demora, falsa alarma, fuente errónea y tamaño del conjunto, y la calibración del riesgo **condicionado a emitir una sola barra**, en las siete clases y con desajuste de planta.

## Cómo combinar estas familias en un solo estimador

**Diseño propuesto sobre la referencia congelada V2.** La unidad de inferencia sería una historia $h$ con inicio, intervención, activo eléctrico y condición del instrumento. El modo de $h$ selecciona las ecuaciones de la red. Cada historia transporta su estado continuo y su incertidumbre hasta el siguiente reporte. Se generarían candidatas usando cambios de disponibilidad, saltos eléctricos y residuos dinámicos. Las firmas, los árboles o la atención podrían proponer candidatos baratos; su utilidad se mediría por la fracción de verdades retenidas al mismo coste.

1. **Predecir la observación de cada rival.** Usar el estado anterior, la topología, el terminal de corriente y el modelo físico para formar una media predictiva. Ajustar con datos de desarrollo el error sistemático y su covarianza por contexto. Distinguir referencias disponibles por activo de transferencia a activos sin etiquetas. En torque, la incertidumbre mecánica entra en base de torque y se propaga a velocidad a través de la inercia.
2. **Calcular una sola evidencia para el reporte.** Sea $D_k=(m_k,y_k^{\rm obs})$. Para una historia fija, sea $\theta$ su severidad y duración y sea $x_k$ su estado. El incremento propuesto es

   $$
   \ell_{h,k}=\log\int p(D_k\mid x_k,\theta,h)\,
       p(x_k,\theta\mid D_{<k},h)\,dx_k\,d\theta .
   $$

   Para comparar hipótesis de integridad, el primer factor incluye el modelo de disponibilidad y el de los fasores presentes. En una aplicación que tome los huecos como observados, se condiciona en esa máscara y se conserva su asociación con el episodio. La firma empírica puede corregir la media del modelo en este mismo factor. Si se usan resúmenes de fase activa y recuperación, la segunda contribución se condiciona en la primera. Multiplicar las probabilidades de un IEKF y una firma derivados de los mismos fasores contaría dos veces parte de la señal. V2 integra amplitud en el cribado y usa amplitud nominal en la reevaluación final; llevar la incertidumbre de severidad hasta esta última comparación es la diferencia propuesta.
3. **Mantener los rivales y formar las consultas.** Actualizar el peso de cada historia a partir de su peso anterior o del de su rama padre y de $\exp(\ell_{h,k})$. Conservar la masa descartada, o registrar que su cota se desconoce, y registrar aparte las ramas que fallan numéricamente. Sumar los pesos para obtener presencia por clase y activo, conteo y par generador–PMU. Para una localización por episodio, condicionar primero en el intervalo y clase del episodio: un archivo puede contener dos eventos.
4. **Tomar la decisión al coste que corresponda.** En operación causal se puede publicar la detección o la pérdida de PMU, y actualizar después la localización con un tiempo de entrega registrado para cada salida. En análisis forense se usan también los reportes posteriores al despeje. Calibrar en bloques independientes la publicación de una barra y medir por separado cobertura, tamaño de conjunto, frecuencia de decisiones únicas y error entre esas decisiones. El óptimo de Bayes se refiere a una pérdida especificada y una distribución predictiva correcta. La unificación está pendiente de implementación y ensayo como conjunto.

## Qué revelan los fallos y cómo distinguir sus causas

**BUS35 llegó al filtro final.** Recuento retrospectivo de los doce pulsos de torque, solos o mixtos, del panel sellado de V2. Se fijan los tiempos, la clase y los demás eventos de la historia ganadora. En los tres errores se sustituye únicamente la fuente 36 por 35 y se busca la historia correspondiente en el registro de hipótesis. Las tres rivales con BUS35 se evaluaron con score finito. La diferencia de score final a favor de BUS36 fue 4,62 después de la apertura de línea, 3,91 en el mixto y 5,87 antes de la carga. Con esa historia y esos tiempos, ampliar el cribado no elimina la preferencia incorrecta del modelo. Este contraste no descarta mejoras por otros tiempos, otras severidades o un modelo de recuperación distinto.

| Fuente dinámica y firma calibrada, a tiempos de V2 | Episodios de torque |
|---|---:|
| Ambas acertaron la fuente | 8 |
| Sólo la dinámica acertó | 1 |
| Sólo la firma acertó | 1 |
| Ambas fallaron | 2 |

En esta lectura ambas rutas dan 9/12 por separado. Si el acuerdo autorizara una fuente única, emitiría diez decisiones y dos serían erróneas. Ampliar sólo los desacuerdos dejaría intactos esos dos errores. Los tres fallos dinámicos proceden de BUS35 en el mismo bloque; BUS36 sólo compitió como rival en esta prueba. Este recuento reutiliza predicciones ya puntuadas y sirve para diagnosticar el procedimiento. Se reproduce en `results.json` seleccionando `arm=successor` y clases 3 y 6. Se comparan `call.i` y `call.calibrated_source[0]` con la fuente verdadera, y en `predictions.json` se restan los `log_weight` de las dos historias con iguales tiempos y demás claves. [Predicciones selladas](../reproducibility/seven_successor_20261210/predictions.json) · [Verdades y correspondencias por evento](../reproducibility/seven_successor_20261210/results.json)

**El contraste prioritario es simétrico entre fuentes.** Propuesta de prueba: generar pares nuevos con torque verdadero en BUS35 **y** en BUS36. Dentro de cada par mantener iguales amplitud, duración, condición inicial, intervención previa, ruido y máscara de PMU. Variar estos factores entre bloques y separar desarrollo, calibración y prueba por bloque completo. Congelar antes de abrir la prueba los predictores, priors, selección de ventanas y coste de emitir una o varias barras.

| Lectura sobre los mismos reportes | Qué permitiría concluir |
|---|---|
| Comparar un control de firmas entrenado con otras realizaciones de ambos sitios contra la física reducida, con la misma ventana, máscara y clase conocidas. Descomponer la razón de verosimilitudes en fase activa y recuperación condicionada. | Si el control separa ambos sitios y la física invierte el orden, los canales contienen señal discriminante en ese régimen. Si ambos fallan, sigue abierta la atribución entre operador, ruido, modelo y variabilidad de severidad. |
| Fijar sucesivamente candidato, inicio y rival en una evaluación diagnóstica. Contrastar amplitud nominal frente a integración de amplitud/duración en el score final. | Distingue exclusión de la verdad, error de reloj y confusión entre severidad y sitio. Las ayudas con verdad conocida sirven para el diagnóstico; la evaluación de siete clases conserva inicios y etiquetas ocultos. |
| Comparar V2 congelada con la regla propuesta en el catálogo completo. Puntuar las siete clases, extras, latencia causal, exactitud por activo y riesgo de decisión única por bloque. | Determina si lo ganado en el par se mantiene en el sistema completo y a qué coste. Un conjunto que cubre ambas barras es una salida útil si se declara su tamaño. Por sí solo no aporta una ubicación exacta. |

**Primer ensayo de integración en la decisión final, 11 de diciembre.** Se reprodujeron los doce episodios con torque que V2 identificó en el archivo ANDES, manteniendo su cronología inferida y comparando diez generadores con tres intensidades cada uno. Integrar la intensidad redujo la pérdida logarítmica de fuente de 1,202 a 0,462 nats por episodio. Ambas rutas acertaron 9/12 ubicaciones. En los tres BUS35 confundidos con BUS36 subió el peso de BUS35, sin cambiar la primera barra. Es un contraste retrospectivo entre dos puntuaciones de fuente sobre los mismos registros. La derivación vincula el modelo de red, la corrección aprendida, la actualización del estado, la marginalización y la condición para certificar una decisión. [Derivación y resultados por episodio](../reproducibility/torque_source_mixture_20261211/README.md) · [Scores de las 360 reproducciones](../reproducibility/torque_source_mixture_20261211/replay.json)

## Cronología y continuación

**Separación de la reconexión y el torque, 11 de diciembre.** Tres ensayos congelados compararon cómo pronosticar la señal de LINE16–17 sin torque desde los reportes previos al evento. La primera sustracción híbrida acertó la primera barra en 30/48 y el ajuste por canal aplicado a la discrepancia en 34/48, cada uno en su propia cohorte. Al combinar por canal los pronósticos completos de física y referencias, en 24 pares nuevos el ranking acertó 41/48 frente a 37/48 de la regla histórica en los mismos archivos. El método publicó 31 ubicaciones únicas correctas y 17 pares; antes se publicaban siempre ambas barras. Las referencias de la maniobra solas igualaron esos 41 aciertos. En los 24 registros históricos que motivaron la intervención, la primera barra pasó de 14 a 22 aciertos, con una única errónea entre 16 publicadas. [Sustracción inicial](../reproducibility/torque_separation_20261211/README.md) · [Pesos por canal](../reproducibility/torque_reliability_20261211/README.md) · [Confirmación ciega y controles sin torque](../reproducibility/torque_forecast_blend_20261211/README.md)

**Pares nuevos BUS35/BUS36, 11 de diciembre.** Se generaron 106 pares ANDES en tres ensayos con aprendizaje, calibración y prueba separados. En la primera prueba, con límites verdaderos revelados sólo para el diagnóstico por fase, la firma empírica acertó 28/32 en el pulso y 21/32 en recuperación, frente a 18/32 y 17/32 del modelo físico. En la segunda prueba la potencia relativa por frecuencia y terminal acertó 28/32 frente a 21/32 de Haar en los mismos archivos. Las cuatro ubicaciones únicas erróneas ocurrieron después de una apertura y reconexión previa. Una tercera regla congelada, usando sólo el prefijo PMU para identificar esa maniobra, publicó 20 únicas correctas y 28 pares de barras en otros 48 registros. La inferencia está condicionada a la consulta de torque BUS35/BUS36. En una evaluación secundaria al acoplar la firma espectral a las detecciones V2 del primer panel, tiempo, clase y ubicación coincidieron en 25/32, frente a 14/32 con V2 sola. [Diagnóstico por fase](../reproducibility/torque_pairs_20261211/README.md) · [Confirmación espectral](../reproducibility/torque_spectrum_20261211/README.md) · [Decisión de una o dos barras](../reproducibility/torque_context_20261211/README.md)

| Fecha documentada | Hito que permite recuperar la decisión |
|---|---|
| Septiembre de 2026 | `82c6edf` formuló diagnosabilidad e inferencia bayesiana. `da50efc` planteó transferencia entre PMU. `11cf2d4` formalizó soportes múltiples. `3f52fd5` distinguió los contratos bayesianos por lote y conjunto. |
| Octubre de 2026 | `828cdc9` fijó la presentación del sistema IEEE-39 y la arquitectura por fases. Es un hito de representación del método y de preservación del mapa eléctrico. |
| Noviembre de 2026 | `6c71cc7` evaluó la reducción descriptor, `ebbf73e` la memoria de recuperación, `905d854` registró fallos de transferencia de fuente y `fc0365c` el protocolo de marginalización del inicio. |
| Diciembre de 2026 | Observador causal y desarrollo nativo, lectores forenses móvil/fijo, certificados y calibración de fuentes. `92c57ac` congeló el tensor de evidencia de shunt. `a7bda10` fijó el localizador por fases. `53d89a6` y `b41f58a` congelaron las dos integraciones de siete clases. `55a8783` selló las predicciones V2 antes de puntuar. `3b64fd5` publicó los resultados. |

Para incorporar una idea nueva, añadir una fila con **pregunta, propuesta, relación con la versión anterior, estado de ejecución y fuente**. Cuando haya un ensayo, registrar qué datos recibió el lector, qué se congeló antes de probar, el denominador, los casos fallidos y qué decisión cambió. Una idea recordada sin archivo puede entrar como antecedente con fecha aproximada y procedencia explícita. Así queda disponible sin convertirla prematuramente en resultado.
