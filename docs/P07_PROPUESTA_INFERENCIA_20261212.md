# Cuándo se puede localizar un segundo evento con ocho flujos PMU

Revisión de P07, 12 de diciembre de 2026. Pregunta central para el artículo sucesor: ¿cuándo permiten los fasores atribuir una innovación a un activo, aun si varias historias de recuperación explican el pasado y cambia el conjunto de PMU disponibles?

**Tesis que merece una prueba.** Una estimación de la recuperación es útil para localizar en la medida en que conserve la diferencia observable entre las intervenciones rivales. La probabilidad de una barra debe acumular la evidencia de todas las historias que la incluyen. Una decisión de barra única debe resistir tanto los cambios plausibles de recuperación como el error de búsqueda. Podemos medir por separado esos tres efectos.

## 1. Qué respalda el proyecto

| Evidencia | Qué demuestra | Qué limita la interpretación |
|---|---|---|
| [Panel causal del artículo](../tables/generated/primary_class_audit.tex) | 441 detecciones, 424 clases y 413 diagnósticos completos sobre 510 eventos. 236/240 fallas y aperturas exactas. | 100 extras, 57/120 torques exactos, 40/90 torques tras despeje. El reloj incluye cola y cómputo hasta 1,5 s. |
| [Comparadores con entrenamiento ampliado](../sections/revision_validation.tex) | En desarrollo, el observador obtuvo 99/121 diagnósticos exactos y 21 extras con reloj de entrega. ExtraTrees obtuvo 94 y uno. | Las comparaciones primarias de aprendizaje usaron pocos ejemplos y otros umbrales. Falta una prueba común con igual presupuesto de alarmas. |
| [Barrido forense](../sections/forensic_sweep.tex) | Sobre 56 episodios, dos anclas y recuperación incierta recuperaron 40 completos. El barrido de todos los tiempos produjo 36 y ocho extras. | Incluir la verdad entre las propuestas es diferente de colocarla primera. |
| [V2 en archivo completo](../reproducibility/seven_successor_20261210/report.md) | 39/44 completos, 42/44 en tiempo y clase, cero extras. | Cuatro bloques. Un archivo de ANDES falló. Se rechazaron 22 historias numéricamente. |
| [Integración de siete clases](../reproducibility/seven_reclosure_20261211/README.md) | 46/48 completos frente a 43/48 de V2 en 32 archivos nuevos. El especialista consultó ocho torques y publicó cinco únicas correctas. | Cuatro bloques. Empate de la recuperación empírica e híbrida. El especialista requiere una maniobra y dos generadores concretos. |
| [Línea excluida 26–29](../reproducibility/torque_continuation_holdout_20261211/README.md) | El ajuste por error posterior al prefijo dio 62 únicas correctas con física frente a 94 con referencias reajustadas, en 192 vistas con torque. | Son 48 bloques. Al faltar PMU29 la decisión binaria descartó las 48 maniobras solas. Un gemelo que comparte ruido alcanzó 95/96 primeros puestos por vista. Es información privilegiada. |

El [registro de 24 líneas](REGISTRO_DE_IDEAS_P07.md) se puede conservar en cinco familias. Las asignaría a una sola cadena de cálculo.

| Familia | Componente del estimador | Control de calidad |
|---|---|---|
| Red y recuperación | Flujo AC, ecuaciones de máquina y gobierno, cambio de admitancia y de terminal. Un estado por historia. | Residuo de Kirchhoff, estabilidad del integrador y predicción tras despeje. |
| Firmas y aprendizaje | Derivar la respuesta en los terminales. Estimar error y covarianza de la continuación en registros independientes. | Excluir activos y líneas completos. Comparar referencia, física y discrepancia. |
| Búsqueda de historias | Barrido temporal, filtro por historia, suavizado retrospectivo y evidencia integrada. | Registrar la verdad perdida por cribado, por error numérico y por ordenación. |
| Integridad y composición | Modelar disponibilidad y sesgo con las intervenciones eléctricas. | Identificar ambos activos si se pierde una PMU durante el torque. |
| Tensor y decisión | Marginalizar tiempos, severidad, estado e historias compatibles. Emitir silencio, una fuente o un conjunto. | Medir falsas alarmas, cobertura, tamaño, rendimiento de únicas y errores entre únicas. |

## 2. Qué existe en la literatura

| Antecedente verificado | Objeto inferido | Comparación pertinente |
|---|---|---|
| [Willsky y Jones, 1976](https://willsky.lids.mit.edu/publ_pdfs/14_pub_IEEE.pdf) | Saltos de tiempo y amplitud desconocidos mediante innovaciones y razón de verosimilitudes en sistemas lineales. | Control GLR con los mismos candidatos y el mismo reloj. |
| [Li y Wang, 2019](https://sites.ecse.rpi.edu/~wang/pub/TPWRS19_2.pdf) | Sucesos sucesivos con respuestas superpuestas, descomposición modal y CNN en IEEE-68. | Contrastar predicción y sustracción del evento anterior con integración de continuaciones. |
| [Yang, Chen y Zhai](https://arxiv.org/pdf/2107.06754) | Detección dinámica de apertura bajo observación parcial, filtro de partículas en IEEE-39 con diez PMU. | Justifica separar la incertidumbre del estado de la incertidumbre de fuente. |
| [Chevalier y coautores](https://arxiv.org/abs/1807.02449) | Fuentes de oscilación forzada bajo incertidumbre de parámetros. Casos de 4 y 179 barras. | El pulso mecánico finito y su recuperación tienen un horizonte y una firma específicos. |
| [Yuan, Wang y Wang](https://arxiv.org/abs/2010.01616) | Clasificación de ventanas mediante relaciones aprendidas entre PMU. | Una GNN comparable debe recibir las mismas máscaras y producir tiempo, clase y activos. |
| [Localización mediante GNN con cobertura parcial](https://doi.org/10.1111/sjos.12763) y [localización por grupos de líneas](https://arxiv.org/abs/2204.05690) | Inferencia de fallas con observación parcial y resolución espacial condicionada a las mediciones. | Puntuar tamaño y frecuencia de los conjuntos además de la barra mejor clasificada. |
| [Categorización multietiqueta en Brasil, 2025](https://www.sciencedirect.com/science/article/pii/S0142061525005848) | Clasificación de eventos superpuestos en registros reales, con 11 205 eventos y seis meses de evaluación en línea según el resumen. | Restringe las afirmaciones de novedad sobre clasificación simultánea y operatividad. |
| [Alsing y Wandelt](https://arxiv.org/abs/1903.01473) | Compresión estadística que atenúa parámetros de perturbación. | Impide presentar la eliminación de variables auxiliares o el complemento de Schur como invención. |

La contribución candidata es determinar **qué perturbaciones del fondo pueden invertir una decisión sobre una fuente eléctrica**, para la máscara y los terminales realmente observados, y comprobar si el estimador predice ese fallo en otras líneas. La revisión dirigida identifica antecedentes próximos. La prioridad bibliográfica de esa formulación sigue abierta.

## 3. El tensor interviene en la dinámica

El registro tiene 30 reportes/s en las barras \(2,5,6,10,19,22,29,39\). Cada flujo aporta log-magnitud relativa y ángulo de tensión, magnitud y ángulo de corriente de un terminal, y disponibilidad. El operador de corriente incluye polaridad, ganancia, unidades y corrección angular. Las tensiones 2 y 10 se emparejan con corrientes tomadas en 3 y 11. La corriente de PMU29 corresponde a 28–29. La inferencia física principal omite el ángulo de corriente 39. El ensayo de torque posterior usa los cuatro campos por instrumento. El efecto de esa diferencia exige una ablación. Frecuencia y ROCOF derivados del mismo ángulo deben compartir la covarianza con el fasor. [Mapa](../tables/generated/main_terminal_map.tex) · [Datos y reglas](../sections/narrative_problem.tex)

En cada historia \(h\), el tensor binario \(Z^h_{ijck}\) indica una intervención activa en la muestra \(k\). En la diagonal se activan la falla en derivación (1), torque (3), carga (4), pérdida (5) o sesgo (7). Una apertura (2) ocupa sólo \(i<j\) sobre una rama real. La asociación (6) enlaza el generador que recibe el pulso y el instrumento que deja de reportar en una tabla \(G_{bpk}\) de generador y PMU. El generador sigue conectado. El estado normal tiene todas las intervenciones apagadas. La secuencia de nacimientos y despejes da el conteo, distinto del número de muestras activas. La clase desconocida de la figura se mantiene fuera de la evaluación de siete clases.

Para \(A_e=[e_i,e_j]\), relación compleja de transformación \(a_e\), admitancia serie \(y_e\) y derivaciones \(y_i^s,y_j^s\), la red de la historia se ensambla con

$$
Y_e=\begin{bmatrix}
(y_e+y_i^s)/|a_e|^2 & -y_e/\bar a_e\\
-y_e/a_e & y_e+y_j^s
\end{bmatrix},\qquad
Y^h_k=Y_{\rm sh}+\sum_e(1-Z^h_{ij2k})A_eY_eA_e^\top
+\sum_b Z^h_{bb1k}\frac{e_be_b^\top}{R_b+jX_b}.
$$

El sello complejo conserva transformadores y derivaciones. Al abrir una rama también cambia la fila del operador de corriente \(D^h_k\). El balance de Kirchhoff, la carga PQ y el equivalente de las máquinas en la base común son

$$
0=g_h=Y^h_kV+\overline{(S_L+\Delta S^h_L)/V}-J I_g,\quad
I_g=(E-J^\top V)\oslash z_g,\qquad I_{\rm term}=D^h_kV .
$$

Las divisiones son por componente. \(J\) inserta los diez generadores, \(\Delta S^h_{L,b}=Z^h_{bb4k}\alpha_b S_{L,b}\). Se inicializa \(V_0\) con flujo AC y referencia angular fija. La versión reducida tiene \(x=(\delta,\omega,p_m,\xi)\), \(E=|E_0|\odot\exp(\xi+j\delta)\) y

$$
\dot\delta=120\pi\omega,\quad
M\dot\omega=P_{e0}+p_m+\tau_h-\Re(E\odot\bar I_g)-D\omega+B_\eta\eta,\quad
T_g\dot p_m=-p_m-K_g\omega,\quad \dot\xi=-\xi/0.8 .
$$

Aquí \(\tau_{h,g}=a_gZ^h_{b_g b_g 3 k}\). Al conmutar se conserva \(x\), se resuelve \(g_{h^+}=0\) y se respeta el reloj del exportador de tensión y corriente. El lector reducido de P07 aproxima la carga PQ por su tangente, mientras que las ecuaciones anteriores definen el modelo objetivo. Los campos recibidos se escriben \(y_k=M_k[\psi(V,D_k^h V)+b^h_k]+\epsilon_k\). \(M_k\) selecciona filas observadas, \(b^h_k\) altera canales presentes. La probabilidad de la máscara contribuye una vez cuando se infiere integridad. Una ausencia previa a la adquisición no identifica el instante de una pérdida. [Modelo de red](../models/iekf_grid.py) · [Marco de referencia](../models/research_corotating_grid.py)

En coordenadas reales, si \(g_V\) es localmente invertible, se elimina \(\Delta V\) y se obtiene \(A_h=f_x-f_Vg_V^{-1}g_x\), \(H_h=\psi_x-\psi_Vg_V^{-1}g_x\). Para una entrada \(u\), \(B_h=f_u-f_Vg_V^{-1}g_u\). La expansión de primer orden retiene el coseno y seno de los ángulos mediante sus derivadas. En intervalos de modo fijo, la exponencial aumentada da

$$
\exp\left(\Delta t\begin{bmatrix}A_h&B_h\\0&0\end{bmatrix}\right)
=\begin{bmatrix}F_h&\Gamma_h\\0&I\end{bmatrix}.
$$

Esta transición es exacta para la linealización congelada con entrada constante. La firma incremental se propaga mediante \(J_{k+1}^u=F_hJ_k^u+\Gamma_h\mathbf1_{\rm activo}\) y \(s_k=M_k(H_hJ_k^u+\psi_{u,\rm red}\mathbf1_{\rm activo})\). Para una apertura completa o una falla severa se vuelve a resolver la topología candidata. En trayectos no lineales hace falta controlar el error de integración.

**Verificación numérica.** En el equilibrio nominal del modelo reducido, los diez pares oscilatorios tienen parte real negativa. El punto medio explícito a 30 Hz propaga un polo \(\lambda\) por el factor \(1+\lambda\Delta t+(\lambda\Delta t)^2/2\). Ocho de los diez pares adquieren módulo superior a uno. La tasa efectiva más alta es \(+0.0951\,\mathrm{s}^{-1}\), frente a \(-0.00277\,\mathrm{s}^{-1}\) para ese polo continuo. Esta auditoría se refiere al Jacobiano local de P07. La comparación de bases temporales en [el archivo de desarrollo](../reproducibility/modal_replay/comparison.json) muestra que corregir los polos por sí solo deja errores de diagnóstico importantes.

## 4. De los datos a la evidencia y su actualización

### 4.1 Una corrección que sí se ejecutó

El ensayo nuevo resuelve la consulta de un torque de fuente 35 o 36, o su ausencia, en una ventana que sigue a una posible reconexión. Se usa el banco de pulsos empírico ya congelado. Para cada instante, \(O_k\) contiene las coordenadas reportadas en dos muestras consecutivas. Tras el escalado y la diferencia \(A x_k=x_k-0.65x_{k-1}\), \(W=(R_{O_kO_k})^{-1}\). Una rotación común en tensión y corriente aporta un vector \(q\) con unidades coherentes. Eliminar su coeficiente por mínimos cuadrados da \(W^\perp=W-Wq(q^\top Wq)^{-1}q^\top W\). Tomamos \(L_k^\top L_k=W^\perp\) sobre el espacio observable. Así las muestras ausentes se eliminan y cada contraste se ajusta a la máscara.

Se comparan dos continuaciones \(c\). Una usa fondo cero en coordenadas centradas, la otra ajusta ocho modos empíricos de recuperación al prefijo después del salto inferido. Al ajustar las direcciones del error, cada línea histórica se deja fuera de la construcción de su pronóstico. Las 54 columnas de \(B\) son errores de predicción posteriores al prefijo de controles sin torque, divididos por \(\sqrt{54}\) y transformados a las coordenadas observadas. \(BB^\top\) aproxima un segundo momento, sin restar su media muestral. Se añade a la covarianza de base y puede volver a contabilizar parte del ruido instrumental. Conviene comparar una estimación de discrepancia que descuente el ruido en desarrollo.

Apilando el intervalo, para una historia \(c\), una firma \(s_\nu\) y una dosis \(a\) tenemos \(r_c=L A(y-\mu_c)\) y \(r_c=Bz+a s_\nu+\epsilon\), con \(z,\epsilon\) gaussianos estándar independientes en el modelo local. Fijados los factores, el estado auxiliar óptimo minimiza

$$
J(z)=\tfrac12\|r_c-a s_\nu-Bz\|^2+\tfrac12 z^\top z,\qquad
0=(I+B^\top B)\hat z-B^\top(r_c-a s_\nu).
$$

Definiendo \(G=I+B^\top B,\ g_c=B^\top r_c,\ d_\nu=B^\top s_\nu\), resulta

$$
\hat z=G^{-1}(g_c-a d_\nu),\quad
E_c=r_c^\top r_c-g_c^\top G^{-1}g_c,\quad
u_{c\nu}=s_\nu^\top r_c-d_\nu^\top G^{-1}g_c,\quad
v_\nu=s_\nu^\top s_\nu-d_\nu^\top G^{-1}d_\nu .
$$

Para amplitud libre y \(v_\nu>0\), \(\hat a=u_{c\nu}/v_\nu\). Si vale cero, la amplitud es invisible en estas coordenadas. Integrar \(z\) da la logdensidad, salvo una constante común,

$$
\ell_{c\nu a}=-\tfrac12(E_c+\log|G|)+a u_{c\nu}-\tfrac12a^2v_\nu .
$$

El prototipo suma 36 inicios, tres duraciones, tres inercias y tres dosis para cada barra. El denominador de detección es la mezcla de continuaciones sin pulso. El determinante se cancela cuando se comparte el mismo \(B\) en todas las alternativas. Para covarianzas distintas se restaura también el determinante del ruido de base en coordenadas comunes. La operación crucial es

$$
\boxed{\displaystyle
\log{\cal B}_b=\log\sum_{c,\nu,a:\,b(\nu)=b}p(c)\,p(\nu,a\mid b)\exp(\ell_{c\nu a})
-\log\sum_c p(c)\exp(\ell_{c0})}.
$$

Promediar directamente cocientes calculados contra fondos diferentes pierde el peso que el registro asigna a cada continuación. El ensayo usó pesos iniciales iguales, idénticos candidatos de torque y la misma incertidumbre de fondo para las dos historias. Los cocientes son puntuaciones de un modelo de trabajo con parámetros estimados. La normalización en las ocho PMU, la autocorrelación, la estimación del prefijo y el cambio de planta limitan su interpretación probabilística. [Código del estimador](../models/modal_torque.py) · [Prueba frente a la integral gaussiana densa](../tests/test_modal_torque.py)

### 4.2 Recursión y extensión a las siete clases

Para factores fijos, cada bloque de innovaciones blancas añade \(B_k^\top B_k\) a \(G\), \(B_k^\top r_{ck}\) a \(g_c\), \(B_k^\top s_{\nu k}\) a \(d_\nu\) y los productos escalares correspondientes a \(r^\top r,s^\top r,s^\top s\). Se inicia con \(G=I\) y acumuladores cero. Se puede actualizar la factorización de Cholesky. El estado es suficiente para esta integral afín con candidatos ya definidos. El prototipo ejecutado utiliza el cálculo por lotes. El cambio de mapa o de prior exige propagar las variables latentes que mantienen la correlación con el pasado.

Para una historia completa del artículo sucesor proponemos propagar \((q_h,\hat x_h,P_h,\log w_h)\), entradas aún activas, reloj, integridad y estadísticas auxiliares por rama. La transición discreta incluye continuación, inicio y terminación. Su filtro condicional calcula

$$
m_h^-=f_h^\Delta(m_h),\quad P_h^-=F_hP_hF_h^\top+Q_h,\quad
e_h=y_o-h_o(m_h^-),\quad S_h=H_oP_h^-H_o^\top+R_o .
$$

En una iteración local \(r\), con el mismo prior de llegada, se resuelve

$$
\left[(P_h^-)^{-1}+H_r^\top R_o^{-1}H_r\right]\,(x_{r+1}-m_h^-)
=H_r^\top R_o^{-1}\left[y_o-h_o(x_r)+H_r(x_r-m_h^-)\right].
$$

La solución equivalente usa \(K_r=P_h^-H_r^\top(H_rP_h^-H_r^\top+R_o)^{-1}\). En la versión afín se actualiza una sola vez y \(P^+=P^--K S K^\top\). En la no lineal, iterar hasta tolerancia o límite registrado y contabilizar divergencias. La innovación predictiva anterior a corregir el estado actualiza el peso. Para una extensión \(h'\) de \(h\),

$$
\tilde w_{h'}=w_h\,p(h'|h)\,p(M_k|h',M_{<k})\,
\frac{\exp(-e_{h'}^\top S_{h'}^{-1}e_{h'}/2)}
{\sqrt{(2\pi)^{n_o}|S_{h'}|}},\quad
w_{h'}^+=\tilde w_{h'}/\sum_g\tilde w_g.
$$

La discrepancia puede entrar como estado aumentado o por la integral de la sección anterior. Multiplicar las dos verosimilitudes del mismo residuo duplicaría evidencia. En el modo forense, se suaviza cada trayectoria con \(J_k=P_k^+F_k^\top(P_{k+1}^-)^{-1}\) y \(m_{k|T}=m_k^++J_k(m_{k+1|T}-m_{k+1}^-)\). Los pesos históricos ya incorporan cada reporte una vez. El barrido adjunto disponible en [P07](../sections/forensic_sweep.tex) sirve para proponer tiempos. Reabrir cada clase y mantener la historia vacía evita que una primera decisión sea irrevocable.

El tensor que se consulta es \(\mathcal T_{ijck|T}=\sum_h w_{h|T} Z^h_{ijck}\), con un marginal análogo para el par generador–PMU. Para un episodio se suman hipótesis de inicio compatibles, no todas las muestras de actividad. El conteo es \(p(N=n|y)=\sum_h w_h\mathbf1\{N_h=n\}\). El tensor de marginales pierde dependencias entre episodios. Un ejemplo son dos eventos mutuamente excluyentes frente a dos eventos que siempre aparecen juntos con los mismos marginales. Conservar los pesos de las historias permite distinguirlos.

Para una celda \(e=(i,j,c)\), la actualización condicional a un reporte es explícita. Sea \(a_{hh'}=p(h'|h)\), y \(L_{h'k}\) la densidad predictiva conjunta de máscara y reporte. Se obtiene

$$
\mathcal T_{e,k|k}=
\frac{\sum_{h,h'} Z^{h'}_{e,k}\,L_{h'k}\,a_{hh'}\,w_{h,k-1}}
{\sum_{h,h'} L_{h'k}\,a_{hh'}\,w_{h,k-1}} .
$$

Para tiempos de inicio se sustituye \(Z\) por el indicador de nacimiento. Con hipótesis fijas sin ramificación entre dos reportes, el cambio de log-odds entre dos historias es la diferencia de logdensidades predictivas. Cuando existen ramas de apertura, cierre o nueva entrada, se suman primero los predecesores compatibles. Esa distinción evita representar la recuperación de dos topologías con una media única.

Si se retiene masa sin normalizar \(Z_R\) y se demuestra que la masa omitida es a lo sumo \(U\), cada probabilidad marginal cambia a lo sumo \(U/(Z_R+U)\). Para dos fuentes mutuamente excluyentes, \(Z_{i,R}-Z_{j,R}>U\) certifica su orden incluso si toda la masa omitida favorece a \(j\). La construcción de \(U\) debe incluir tiempos descartados, fallos de solución y el resto de la trayectoria. En V2 se desconoce. Por ello la enumeración acotada de la prueba binaria y la propuesta completa tienen alcances diferentes.

## 5. Qué cambió el ensayo nuevo

En LINE22–23, el estimador con dos continuaciones e incertidumbre aprendida acertó inicio y primera fuente en **104/128** vistas primarias frente a **87/128** del umbral histórico. Diez bloques mejoraron, cero empeoraron y 22 empataron. La ganancia fue 13,28 puntos porcentuales, IC bootstrap pareado del 95 % [6,25, 20,31], prueba de signos bilateral \(p=0,00195\). Hubo 18 únicas equivocadas frente a cero. El criterio registrado exigía que esas equivocaciones tampoco aumentaran. El método quedó sin promover. La variante con incertidumbre aprendida y umbral rígido logró 105/128, con 19 únicas equivocadas. La prueba permite valorar la comparación principal y las ablaciones. Atribuir la ganancia exclusivamente a mezclar historias sería incorrecto. [Protocolo, comparación y resultados por máscara](../reproducibility/modal_holdout_20261212/README.md)

### 5.1 Separabilidad y desplazamiento del umbral

Sea \(s(y)=\log{\cal B}_{35}(y)-\log{\cal B}_{36}(y)\). Para dos registros de desarrollo que comparten maniobra, dosis, tiempo, inercia, ruido y máscara, y sólo cambian de fuente, definimos

$$
c_i=\tfrac12[s(y_i^{35})+s(y_i^{36})],\qquad
d_i=\tfrac12[s(y_i^{35})-s(y_i^{36})].
$$

**Proposición verificable.** Un umbral común \(b_i\) separa estrictamente los dos miembros del par si y sólo si \(d_i>|c_i-b_i|\). La peor de sus dos diferencias a favor de la verdad es \(d_i-|c_i-b_i|\).

**Demostración.** Las diferencias son \(s(y_i^{35})-b_i=d_i+c_i-b_i\) y \(b_i-s(y_i^{36})=d_i-c_i+b_i\). Tomar el mínimo da la expresión. Un umbral constante para todos los bloques existe si \(\max_i s(y_i^{36})<\min_i s(y_i^{35})\). Para publicar ambas fuentes del par como únicas correctas con una banda de indecisión simétrica de semiancho \(q\), hace falta \(d_i>|c_i-b_i|+q\), además de detectar ambos eventos.

En los **32/32 pares por máscara** se obtuvo \(d_i>0\). Con umbral cero acertaron los dos miembros de 19/32 pares con ocho PMU y 21/32 con siete. Con las ocho, el centro varió de −2,45 a 40,08 y la mediana de \(d_i\) fue 15,93. Incluso el mejor umbral constante escogido mirando las etiquetas de prueba sólo alcanzaría 62/64 primeras ubicaciones por vista principal. Este valor es un diagnóstico retrospectivo. El par gemelo es inaccesible al lector individual. En la vista completa, usar directamente como centro la puntuación del registro sin torque produjo 33/64. [Auditoría pareada](../reproducibility/modal_holdout_20261212/pairs.json)

La dirección del sesgo cambió de signo entre maniobras. En LINE26–29 el prototipo con incertidumbre acertó BUS35 en 28/48 y BUS36 en 48/48 con ocho PMU. En la nueva LINE22–23 acertó BUS35 en 32/32 y BUS36 en 19/32. La regla de acuerdo entre modelos dio 41 únicas correctas y cero equivocadas sobre ambas vistas primarias de LINE22–23. **Las 41 fueron BUS35**. Evaluar sólo la tasa de acierto entre únicas ocultaría que BUS36 nunca recibió una única correcta en esas dos vistas.

### 5.2 Una ecuación para decidir qué aprender del error físico

En el caso gaussiano de dos firmas fijas con igual covarianza, sea \(\delta=s_i-s_j\), \(\Sigma\) la covarianza observable y \(e=\mu_{\rm real}-\hat\mu\) el error de recuperación. El cociente logarítmico con priors iguales es

$$
s(y)=\delta^\top\Sigma^{-1}\left(y-\hat\mu-\tfrac12(s_i+s_j)\right).
$$

Con el mismo ruido en los dos miembros del par, \(c=\delta^\top\Sigma^{-1}(e+\epsilon)\) y \(d=\tfrac12\delta^\top\Sigma^{-1}\delta\). Un error grande perpendicular a la diferencia de firmas en esta métrica deja el orden intacto. Un error paralelo puede invertirlo. Si \(\Delta=\|\Sigma^{-1/2}\delta\|>0\) y \(b=\delta^\top\Sigma^{-1}e\), la probabilidad media de error para un registro independiente de cada fuente y ruido gaussiano es

$$
P_{\rm err}=\tfrac12\left[\Phi(-\Delta/2-b/\Delta)+\Phi(-\Delta/2+b/\Delta)\right].
$$

La fórmula resulta de dos normales de medias \(b\pm\Delta^2/2\) y varianza \(\Delta^2\). En una mezcla de severidades el centro y la semidiferencia observados siguen cumpliendo la proposición anterior. La fórmula gaussiana tiene entonces alcance local. Si varias firmas plausibles coinciden sobre los canales disponibles, la identificación perfecta de cada registro es imposible bajo esas hipótesis.

### 5.3 Estimador propuesto sobre el grafo de fuentes rivales

En desarrollo se simulan pares de fuentes \(i,j\) con el mismo entorno. La entrada de calibración \(\phi\) debe poder obtenerse de **un solo registro** y ser común al par para aplicar la identidad exacta. Se propone usar una descripción del prefijo previo a la primera intervención nueva, su máscara, tiempos inferidos desde el prefijo y la proyección de su estado de recuperación sobre las diferencias físicas de firmas de todas las fuentes candidatas. Cuando el inicio es incierto se construye una predicción por ventana candidata sin usar su instante real. Un reloj propuesto desde los datos futuros puede hacer que los miembros del par tengan distintas características. En tal caso hay que comprobar ambos márgenes individualmente.

Para fuentes de una misma familia, \(a_{ij}=e_i-e_j\) y \(x_{ij}=a_{ij}\otimes\phi\). Se aprende un potencial por fuente \(b_i(\phi)=\theta_i^\top\phi\). Su diferencia respeta los ciclos, pues \((b_i-b_j)+(b_j-b_l)+(b_l-b_i)=0\). Con \(L_E\) un laplaciano simétrico de pesos eléctricos positivos, por ejemplo una reducción de la red resistiva de pesos \(1/|z_e|\) a las barras generadoras, fijamos \(\Lambda=(\lambda I+\beta L_E)\otimes I\), \(\lambda>0,\beta\ge0\). Este grafo regulariza errores compartidos. El flujo AC sigue usando la admitancia compleja completa.

$$
J(\theta)=\tfrac12\theta^\top\Lambda\theta+
\tfrac12\sum_r w_r(c_r-x_r^\top\theta)^2,\qquad
\nabla J=\left(\Lambda+\sum_r w_rx_rx_r^\top\right)\theta-\sum_r w_rx_rc_r .
$$

Igualando a cero se obtiene el mínimo único para pesos positivos fijos. Con \(P_0=\Lambda^{-1}\), \(\theta_0=0\), se puede incorporar cada par de desarrollo sin volver a invertir la matriz completa:

$$
K_r=\frac{P_{r-1}x_r}{w_r^{-1}+x_r^\top P_{r-1}x_r},\qquad
\theta_r=\theta_{r-1}+K_r(c_r-x_r^\top\theta_{r-1}),\qquad
P_r=P_{r-1}-K_rx_r^\top P_{r-1}.
$$

La actualización es mínimos cuadrados recursivos regularizados. Los pares correlacionados se agrupan por bloque para la incertidumbre y pueden entrar como bloque con covarianza completa. En prueba se congelan los parámetros. Restar \(b_i\) al logaritmo de evidencia de la fuente \(i\) es una corrección discriminante. Para conservar la evidencia de clase y conteo, se renormaliza dentro de cada grupo de historias que comparte clase y cronología, conservando la masa de ese grupo. Para una historia con varias fuentes, se corrigen asignaciones completas. Las probabilidades resultantes requieren validación de calibración.

**Primer control después de abrir la prueba.** Se ajustó una regresión con intercepto libre y penalización unitaria usando el último segundo del prefijo, normalizado y sin rotación común, en 39 pares anteriores por máscara. La primera barra pasó de 51 a 52 sobre 64 con ocho PMU, y de 53 a 52 sobre 64 con siete. El total siguió en 104/128. Este control de dos fuentes evalúa la parte lineal de prefijo. La extensión de grafo requiere más de dos fuentes para contrastar el efecto de los ciclos. [Cálculo](../reproducibility/modal_holdout_20261212/center_probe.py) · [Resultados exploratorios](../reproducibility/modal_holdout_20261212/center_probe.json)

**Cómo hacer falsable la propuesta.** Frente a entrenar por energía total, entrenar el pronóstico para reducir \((\delta^\top\Sigma^{-1}e)^2\) sobre contrastes físicamente admisibles. En el caso lineal se sustituye la métrica de entrenamiento por \(\sum_{i<j} w_{ij}\Sigma^{-1}\delta_{ij}\delta_{ij}^\top\Sigma^{-1}\) y se conserva una penalización de energía total para las direcciones sin contraste. Las firmas se calculan con las topologías y máscaras de desarrollo. El resultado deberá bajar el sesgo en las dos direcciones del par y preservar detección. Un único umbral por barra aprendida fallaría ante un cambio de signo del sesgo con la maniobra.

## 6. Decisión, alcance de optimalidad y artículo

El máximo de una probabilidad marginal verdadera minimiza el error 0–1 de esa etiqueta. La media condicional minimiza el error cuadrático. El coste de confundir un sitio y el de omitir un evento definen una decisión distinta. Para una propuesta de episodio con \(p_0\) de continuación y masas conjuntas \(p_i\) por fuente, una acción de silencio cuesta en esperanza \(C_{\rm om}(1-p_0)\). Declarar un conjunto \(A\) cuesta

$$
C_{\rm fa}p_0 + C_{\rm loc}\sum_{i\notin A}p_i + C_{\rm tam}|A|.
$$

Se incluyen las fuentes con \(C_{\rm loc}p_i>C_{\rm tam}\), se toma una máxima si el conjunto quedaría vacío, y se compara con el silencio. Para eventos simultáneos y solapados hay que optimizar el conjunto de declaraciones compatible con el emparejamiento uno a uno. En modo causal, esperar otro reporte exige un coste de demora y un horizonte. En el ensayo ejecutado se usó calibración por rangos. El procedimiento de riesgo anterior y la regresión de grafo completa siguen siendo propuestas.

**Título de trabajo.** *When Can Sparse PMUs Locate a Second Disturbance During Grid Recovery?*

**Organización.** El PDF actual tiene 22 páginas y combina el observador causal, los controles entrenados, varias cohortes y lectores forenses. Para una versión sucesora de 18–20 páginas, dedicar unas tres a pregunta y antecedentes, cinco a modelo y derivación, dos a diseño experimental, seis a resultados y el resto a límites, conclusión y referencias. Conservar la taxonomía y el unifilar protegidos. Llevar las variantes históricas al suplemento con sus denominadores originales. El gráfico central debería mostrar el centro \(c\) y la semidiferencia \(d\) por par, la frontera \(d=|c|\) y el rendimiento de únicas por fuente.

1. **Primera contribución.** Formular el problema de historias físicas e integridad con la máscara y el terminal correctos. Comparar la mezcla con el umbral rígido y con una continuación sin pulso.
2. **Segunda contribución.** Medir la inversión de ubicación mediante pares y conectar el error de continuación con los contrastes de fuente. La aportación deberá demostrar valor predictivo fuera de los pares usados para diseñarla.
3. **Tercera contribución.** Evaluar una decisión de fuente y conjunto por episodio, incluyendo riesgo y rendimiento de únicas para cada sitio. Una media global puede ocultar el abandono de una fuente.

**Prueba decisiva pendiente.** Fijar un lector completo a partir de V2, comparar el modelo de red solo, las referencias, la incertidumbre aprendida con y sin mezcla, la calibración por contraste, un GLR o filtro multihipótesis y ExtraTrees con entrenamiento comparable. Reservar por separado maniobras, fuentes y condiciones de planta, con múltiples líneas por partición. Recorrer archivos anónimos sin ventana suministrada, incluidos registros normales, maniobra sola, eventos aislados, sucesivos y mixtos. Medir detección, clase, activos e inicio conjuntamente, conteo, extras por hora tranquila y de recuperación, conjuntos, intervalos por bloque y coste. El reloj causal requiere una prueba adicional con entrega medida. Confrontar averías de instrumentación sólo a nivel de efecto observable. Un sesgo o una pérdida de comunicación no identifica intención.

**Decisión editorial.** El chequeo de cierre conserva nueve requisitos parciales, dos abiertos y tres cerrados. Están pendientes la robustez de planta y ruido, comparadores con presupuesto de alarma equiparado, exposición, sensibilidad, validación del mapa de confusiones y transferencia independiente, entre otros. La meta interna de 0,96 en detección, familia, macro-F1 y exactitud conjunta con siete extras como máximo se aplica al panel principal. Es distinta del criterio del piloto de dos barras y de los requisitos editoriales de una revista. [Contrato de revisión](../reproducibility/review_closure.json) · [Comprobación](../scripts/check_submission_readiness.py)
