# Estimación forense con ocho PMU en IEEE-39

**Decisión científica.** El objeto que estimamos es una historia de intervenciones en la red y en los instrumentos. Dos explicaciones pueden compartir el mismo instante de inicio y predecir corrientes distintas al despejar la falla. También pueden producir casi el mismo registro en las ocho PMU. Por eso el método entrega la cronología, la primera ubicación y, donde hay calibración, el conjunto de ubicaciones compatibles. La comparación decisiva es cuántas veces acierta simultáneamente el tiempo, la clase y todos los activos en un archivo anónimo completo. [Registro de las 24 líneas de investigación](REGISTRO_DE_IDEAS_P07.md) · [Prueba de integración con registros nuevos](../reproducibility/seven_reclosure_20261211/README.md)

## 1. Problema, datos y respuesta

En la validación nueva congelamos la regla en `0163b6d`, generamos 32 registros ANDES y sellamos las predicciones en `d62c2a9`. Los tres lectores detectaron y clasificaron 48/48 episodios, con cero extras. V2 acertó todos los activos en 43/48 y la integración en **46/48**. En los ocho torques posteriores a LINE16–17, el primer puesto pasó de 5/8 a 8/8 y se publicaron cinco barras únicas correctas y tres conjuntos de dos. Las referencias de maniobra igualaron al híbrido. Los dos fallos pendientes ocurrieron en otra línea y en un mixto con pérdida de PMU29. Cuatro bloques independientes permiten identificar qué cambió y justifican replicar antes de generalizar. [Datos, protocolo y resultados por clase](../reproducibility/seven_reclosure_20261211/README.md)

| Elemento | Qué conoce el lector |
|---|---|
| Red | IEEE-39, parámetros eléctricos, transformadores, generadores, punto nominal y terminal de corriente asociado a cada PMU. Una apertura cambia tanto la admitancia como la corriente en el terminal afectado. |
| Registro | A 30 reportes/s, en barras 2, 5, 6, 10, 19, 22, 29, 39. Por instrumento llegan log-magnitud relativa de tensión, ángulo de tensión en radianes, magnitud de corriente en amperios, ángulo relativo de corriente en grados y disponibilidad. Los archivos de prueba tienen 24 s. Una máscara cero significa reporte ausente. |
| Variables ocultas | Estado y recuperación de las máquinas, número de episodios, inicios, clase, fuente y severidad. Impedancia y duración importan para falla en derivación. Una pérdida de reportes puede coexistir con un torque. |
| Salida | Cronología con inicios, clases y activos, distribución aproximada del conteo, presencia por clase y activo, par generador–PMU en el mixto, y registro de hipótesis rivales. Una celda por rama ocupa un único triángulo de la matriz. |

El catálogo comprende **1** falla en derivación, **2** apertura temporal de línea, **3** pulso de torque, **4** pulso de carga, **5** pérdida de PMU, **6** torque más pérdida próxima de PMU y **7** sesgo de magnitud de PMU. La historia vacía representa operación sin un episodio nuevo. Las clases 5 y 7 describen efectos en la medición. Determinar intención o autoría de una alteración requiere información adicional. Los canales disponibles en estos ensayos son fasores. Las mediciones trifásicas independientes, frecuencia y ROCOF quedan para una campaña con esos canales. Las diferencias sucesivas del mismo ángulo tendrían errores correlacionados. [Operador de terminales](terminal_operator_audit_20261203.md) · [Contrato de siete clases](../reproducibility/seven_successor_20261210/README.md)

## 2. Cinco familias y qué conservar

| Familia | Decisión que conservar | Qué reveló el ensayo |
|---|---|---|
| Física y recuperación | Propagar el estado propio de cada historia con su topología y ruido mecánico en unidades de torque. Incluir la recuperación sin evento como rival. | En el último panel especializado, restar la recuperación puramente física acertó 27/48 primeras barras, con 23/24 en BUS35 y 4/24 en BUS36. Un predictor puede introducir un sesgo espacial al intentar quitar una oscilación. [Comparación sobre los mismos archivos](../reproducibility/torque_forecast_blend_20261211/README.md) |
| Firmas de fuente | Distinguir amplitud de ubicación. En shunt, ajustar amplitud en el intervalo activo y en la recuperación por barra. En torque, conservar la distribución de potencia por banda y terminal. | En 24 shunts, el tensor estocástico previo acertó 16 primeras barras y la firma nativa por fases 21. Cubrió 24/24 y dio 17 únicas correctas. Requerir acuerdo entre fases redujo las únicas a siete, con la misma cobertura. [Comparación de shunt](../reproducibility/phase_location_20261210/README.md) |
| Historias y evidencia | Buscar inicios en el archivo completo, conservar rivales de cada familia y generador, volver a evaluar con la topología conmutada. Integrar la amplitud en el cribado. | En los mismos 44 episodios, el lector original, V1 y V2 acertaron conjuntamente 29, 36 y 39. V2 retuvo tres errores de fuente y un archivo ANDES fallido con dos episodios. [Resultados por clase](../reproducibility/seven_successor_20261210/report.md) |
| Integridad y composición | Usar la disponibilidad para localizar la PMU perdida, estimar sesgo en canales presentes y asociar pérdida próxima y torque conservando ambos activos. | V2 acertó los cuatro huecos, los cuatro sesgos y tres de cuatro mixtos. En el cuarto mixto identificó la PMU y confundió el generador. [Desglose de errores](../reproducibility/seven_successor_20261210/report.md) |
| Tensor y decisión | Separar presencia y conteo. Calibrar la emisión de una barra por régimen y registrar cuánto cuesta abstenerse. | En 480 consultas pareadas de shunt, el criterio minimax emitió 48 únicas correctas y 432 pares. El control de centroides acertó los 480 primeros puestos. La abstención de un modelo conservador por sí sola dice poco sobre la información que contienen las PMU. [Ensayo minimax](../reproducibility/minimax_sites/results.md) |

El Laplaciano de un grafo producto permite extender una corrección por barra, impedancia y duración desde celdas de referencia \(A\) a celdas sin referencia \(U\). Minimizar \(\tfrac12 d^\top Ld\) con \(d_A\) fijo da \(L_{UU}d_U=-L_{UA}d_A\), de solución única si cada componente libre queda anclada. La extrapolación depende de la suavidad eléctrica de la discrepancia. Las confusiones BUS6/BUS31 justifican conservar este método como control en una evaluación de barras excluidas del entrenamiento. Haar, firmas espectrales, ExtraTrees y CNN-F también permiten comparaciones sobre la misma entrada. Para incorporar GNN, atención o Hilbert–Huang falta una ablación pareada que mejore la decisión completa o reduzca coste al mismo nivel de acierto. [Grafo producto](../reproducibility/joint_discrepancy_20261210/README.md) · [Contraste espectral](../reproducibility/torque_spectrum_20261211/README.md) · [Comparadores evaluados](../sections/comparison_methods.tex)

El antecedente causal con el que conviene comparar es el observador MET_BAYES_GRAFO. En el panel de 510 eventos, con límite de entrega de 1,5 s, acertó 413 diagnósticos completos y produjo 100 declaraciones extra. ExtraTrees acertó 98 con 11 extras, y la CNN-F adaptada 97 con 10. Los tres permanecieron silenciosos en los 165 archivos enteramente tranquilos. Al comparar hay que conservar el presupuesto de entrenamiento, el reloj de entrega y los extras de cada lector. El resultado causal de 413/510 y el forense de 39/44 pertenecen a poblaciones y relojes distintos. [Panel y comparadores causales](RESULTS_HISTORY_20261203.md)

## 3. De Kirchhoff a una probabilidad por historia

**Predecir lo que vería la PMU.** Sea \(h\) una historia con clase, activo y tiempos de conexión y despeje para cada intervención. El indicador de activación de sus celdas selecciona el modo \(q_k(h)\). Para una rama \(e\), \(A_e\) inserta sus dos terminales y \(Y_{e,q}\) contiene su sello, incluido el transformador cuando corresponde. Los productos y divisiones entre vectores de barra se toman componente a componente. La red y la máquina obedecen

$$
Y_q=\sum_e A_eY_{e,q}A_e^\top+Y_{\rm sh,q},\qquad
Y_q V+\overline{S_L/V}=\Pi_g I_g,\qquad I_{\rm terminal}=D_q V,
$$
$$
\dot\delta=120\pi\omega,\qquad
M\odot\dot\omega=P_{e0}+p_m+\tau_q+B_\eta\eta-P_e-D\odot\omega,\qquad
T_g\odot\dot p_m=-p_m-R_g\odot\omega .
$$

La apertura modifica \(Y_q,D_q\), el shunt añade admitancia nodal, la carga cambia \(S_L\) y el torque introduce \(\tau_q\) en la máquina. La inyección eléctrica viene de \(P_e=\Re(E\odot\overline{I_g})\). V2 inicializa el flujo AC y usa una reducción tangente de Kirchhoff en referencia angular móvil. Sus 44 estados son los diez ángulos, velocidades, desviaciones de potencia mecánica y variables de flujo interno, más cuatro coordenadas de torque en una base de grafo. Estas últimas siguen \(\eta_{k+1}=a\eta_k+\nu_k,\ a=\exp(-\Delta t/0.6)\). El sesgo actúa sobre la medición y la máscara selecciona las filas disponibles. ANDES aporta registros de calibración y contraste. La propagación durante la inferencia usa las ecuaciones de P07. [Reducción, dinámica, operadores y covarianzas](../reproducibility/seven_successor_20261210/README.md)

**Derivar el ajuste por reporte.** En una rama, el prior es \(x\sim N(m^-,P^-)\), el operador fasorial en filas disponibles es \(g_q\) y la covarianza instrumental es \(R\). Alrededor del iterado \(x_i\), sea \(H_i=\partial g_q/\partial x\) y \(d_i=y-g_q(x_i)\), respetando la periodicidad angular. Minimizar la suma cuadrática del error previo y el residuo linealizado e igualar el gradiente a cero da

$$
\big[(P^-)^{-1}+H_i^\top R^{-1}H_i\big](x_{i+1}-m^-)
=H_i^\top R^{-1}\big[d_i+H_i(x_i-m^-)\big].
$$

Con \(K_i=P^-H_i^\top(H_iP^-H_i^\top+R)^{-1}\), resulta \(x_{i+1}=m^-+K_i[d_i+H_i(x_i-m^-)]\). El prior queda fijo durante las iteraciones de ese reporte. El estado corregido se propaga con \(F_q\) y \(P^-_{k+1}=A_qP_k^+A_q^\top+Q_q\), donde \(A_q\) es el jacobiano del paso. Éste es el óptimo del subproblema cuadrático local. Cada rama conserva media, covarianza, historia y evidencia acumulada. El barrido forense también conserva datos por instante para proponer inicios anteriores. [Implementación V2](../models/seven_successor.py) · [Bell y Cathey, actualización iterada](https://doi.org/10.1109/9.250476)

**Resolver la amplitud y comparar historias.** En un intervalo, \(r=y-\mu_{\rm continuación}\) y \(S_h\) reúne firmas de amplitud unitaria visibles en las ocho PMU. Tras integrar la incertidumbre de llegada, \(\Sigma=GPG^\top+R\) en el modelo lineal gaussiano con ruido independiente. Para un pulso libre,

$$
J(a)=\tfrac12\|r-as\|_{\Sigma^{-1}}^2,\qquad
J'(a)=-u+va,\quad u=s^\top\Sigma^{-1}r,\quad v=s^\top\Sigma^{-1}s,
\qquad \hat a=u/v \quad(v>0).
$$

Cuando \(v=0\) esos reportes no identifican la amplitud en el modelo. Para amplitudes con prior gaussiano \(N(\mu_a,\Lambda^{-1})\), los estadísticos de innovación actualizan la precisión y el término lineal. Con \(\widetilde S_k\) la firma que queda después de predecir a partir de reportes anteriores, \(e_k\) la innovación bajo continuación y \(\Omega_k\) su covarianza, se obtiene

$$
J_0=\Lambda,\quad b_0=\Lambda\mu_a,\qquad
J_k=J_{k-1}+\widetilde S_k^\top\Omega_k^{-1}\widetilde S_k,\quad
b_k=b_{k-1}+\widetilde S_k^\top\Omega_k^{-1}e_k,\quad
J_k\hat a_k=b_k .
$$

Para un modelo afín fijo con amplitud gaussiana libre, la evidencia relativa logarítmica es

$$
\log {\rm BF}_h=\tfrac12\big(b_T^\top J_T^{-1}b_T-\mu_a^\top\Lambda\mu_a\big)
+\tfrac12\log\!\frac{|\Lambda|}{|J_T|}.
$$

Si el prior se restringe a amplitudes positivas, se suma el logaritmo de la razón entre las probabilidades posterior y previa del ortante positivo. V2 usa esta integración en el cribado y reevalúa las historias retenidas con IEKF y amplitud nominal. Para cada historia retenida asigna \(w_h\propto\exp(\ell_h-\ell_0-|h|\log(TK))\), con \(T\) instantes y \(K\) candidatos por instante en la penalización. \(\ell_h\) acumula las innovaciones predictivas una vez por reporte. Reemplazar en el futuro esta reevaluación por la evidencia marginal de severidad de la dinámica no lineal es una hipótesis experimental distinta. [Derivación de la integral truncada y diferencias entre las dos etapas](../reproducibility/seven_successor_20261210/README.md)

**Recursión de historias y reloj del diagnóstico.** En el modelo generativo ideal la comparación entre una continuación, una nueva intervención y un cambio del instrumento se hace reporte a reporte. Si \(D_k=(m_k,y_k^{\rm obs})\), se reparte el peso del padre según la ley de aparición de eventos y luego se aplica la verosimilitud predictiva

$$
\bar w_{h,k}=\sum_{h'}p(h\mid h')w_{h',k-1},\qquad
w_{h,k}=\frac{\bar w_{h,k}p(D_k\mid D_{<k},h)}
                 {\sum_j\bar w_{j,k}p(D_k\mid D_{<k},j)} .
$$

Si dos historias fijas siguen vivas, el nuevo reporte suma a sus log-odds la diferencia de log-verosimilitudes predictivas. Para innovaciones gaussianas de igual dimensión se puede mostrar el aporte de cada fase,

$$
\Delta\log O_{35,36;k}
=\tfrac12\left[
 e_{36,k}^{\top}\Omega_{36,k}^{-1}e_{36,k}
-e_{35,k}^{\top}\Omega_{35,k}^{-1}e_{35,k}
+\log\frac{|\Omega_{36,k}|}{|\Omega_{35,k}|}\right].
$$

La fórmula compara los fasores disponibles bajo la misma máscara. Si los rivales predicen disponibilidades distintas, se añade su log-razón de máscara. En V2 los huecos se extraen de la máscara observada. La versión causal respondería usando \(D_{1:k}\). El lector forense probado fija el horizonte \(T\), relee el archivo completo bajo las cronologías retenidas y puede usar el recierre para revisar la fuente de un evento pasado. Para convertirlo en servicio causal hay que cambiar el acceso a muestras futuras, fijar un costo de demora y volver a evaluar falsas alarmas y tiempo de declaración. [Banco forense y verosimilitudes](../reproducibility/forensic_sweep/README.md)

## 4. Corregir la fuente y leer el tensor

**Extensión de transferencia.** Para torque en BUS35/BUS36 tras una línea excluida del ajuste o durante un hueco PMU29, la prueba posterior favorece usar referencias aprendidas con una métrica de ángulos relativos, actualizada según la disponibilidad. En dos regímenes primarios de 96 torques, este lector acertó tiempo, clase y fuentes en 89/96. El híbrido con pronóstico dinámico y pendiente de torque física logró 67/96 diagnósticos completos y 72/96 primeras barras. Esta extensión se evaluó con su propia búsqueda de torque o ausencia dentro de una ventana y dos fuentes candidatas. El ensayo anterior de siete clases conserva sus métricas de archivo completo. [Derivación, comparación por línea y máscara](../reproducibility/torque_relative_holdout_20261211/README.md)

En una reconexión, la perturbación anterior todavía aporta oscilación cuando llega el torque. \(P_{m,c}\) predice en P07 la reconexión sin torque y \(D_{m,c}\) interpola 21 registros independientes sin torque sobre siete inercias. En cada canal \(c\) se congela un peso de fiabilidad \(w_c\). Se combinan los **pronósticos completos** \(S_{m,c}=w_cP_{m,c}+(1-w_c)D_{m,c}\). Para cada inercia de la rejilla, apilando los canales centrados y escalados del prefijo y del pronóstico, el ajuste explícito es

$$
\hat a_m={\rm clip}_{[0.25,1.75]}
  \frac{\langle S_m^{\rm pre},y^{\rm pre}\rangle}{\|S_m^{\rm pre}\|^2},\qquad
\hat m=\arg\min_m\|y^{\rm pre}-\hat a_m S_m^{\rm pre}\|^2,\qquad
r^{\rm post}=y^{\rm post}-\hat a_{\hat m}S_{\hat m}^{\rm post}.
$$

El código protege el denominador numérico. Sólo consume el prefijo para estimar la recuperación. En el residuo toma potencia relativa de 32 canales en cuatro bandas y evalúa el discriminante lineal congelado \(s=\beta^\top\phi(r)+b\). En el híbrido, \(s>0.45969905\) favorece publicar sólo BUS35. Con \(s<-0.45969905\) se publica sólo BUS36. En medio se conservan ambas. El valor exacto se lee del archivo de calibración. El rango 18 de 19 máximos de déficit por par corresponde a cobertura marginal objetivo de 90 % para pares intercambiables bajo la consulta de calibración. La selección posterior por un detector cambia la población y obliga a medir otra vez cobertura y errores entre únicas. [Pesos y pronósticos](../reproducibility/torque_forecast_blend_20261211/README.md) · [Principio de calibración por rango](https://arxiv.org/abs/2107.07511)

El piloto integrado evalúa esa consulta en **cada historia** con apertura inferida de LINE16–17, duración de 24 reportes, torque simple candidato BUS35/BUS36 en la ventana registrada, máscara completa y acuerdo en el instante de cierre. Mantiene la cronología, los pesos y el conteo de V2. Usar los mismos fasores para la decisión condicional de fuente evita multiplicar dos puntuaciones dependientes como si fueran evidencias independientes. El clasificador especializado puede corregir un activo. Una omisión previa de detección permanece como omisión. [Regla por historia](../models/seven_reclosure.py)

Para consultar una celda \(e=(i,j,c)\), una historia con fuente incierta admite varias asignaciones \(\mathcal A_h\). Sea \(1_e(A)\) el indicador de que el activo–clase aparece al menos una vez en esa asignación del archivo. La implementación conserva

$$
T^-_e=\sum_h w_h\min_{A\in\mathcal A_h}1_e(A),\qquad
T^+_e=\sum_h w_h\max_{A\in\mathcal A_h}1_e(A),\qquad
p_n=\sum_h w_h\,\mathbf1\{N_h=n\}.
$$

Así, una única historia con un torque de fuente \(\{35,36\}\) aporta una unidad al conteo de torque y admite dos celdas. Si una segunda historia de peso 0,3 dice «torque sólo en 36» y la ambigua pesa 0,7, los intervalos de presencia de torque son \([0,0.7]\) en 35 y \([0.3,1]\) en 36. Estos límites describen las asignaciones compatibles con los pesos retenidos. En esta implementación sólo abren la nueva ambigüedad de torque, mientras los conjuntos de shunt y los activos mixtos conservan sus salidas propias. La incertidumbre por historias omitidas y el desajuste del modelo requieren verificaciones adicionales. [Prueba de conservación del conteo y de los límites](../tests/test_seven_reclosure.py)

## 5. Qué significa óptimo y cómo refutar la propuesta

- **Estado y amplitud.** El filtro de Kalman da la media de mínimo error cuadrático para el modelo lineal gaussiano especificado. La amplitud y la integral anterior son exactas para la historia afín fija. El IEKF resuelve sucesivas aproximaciones locales del problema no lineal. [Särkkä y Svensson](https://users.aalto.fi/~ssarkka/pub/bfs_book_2023_online.pdf)
- **Decisión.** Dado el posterior verdadero y una pérdida \(L\), la acción de Bayes es \(d^*=\arg\min_d\sum_h L(d,h)p(h\mid y)\). Para ubicación exacta 0–1 de un episodio, se suma la probabilidad de todas sus severidades, duraciones e historias antes de elegir barra. Para conjuntos no vacíos, con pérdida \(C_m\,1\{b\notin A\}+C_s|A|\), se incluyen las barras con \(p_b>C_s/C_m\) y se conserva una de probabilidad máxima si ninguna supera el umbral (los empates admiten varias soluciones). La decisión efectivamente ensayada emplea calibración por rango y un costo implícito distinto. Un primer puesto, una única publicada y una probabilidad calibrada son tres salidas diferentes.
- **Poda.** Si \(Z_R\) es la suma positiva de pesos sin normalizar retenidos y \(U_D\) acota superiormente la suma de todas las ramas omitidas bajo el mismo modelo y horizonte, la masa omitida satisface \(\epsilon\le U_D/(Z_R+U_D)\). Al renormalizar, la probabilidad de cualquier evento cambia como máximo en \(\epsilon\). Un margen entre los dos primeros marginales retenidos mayor que \(2\epsilon\) basta para mantener el primer puesto. En un banco específico de shunt se contrastó el certificado contra una enumeración exhaustiva. En V2 el cribado de tiempos y activos y los fallos numéricos dejan \(U_D\) desconocido. [Certificado restringido y comprobación exhaustiva](../reproducibility/fault_site_certificate/README.md)
- **Aporte atribuible a P07.** La hipótesis defendible es que condicionar la recuperación al evento anterior, proyectarla en los terminales reales y calibrar cuándo publicar una fuente permite recuperar información espacial con sólo ocho PMU. La comparación que puede refutar el valor adicional de la física usa los mismos archivos, pesos de calibración independientes y referencias solas. En el ensayo especializado, ambas rutas coincidieron en los 48 primeros puestos. El límite experimental de 48/48 al restar el control gemelo, con ruido compartido, fue un diagnóstico privilegiado. Para atribuir un límite a las PMU hace falta separar observabilidad estructural, ruido, error de pronóstico y pérdidas en el cribado. [Ablaciones y controles gemelos](../reproducibility/torque_forecast_blend_20261211/README.md)

Para decidir qué componente mejorar, sea \(G\) «se activó el especialista en la historia ganadora» y \(C\) «acertó todo el episodio». Como el método sólo cambia la fuente en \(G\), la mejora en exactitud satisface

$$
\Pr(C_{\rm integrado})-\Pr(C_{\rm V2})
=\Pr(G)\left[\Pr(C_{\rm integrado}\mid G)-\Pr(C_{\rm V2}\mid G)\right]
$$

cuando hay un episodio objetivo por archivo, y ambos lectores entregan la misma salida fuera de \(G\). Su versión por conteos es exacta para el panel de torques objetivo y equivale a los aciertos recuperados menos los aciertos perdidos. Una firma excelente en una ventana dada puede tener poco efecto si apenas se llega a consultar. Al revés, activarla bajo una maniobra distinta puede introducir pérdidas. El mismo registro debe permitir contar ambos mecanismos por separado.

La validación se lee en tres escalas. Primero, verificación algebraica de las actualizaciones y lectura de las celdas. Segundo, medición condicionada de fuente para diagnosticar si confunde la firma, la severidad o la recuperación. Tercero, archivo entero anónimo con controles normales, de maniobra sola y de otra línea, emparejamiento temporal uno a uno y fallos en el denominador. El piloto nuevo ejecuta esta tercera escala y explicita cuándo se activó el especialista. Una validación de operación continua requerirá días independientes, alarmas por hora y latencia causal. Una afirmación de transferencia requerirá excluir maniobras, topologías o plantas enteras durante el ajuste. [Protocolo congelado del piloto](../reproducibility/seven_reclosure_20261211/protocol.json) · [Resultados y decisión](../reproducibility/seven_reclosure_20261211/README.md)
