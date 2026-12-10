# Qué puede distinguir una PMU durante el salto y durante la recuperación

P07 observa los fasores de tensión y la corriente de un terminal por instrumento en las barras 2, 5, 6, 10, 19, 22, 29 y 39 de IEEE-39. La pregunta es si una secuencia de reportes distingue dos orígenes físicos cuando la red ya se había perturbado. Hay dos obstáculos diferentes. Dos orígenes pueden producir las mismas mediciones bajo el modelo de salto. También puede haber información en los reportes y que la aproximación dinámica la interprete con signo equivocado. Cada obstáculo admite un experimento diferente.

## 1. Identificar primero lo que distingue el salto

Escribamos Kirchhoff en coordenadas reales. En el intervalo infinitesimal de conmutación, las tensiones internas de las máquinas son continuas. Sea \(K\in\mathbb R^{78\times78}\) el jacobiano de la red con generadores Norton y la tangente de las cargas PQ prefalla. Sea \(E_b\in\mathbb R^{78\times2}\) el selector de una inyección compleja en la barra \(b\), y \(O\) el operador de medición de tensión o tensión y corriente. Una derivación puede reemplazarse por una corriente equivalente compleja incógnita \(a\). Al tomar diferencias,

$$
K\,\Delta v=E_b a,\qquad d=O\Delta v+\epsilon=G_ba+\epsilon,\qquad G_b=OK^{-1}E_b.
$$

El signo de la inyección se absorbe en \(a\). Con \(\Sigma\succ0\), formemos \(u=\Sigma^{-1/2}d\) y \(D_b=\Sigma^{-1/2}G_b\). Al derivar \(\|u-D_ba\|^2/2\) resulta \(D_b^\top D_b\widehat a_b=D_b^\top u\). Si \(D_b=Q_bR_b\) tiene rango dos, el resultado de eliminar la corriente es

$$
\widehat a_b=R_b^{-1}Q_b^\top u,\qquad
2J_b^\star=\|(I-\Pi_b)u\|^2,\qquad \Pi_b=Q_bQ_b^\top .
$$

Si \(\Pi_i=\Pi_j\), las dos celdas dan el mismo error de ajuste **para cualquier salto medido** y para todo ruido realizado. Un ejemplo puede construirse antes de medir: a cada corriente compleja en \(i\) le corresponde una corriente en \(j\) que produce exactamente la misma salida. La igualdad de rangos se conserva ante un cambio invertible de unidades de las salidas. Las distancias entre rangos y la dificultad en presencia de ruido sí dependen de la escala y la covarianza. El lector de dos bordes usa tensión compleja en p.u., escala euclídea y una corriente libre por borde. Su puntaje suma las dos fracciones residuales de energía. Ese puntaje sirve para ordenar modelos y carece de interpretación automática como log-verosimilitud.

**Por qué aparece la igualdad en un ramal.** Partamos las tensiones entre exterior \(o\) e interior oculto \(u\). Si el interior tiene como única frontera la barra \(p\), se puede escribir \(K_{ou}=E_pL\). Eliminando las tensiones interiores mediante el complemento de Schur,

$$
K_{\rm red}=K_{oo}-K_{ou}K_{uu}^{-1}K_{uo},\qquad
\Delta v_o=-K_{\rm red}^{-1}E_p\,[LK_{uu}^{-1}E_b]a .
$$

Si ambas inversiones existen y la transferencia entre las dos coordenadas internas y las dos de frontera tiene rango dos, una fuente en \(b\) y otra en \(p\) tienen la misma imagen para cualquier medición exclusivamente exterior. Una corriente medida en una rama interior, una amplitud definida a priori o una trayectoria posterior con estados de máquina distintos cambian el problema. La reducción de Kron y la localización a partir de inyecciones equivalentes tienen antecedentes explícitos. [Dörfler y Bullo](https://arxiv.org/abs/1102.2950) · [Jamei et al.](https://doi.org/10.1109/JSAC.2019.2951971)

Con los 39 sitios de P07, el cálculo da 29 subespacios a tolerancia \(10^{-10}\). Los ocho grupos de más de un sitio son \(\{2,30\},\{6,31\},\{10,32\},\{19,20,33,34\},\{22,35\},\{23,36\},\{25,37\},\{29,38\}\). Se mantienen al añadir las ocho corrientes de terminal existentes. BUS35 y BUS23 sí pertenecen a grupos diferentes. En fasores relativos al punto de operación, el seno del menor ángulo principal entre esos dos subespacios cambia de 0.0765 con tensiones a 0.1895 al añadir las corrientes. Un ángulo geométrico por sí solo no es una tasa de error. [Comprobación para cada terminal](../../scripts/research_switch_equivalence.py)

## 2. Una simetría rota en la recuperación

En una carga de potencia compleja constante, \(I_L(V)=\overline{S/V}\). Por tanto \(I_L(e^{j\alpha}V)=e^{j\alpha}I_L(V)\). La tangente afín que P07 evalúa en un punto fijo \(V^0\) es

$$
I_{L,\mathrm{fijo}}(V)=2I^0-\frac{\overline S}{(\overline {V^0})^2}\overline V,
\qquad I^0=\overline{S/V^0}.
$$

Situando \(V=e^{j\alpha}V^0\), la aproximación da \(I^0(2-e^{-j\alpha})\). La corriente aproximada menos la exacta vale \(2I^0(1-\cos\alpha)\). **Un giro común crea un error de corriente aun cuando todas las tensiones relativas y las magnitudes físicas se han conservado.** La integración temporal puede transmitirlo a \(P_e=\Re(E\overline I)\), la aceleración y los residuos de los dos sitios.

Sea \(V_h^\mathrm{fijo}(\delta,\xi)\) el solucionador algebraico existente bajo la historia de topología \(h\). Para la red conexa y los ángulos del rotor desenvueltos, con \(c_g=M_g/\sum_r M_r\), proponemos y ejecutamos el cambio

$$
\theta=c^\top(\delta-\delta^0),\qquad
V_h^\star(\delta,\xi)=e^{j\theta}
  V_h^\mathrm{fijo}(\delta-\theta\mathbf1,\xi).
$$

Hay un óptimo explícito en esta elección. El giro \(\theta\) minimiza \(\tfrac12\sum_g M_g(\delta_g-\delta_g^0-\theta)^2\). La derivada se anula si \(\theta=\sum_gM_g(\delta_g-\delta_g^0)/\sum_g M_g\) y la segunda derivada es positiva. Más aún, si se conserva el mapa antiguo sobre la sección \(c^\top(\delta-\delta^0)=0\), la fórmula es su única extensión que respeta la rotación común en estos ángulos desenvueltos. Cada configuración tiene un representante único en esa sección. La rotación de la salida está fijada por la simetría.

La salida se devuelve al marco de las PMU. Para un incremento común \(\alpha\), el argumento interno permanece constante y \(V_h^\star(\delta+\alpha\mathbf1,\xi)=e^{j\alpha}V_h^\star(\delta,\xi)\). La potencia eléctrica permanece invariante. Es una igualdad para todo \(\alpha\) en el mapa corregido. Para islas separadas habría que establecer el marco y la solvencia del balance en cada componente.

La derivada que necesita Kalman también se despeja. Si \(v=V_h^\mathrm{fijo}(\delta-\theta\mathbf1,\xi)\) y \(D_\delta\) es su jacobiano local respecto a los ángulos,

$$
\partial_\delta V_h^\star=e^{j\theta}\{D_\delta+
(jv-D_\delta\mathbf1)c^\top\},\qquad
\partial_\xi V_h^\star=e^{j\theta}D_\xi .
$$

El término añadido al jacobiano angular tiene rango a lo sumo uno y no requiere resolver de nuevo Kirchhoff. Como comprobación algebraica, \((\partial_\delta V_h^\star)\mathbf1=jV_h^\star\) y \((\partial_\delta P_e)\mathbf1=0\). En términos de velocidad relativa de rotor \(w\), la dinámica se separa en \(\dot\theta=120\pi c^\top w\) y \(\dot{\tilde\delta}=120\pi(I-\mathbf1c^\top)w\), con \(\tilde\delta=\delta-\delta^0-\theta\mathbf1\). Una variación de frecuencia coherente sigue siendo observable en las salidas expresadas en el marco de la PMU.

**Cota del error que queda en la carga.** Escribamos por barra \(V=e^{j\theta}V^0(1+u)\). La corriente exacta menos su tangente en el marco giratorio es

$$
I_L-I_{L,\mathrm{gir}}=e^{j\theta}I^0\,\frac{\overline u^2}{1+\overline u},
\qquad
|I_L-I_{L,\mathrm{gir}}|\le |I^0|\frac{\varepsilon^2}{1-\varepsilon}
\quad\text{si } |u|\le\varepsilon<1 .
$$

La cota mide la excursión local después de retirar el giro. Para obtener una cota del error de voltaje a un mismo estado hace falta además controlar la inversa de la matriz de Kirchhoff del modo. Para convertir el resultado en una probabilidad de ubicación harían falta hipótesis adicionales de discrepancia y ruido. Fabozzi y Van Cutsem explican el problema de la referencia angular y el marco de centro de inercia en simulación. El aporte investigado aquí es localizar cómo la tangente fija distorsiona evidencia forense y medir la consecuencia de repararla. [Precedente de referencia angular](https://doi.org/10.1109/TPWRS.2010.2042652) · [Mapa y jacobiano ejecutados](../../models/research_corotating_grid.py)

## 3. De una firma a todas las celdas

Un evento \(a=(i,j,c,\tau,d)\) define activo, clase, inicio y duración. Una historia \(h\) enumera cero, uno o varios eventos. El modo cambia la admitancia en una falla o apertura, la potencia mecánica para torque, la potencia consumida para carga, y el operador de observación para pérdida o sesgo de PMU. El evento mixto tiene una fuente mecánica y una PMU asociada. En recuperación la red vuelve al modo anterior y conserva el estado al despeje. Se mantienen por historia \((w_h,m_h,P_h)\). En el caso general dos historias que activan la misma celda pueden tener memorias diferentes.

Sea \(e_{h,k}\) la innovación de los canales presentes, calculada antes de ajustar el estado al reporte, y \(S_{h,k}\) su covarianza predictiva. El IEKF corrige los 40 estados en un máximo de tres pasos de Gauss–Newton con prior fijo. El mensaje al tensor es

$$
s_{h,k}=-\tfrac12(e_{h,k}^\top S_{h,k}^{-1}e_{h,k}+\log|S_{h,k}|+m_k\log 2\pi),\quad
w_{h,k}=\frac{w^-_{h,k}e^{s_{h,k}}}{\sum_l w^-_{l,k}e^{s_{l,k}}},
\quad T_{ijc,k}=\sum_{h:(i,j,c)\in h}w_{h,k}.
$$

Se suma de igual forma por número de episodios para obtener \(P(N=n\mid y_{1:k})\). Para decidir si se entrega una o varias barras, importa la masa de las historias comparadas, su calibración y las alternativas excluidas por el cribado. La cota de masa omitida del catálogo de P07 y la frecuencia real de error de una celda son magnitudes distintas. Para un registro completo se examinan ambos extremos y la recuperación. En línea se trabaja solamente con la información disponible al instante. Un inicio definido por el mayor salto de todo el archivo requiere un detector causal diferente. [Lector forense anterior](../forensic_sweep/README.md) · [Cota de poda y su alcance](../fault_site_certificate/README.md) · [Bell y Cathey](https://doi.org/10.1109/9.250476)

El cribado por subespacio y la corrección dinámica usan parte de los mismos fasores. Una implementación puede seleccionar hipótesis con el salto y volver a puntuarlas con una sola pasada predictiva por los datos. Si se pretende sumar dos log-verosimilitudes debe usarse la factorización \(p(y_A,y_R\mid h)=p(y_A\mid h)p(y_R\mid y_A,h)\), con \(A\) la fase activa y \(R\) la recuperación. Una segunda puntuación independiente del mismo salto contaría dos veces su evidencia.

## 4. Qué se podría garantizar al publicar una ubicación

Si hay un solo origen, disponemos de probabilidades de todos los sitios y el usuario fija un costo \(c_m\) por omitir la verdad y \(c_s\) por cada sitio publicado, la pérdida media de una lista \(C\) es \(c_m(1-\sum_{b\in C}\pi_b)+c_s|C|\). Añadir \(b\) reduce el riesgo si \(\pi_b>c_s/c_m\). Éste es un óptimo de decisión para esa pérdida. Otra especificación, exigir masa de modelo mínima \(1-\alpha\) y minimizar tamaño, admite una solución por orden decreciente de \(\pi_b\). Ambas requieren saber qué masa se dejó fuera del catálogo. Dan respuestas diferentes bajo objetivos diferentes.

Una regla candidata para una cohorte futura consiste en congelar el buscador completo y usar calibración independiente por bloque. Para una falla única, \(L_{b,k}\) es el puntaje congelado de la barra \(b\) al instante \(k\). Sea \(A_i=\max_k(\max_bL_{b,k}-L_{b_i^\star,k})\) en el bloque de calibración \(i\). Si el estudio incluye varias condiciones emparejadas, el máximo del bloque incluye las condiciones objetivo. Una verdad cribada debe recibir un puntaje de exclusión infinito. Para \(n\) bloques intercambiables se toma el estadístico de orden \(q\) de rango \(\lceil(n+1)(1-\alpha)\rceil\), con el convenio \(+\infty\) cuando el rango excede \(n\).

$$
\mathcal C_k=\{b:\max_jL_{j,k}-L_{b,k}\le q\},\qquad
\Pr\big[b^\star\in\mathcal C_k\text{ en todos los tiempos evaluados}\big]\ge1-\alpha.
$$

El argumento es el rango del bloque nuevo frente a los \(n\) calibradores. Si se calibra por tipo de contingencia hacen falta bloques independientes suficientes por tipo. La garantía es marginal sobre bloques intercambiables. Puede devolver las 39 barras, en cuyo caso la cobertura tiene escasa utilidad. Hay que publicar tamaño de conjunto, error entre las decisiones únicas y tasa de ubicación única junto con cobertura. Esta regla es una **propuesta de prueba futura**. La masa gaussiana de 0.90 dentro de un grupo preseleccionado no implementa la garantía descrita aquí. [Precedente de cobertura simultánea mediante conformal](https://arxiv.org/abs/2106.01792)

## 5. Cómo aprender una discrepancia en el grafo sin enseñar cada barra

Supongamos que hay ejemplos etiquetados en las barras \(A\) y que se quiere clasificar también una falla en una barra \(b\in U\) sin ejemplos propios. Para cada barra, el modelo eléctrico produce una firma de 32 canales durante falla y recuperación, resumida exactamente igual que los reportes. Sea \(s_b\) la firma física y \(r_b=z_b^{\rm ref}-s_b\) la discrepancia medida donde hay una referencia independiente. Definimos \(w_{ij}=(|Y_{ij}|+|Y_{ji}|)/2\) para barras conectadas y \(L=\mathrm{diag}(W\mathbf1)-W\). Para fijar qué predice el modelo antes de ver la prueba, elegimos la extensión de menor variación entre vecinos eléctricos.

$$
\mathcal E(r_U)=\tfrac12\sum_{\{i,j\}}w_{ij}\|r_i-r_j\|^2,\qquad
\nabla_{r_U}\mathcal E=L_{UU}r_U+L_{UA}r_A=0,\qquad
\widehat z_U=s_U-L_{UU}^{-1}L_{UA}r_A .
$$

Si cada componente del grafo contiene una barra de referencia, \(L_{UU}\) es definida positiva y el mínimo es único. La propiedad garantizada es minimizar la energía de interpolación. Que la discrepancia real varíe suavemente con el grafo es una hipótesis empírica, especialmente delicada en un terminal de transformador o generador. Para aislar esa hipótesis se comparan la física sola, la interpolación de las firmas completas y la extensión de la discrepancia. Usan los mismos ocho medidores, cuatro canales por instrumento, reloj detectado, escala, duración y regla de distancia. El contraste adicional congela las 20 barras impares como únicas anclas y reserva las 19 pares de la red para medir transferencia a sitios sin referencia. [Protocolo suplementario](../recovery_site_atlas_20261210/transfer_protocol.json)

**Una cota que explica cuándo falla el traslado.** Sea \(d\) el error verdadero de las firmas físicas en el régimen de prueba. En el conjunto de referencia sólo observamos \(r_A=d_A+\nu_A\). El término \(\nu_A\) incluye la incertidumbre instrumental y cualquier desplazamiento de régimen de las referencias. Sea \(H=-L_{UU}^{-1}L_{UA}\). Sumando y restando \(L_{UU}d_U\) obtenemos la identidad y su cota

$$
\widehat d_U-d_U=H\nu_A-L_{UU}^{-1}(Ld)_U,\qquad
\|\widehat d_U-d_U\|_F\le
\|H\|_2\|\nu_A\|_F+\frac{\|(Ld)_U\|_F}{\lambda_{\min}(L_{UU})}.
$$

El primer término mide la propagación del error de los ejemplos conocidos. El segundo mide la curvatura espacial del error físico y crece si las barras desconocidas están débilmente ancladas. La condición numérica de \(L_{UU}\) en la división usada fue 26.96 y el residuo relativo de las ecuaciones armónicas de los coeficientes guardados fue \(2.42\times10^{-17}\). Resolver esas ecuaciones con precisión no garantiza que \((Ld)_U\) sea pequeño en un régimen nuevo. La extensión armónica sobre grafos tiene un antecedente directo. [Zhu, Ghahramani y Lafferty](https://cdn.aaai.org/ICML/2003/ICML03-118.pdf)

**Del error de firma a una decisión de activo.** Utilicemos la misma norma que el clasificador, dividiendo cada bloque de fase por la raíz de su número de coordenadas. Si \(z=\mu_b+\epsilon\), \(\|\epsilon\|\le r_\epsilon\) y \(\|\hat\mu_b-\mu_b\|\le r_b\), la barra verdadera pertenece a \(C(z)=\{j:\|z-\hat\mu_j\|\le r_\epsilon+r_j\}\). Además, el centro más próximo identifica a \(b\) siempre que \(\min_{j\ne b}\|\hat\mu_j-\hat\mu_b\|>2(r_\epsilon+r_b)\). Ambas afirmaciones se siguen de la desigualdad triangular. Las tres magnitudes que hay que calibrar o acotar independientemente son el ruido, el error residual en sitios sin datos y la separación al rival. Con sólo la distancia al segundo clasificado no se obtiene una probabilidad de acierto.

## 6. Una extensión falsable para impedancia y duración desconocidas

La falla observada al variar la impedancia sugiere estimar la discrepancia en pares ((b,q)), donde (b) es la barra y (q) una condición física de una grilla predefinida de resistencia, reactancia y duración. Sea (L_E) el laplaciano eléctrico anterior y (L_q) el laplaciano de vecindad de la grilla de condiciones, con sus ejes escalados usando sólo desarrollo. Para (lambda>0), el laplaciano del grafo producto es

$$
mathcal L=L_Eotimes I_q+lambda I_{39}otimes L_q,qquad
widehat d_{mathcal U}
=-mathcal L_{mathcal Umathcal U}^{-1}mathcal L_{mathcal Umathcal A}d_{mathcal A}.
$$

La derivada es la de la sección 5 en el grafo producto. Ahora (mathcal A) contiene pares barra–condición con una firma medida y (mathcal U) los demás. La cantidad de anclas, los ejes, los pesos y (lambda) deben fijarse en un diseño independiente con referencias en varias severidades. Una referencia nominal por barra no observa cómo cambia su discrepancia con la severidad. Esta extensión supone suavidad en los dos ejes, que un cambio de duración o un cambio de régimen podría romper. Los valores 33/38 y 8/16 corresponden al método nominal y son los comparadores para este ensayo propuesto.

Si se aprende por separado la distribución multivariante del error del resumen (z), una hipótesis de sitio tiene verosimilitud (p(zmid b)=sum_q p(qmid b)p(zmid b,q)), usando una distribución de severidad fijada en desarrollo. Para una pregunta minimax se puede trabajar con la unión de los conjuntos compatibles sobre (q), aceptando que puede crecer la ambigüedad. En ambos casos, las mediciones usadas para construir (z) entran una sola vez. El nuevo resultado exigible es mejorar la cobertura y el tamaño de la lista a la vez en sitios y condiciones reservados, frente a los mismos lectores congelados.
