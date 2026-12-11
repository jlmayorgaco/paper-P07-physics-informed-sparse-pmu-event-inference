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

La admitancia se arma con los sellos de líneas y transformadores y los modos modifican esos sellos. El modelo propio de P07 inicializa el flujo AC. Durante la inferencia elimina la red algebraica mediante un tangente de la carga a potencia constante alrededor del punto inicial. Por tanto, la dinámica es no lineal en estados internos, pero no resuelve el DAE completo de ANDES:

\[
E=|E_0|\odot\exp(\phi+\mathrm i\delta),\quad
V=T_c[\Re E;\Im E]+v_c,\quad
I_g=(E-V_g)\oslash Z_g,\quad P_e=\Re(E\odot\overline I_g).
\]

La ecuación swing usa torque en base del sistema, inercia y amortiguamiento por generador. El paso numérico es punto medio explícito con Jacobiano analítico. La recuperación mecánica añade `basis @ eta` al torque y

\[
\eta_{k+1}=a\eta_k+\nu_k,\quad a=e^{-\Delta t/0.6},\qquad
\operatorname{Cov}(\nu_k)=0.005^2(1-a^2)I_4.
\]

La corrección V2 parte de \(M_g\dot\omega_g=\cdots+\xi_g\). Un ruido uniforme en velocidad significa torque incierto proporcional a \(M_g\), lo que ocultaba pulsos en BUS39. Se fija un mismo ruido de torque independiente por máquina, sin cambiar el torque medio:

\[
\sigma_\tau=3\times10^{-6}\operatorname{median}(M)/\Delta t,
\quad J_\tau=\begin{bmatrix}0\\\operatorname{diag}(1/M)\\0\\0\end{bmatrix},
\quad B_\tau=\Delta t(I+\tfrac12\Delta t J_f)J_\tau\sigma_\tau,
\quad Q_x=Q_{\rm other}+B_\tau B_\tau^\top.
\]

Es la covarianza de la perturbación de torque a primer orden a través del integrador punto medio en el punto nominal. No es una identificación exacta del ruido de planta. Se retira el bloque uniforme anterior de velocidad; se conservan los otros ruidos y el OU. En la reproducción no lineal los incrementos por choque escalan sólo el bloque físico; el barrido afín heredado escala todo su Q como aproximación de cribado.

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

Los fallos nuevos se conservan en denominadores. Primero se sellan observaciones y predicciones, después se puntúan tiempo (tolerancia de ocho reportes), clase y todos los activos del episodio. Los resultados se incorporan al terminar la prueba; este texto no los presume.
