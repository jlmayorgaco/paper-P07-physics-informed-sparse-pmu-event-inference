# P07: sucesor congelado para las siete clases

Pregunta: ¿corregir la covarianza mecánica y conservar propuestas completas por generador mejora el diagnóstico conjunto con las mismas ocho corrientes de datos? Se preserva la prueba V1, incluidos sus errores. Los registros V1 examinados después de puntuar son desarrollo para V2. La prueba nueva usa otra semilla y queda fijada antes de generar observaciones.

## Entradas, estados y salidas

Se usan los ocho sitios `{2,5,6,10,19,22,29,39}` y el operador de terminales de P07. Cada reporte contiene ocho vectores de cuatro canales más disponibilidad: magnitud logarítmica relativa de tensión, ángulo de tensión en radianes, magnitud de corriente en amperios y ángulo relativo de corriente en grados. El operador respeta los terminales y las unidades del archivo de red. Estos archivos no contienen mediciones abc independientes ni canales medidos de frecuencia/ROCOF. No se atribuyen esos canales a esta prueba.

El estado condicionado a una historia de eventos es

\[
z_k=(\delta_{1:10},\omega_{1:10},p_{m,1:10},\phi_{1:10},\eta_{1:4})_k\in\mathbb R^{44}.
\]

Los últimos cuatro estados son torque estocástico en una base espectral del grafo de generadores. Las salidas incluyen episodios con inicio, clase y activo; tensor disperso `i,j,clase`; tensor mixto `generador,PMU`; pesos de conteo y ledger de historias. La diagonal representa activos de barra y las celdas fuera de diagonal representan líneas existentes. El mixto necesita un segundo índice de PMU y no puede representarse sin pérdida usando sólo la diagonal.

Clases registradas: 1 falla shunt; 2 apertura temporal de línea; 3 pulso de torque; 4 pulso de carga; 5 pérdida de PMU; 6 torque más pérdida próxima de PMU; 7 sesgo de magnitud de PMU. Cinco y siete son integridad de medición, seis es composición. No son siete mecanismos físicos independientes.

## Ecuaciones implementadas y alcance del óptimo

La admitancia se arma con los sellos de líneas y transformadores y los modos modifican esos sellos. Si \(A_e\) inserta los dos terminales de la rama \(e\), \(Y_c=\sum_e A_eY_{e,c}A_e^\top+Y_{\rm shunt,c}\). Antes de reducir, Kirchhoff y la potencia compleja satisfacen

\[
Y_cV+\overline{S_L\oslash V}=\Pi_gI_g,\qquad
S_G-S_L=V\odot\overline{Y_cV}.
\]

La segunda igualdad representa el balance nodal, con las inyecciones de generador por barra; los generadores internos se conectan mediante \(I_g=(E-V_g)\oslash Z_g\). El modelo propio de P07 inicializa el flujo AC. Durante la inferencia elimina la red algebraica mediante un tangente de la carga a potencia constante alrededor del punto inicial, expresado en una referencia angular móvil. Por tanto, la dinámica es no lineal en estados internos, pero no resuelve el DAE completo de ANDES:

\[
E=|E_0|\odot\exp(\phi+\mathrm i\delta),\quad
\alpha={M^\top(\delta-\delta_0)\over\mathbf1^\top M},\quad
E_\ell=e^{-\mathrm i\alpha}E,\quad
V=e^{\mathrm i\alpha}\big(T_c[\Re E_\ell;\Im E_\ell]+v_c\big),\quad
I_g=(E-V_g)\oslash Z_g,\quad P_e=\Re(E\odot\overline I_g).
\]

El bloque \(T_c\) es real por bloques, construido al resolver el tangente de Kirchhoff con el sello del modo \(c\). No es un filtro arbitrario sobre un grafo sin parámetros eléctricos. La ecuación swing usa torque en base del sistema, inercia y amortiguamiento por generador:

\[
\dot\delta=120\pi\omega,\quad
\dot\omega=(P_{e0}+p_m+\tau_c+B_\eta\eta-P_e-D\odot\omega)\oslash M,
\quad\dot p_m=(-p_m-R_g\odot\omega)\oslash T_g,\quad
\dot\phi=-\phi/0.8.
\]

Aquí \(R_g\) es el vector `droop` del código, que incluye la conversión de base y la inversa del estatismo. La variable `p_m` es desviación respecto al punto inicial. La aproximación de flujo interno \(\phi\) es una relajación reducida; no sustituye todas las ecuaciones subtransitorias de GENROU. El paso numérico es punto medio explícito con Jacobiano analítico. La recuperación mecánica añade `basis @ eta` al torque y

\[
\eta_{k+1}=a\eta_k+\nu_k,\quad a=e^{-\Delta t/0.6},\qquad
\operatorname{Cov}(\nu_k)=0.005^2(1-a^2)I_4.
\]

El operador de medición usa \(I_{\rm term}=D_cV\), los voltajes en las barras PMU, sus referencias nominales y los offsets de corriente del caso. Apertura de una línea instrumentada modifica también \(D_c\). El sesgo de PMU añade sus dos desplazamientos de magnitud; la máscara de disponibilidad selecciona las filas observadas de \(h_c\) y su Jacobiano.

Para cada historia, la actualización IEKF mantiene un prior fijo \((m^-,P^-)\) durante hasta tres iteraciones. Con \(H_i=\partial h_c/\partial z\vert_{z_i}\) y sólo las filas disponibles:

\[
S_i=H_iP^-H_i^\top+R,\quad K_i=P^-H_i^\top S_i^{-1},\qquad
z_{i+1}=m^-+K_i\{y-h_c(z_i)+H_i(z_i-m^-)\}.
\]

Es el óptimo del subproblema cuadrático de esa linealización. La covarianza se actualiza por Joseph y después se predice con el paso dinámico \(F_c\) y su Jacobiano \(A_c\): \(m^-_{k+1}=F_c(z_k^+)\), \(P^-_{k+1}=A_cP_k^+A_c^\top+Q_k\). El likelihood aproximado usa la innovación y covarianza de la primera iteración de cada reporte, como en el lector heredado. No se cuenta ese reporte tres veces. Los 44 estados, su covarianza, el score acumulado y la historia condicionante son el estado de cada rama de replay; el barrido forense también conserva arreglos por tiempo para calcular las propuestas. No se demuestra que ésta sea una memoria mínima exacta del posterior no lineal.

La corrección V2 parte de \(M_g\dot\omega_g=\cdots+\xi_g\). Un ruido uniforme en velocidad significa torque incierto proporcional a \(M_g\), lo que ocultaba pulsos en BUS39. Se fija un mismo ruido de torque independiente por máquina, sin cambiar el torque medio:

\[
\sigma_\tau=3\times10^{-6}\operatorname{median}(M)/\Delta t,
\quad J_\tau=\begin{bmatrix}0\\\operatorname{diag}(1/M)\\0\\0\end{bmatrix},
\quad B_\tau=\Delta t(I+\tfrac12\Delta t J_f)J_\tau\sigma_\tau,
\quad Q_x=Q_{\rm other}+B_\tau B_\tau^\top.
\]

Es la covarianza de una perturbación de torque independiente entre intervalos y constante dentro de cada intervalo, a primer orden a través del integrador punto medio en el punto nominal. No es la discretización exacta de ruido blanco continuo ni una identificación exacta del ruido de planta. Se retira el bloque uniforme anterior de velocidad; se conservan los otros ruidos y el OU. Precisión de implementación del 11 de diciembre de 2026. La propagación del prefijo normal escala por choque sólo el bloque físico de \(Q\). El barrido afín y la reproducción conmutada desde el primer inicio escalan todo \(Q\), incluido el bloque OU. Esta asimetría se conservó al reproducir los scores nominales de los doce episodios con torque. [Código del prefijo](../../models/seven_recovery.py) · [Código de la reproducción](../../models/forensic_sweep.py) · [Comprobación de los scores](../torque_source_mixture_20261211/README.md)

Para una historia afín fija, las innovaciones y firmas blanqueadas producen \(u=S^\top\Sigma^{-1}r\) y \(G=S^\top\Sigma^{-1}S\). Con amplitudes independientes \(a\sim N(1,\frac14 I)\) truncadas a positivas:

\[
J(a)=\tfrac12 a^\top G a-u^\top a+2\|a-\mathbf1\|^2,
\quad \nabla J=(G+4I)a-u-4\mathbf1,
\quad H=G+4I,\quad m=H^{-1}(u+4\mathbf1).
\]

El `m` guardado es el centro gaussiano sin truncar, no la media ni el MAP positivo cuando el óptimo toca la frontera. El cribado integra la amplitud positiva en lugar de sustituir `m` en el likelihood. Completando cuadrados:

\[
\log\mathrm{BF}= -2n+\tfrac12(u+4\mathbf1)^\top H^{-1}(u+4\mathbf1)
+\tfrac n2\log4-\tfrac12\log|H|
+\log\Pr\{N(m,H^{-1})>0\}-n\log\Phi(2).
\]

Esta integral es exacta para la historia y el modelo gaussianos fijos; en dimensión dos usa integración numérica. Las recursiones de innovaciones conservan el estado/covarianza del filtro; los barridos adjuntos acumulan `u` y `G` sin tratar reportes correlacionados como independientes. El estado físico y la historia son distintos: una historia fija selecciona el modo/topología y el filtro mantiene 44 estados condicionados a ella.

Los candidatos retenidos se reproducen con el modelo no lineal conmutado y el IEKF de P07. El score final es

\[
\ell_h-\ell_0-|h|\log(TK),\qquad
w_h=\operatorname{softmax}_h(\ell_h-\ell_0-|h|\log(TK)),\qquad
\mathcal T_{ijc}=\sum_h w_h\mathbf1\{(i,j,c)\in\operatorname{calls}(h)\}.
\]

El replay final usa amplitud nominal y actualización IEKF, no la evidencia marginal no lineal exacta. La localización de falla es la proyección nativa por fases previamente calibrada. Línea y carga usan sus firmas condicionales. Torque/mixto conservan la fuente ganadora del modelo dinámico y registran el desacuerdo de firmas sin reemplazarla. El tensor resulta de esa regla condicional y sus pesos no están calibrados como probabilidades de planta.

No se afirma óptimo global ni cota certificada de error de poda. El cribado usa ventanas completas, tres líderes por familia, dos picos por generador, barrido de segundo evento, retención diversa por familia/generador y máximo dos pulsos separados por 100 reportes. Puede excluir la historia correcta. El IEKF también es una aproximación local. La garantía exacta de la integral gaussiana no elimina esas limitaciones.

## Congelación y prueba

`protocol.json` fija fuentes, bancos, parámetros, criterio temporal y las 28 programaciones nuevas: cuatro bloques de semillas y siete familias por bloque, 44 episodios. Se comparan el lector original, V1 y V2 sobre exactamente los mismos reportes. Los sitios de torque por bloque son 35,39,32,38 para repetir los mecanismos de desarrollo con clocks, dosis y realizaciones nuevas. Se cruzan ruido de medición 0/0.001 e inercia nominal/1.2. Es una prueba focalizada de transferencia, no un ensayo con sitios excluidos del entrenamiento ni evidencia de operación continua.

Las 71 referencias válidas de pulsos finitos de V1 se conservan, con todos los fallos de generación previos. El predictor utiliza sus coeficientes y las ecuaciones propias; prohíbe importar ANDES durante la inferencia. El calibrador híbrido sí utiliza respuestas de ANDES previamente archivadas. No es un método independiente de simulación en su entrenamiento.

Los fallos nuevos se conservan en denominadores. Primero se sellan observaciones y predicciones, después se puntúan tiempo (tolerancia de ocho reportes), clase y todos los activos del episodio.

## Resultado ejecutado

El código y el protocolo se publicaron en `b41f58a`, las observaciones y el fallo nativo en `6ead80e`, y las predicciones ciegas en `55a8783`, antes de puntuar. El [informe generado desde los artefactos](report.md) contiene los resultados conjuntos, por clase y por bloque, los errores y los conjuntos de ubicación de falla. No se modificaron los parámetros después de generar esta prueba.

La auditoría `python scripts/verify_seven_successor.py` pasó: identidades nuevas, hashes de fuentes y bancos, los tres lectores, reconstrucción de todos los tensores/conteos, soporte completo de candidatos V2, conservación de la fuente dinámica, matching conjunto y una reproducción independiente de la historia ganadora con torque y la covarianza corregida. Las trece pruebas algebraicas y de regresión pasaron antes de congelar.

V2 mejoró los aciertos completos frente a V1 en dos bloques, los mantuvo en uno y empeoró en uno. Los tres errores de ubicación restantes son BUS35 como BUS36, dentro de un mismo bloque. La fuente de torque todavía no queda resuelta en todos los casos. Las 22 historias alternativas rechazadas numéricamente se preservan en las predicciones. Este resultado no establece óptimo global, poda certificada ni probabilidades de planta calibradas.
