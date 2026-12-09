# P07. Inferencia forense con el registro completo

Dado un archivo de ocho PMU, buscamos el instante, clase y activo que explican sus cambios. El archivo puede empezar antes del evento y continuar después de su despeje. La etapa lineal puntúa cada uno de los 122 candidatos en **todos los reportes desde la primera observación hasta el final del archivo**, incluidos inicios con recuperación parcialmente observada. La etapa no lineal relee el archivo completo bajo cada historia seleccionada. ANDES interviene únicamente en la generación de los datos etiquetados del ensayo.

## 1. Red, observaciones e hipótesis

Para las barras de tensión \(\{2,5,6,10,19,22,29,39\}\), cada reporte contiene cuatro coordenadas y una bandera de disponibilidad. Si \(v\) es el fasor de tensión de barra e \(i\) el de corriente en el terminal asociado, las coordenadas son

$$
y^j_k=\left[\log|v^j_k/v_0^j|,\quad\arg(v_k^j/v_0^j),\quad |i^j_k|+\mu_j,\quad
\frac{180}{\pi}\arg(i^j_k/i_0^j)\right]^\top .
$$

La corriente se expresa en amperios. \(M_k\) selecciona las coordenadas disponibles entre las 32. Los ángulos se restan módulo su período. Los reportes ausentes antes del primer dato quedan fuera del análisis. Los huecos posteriores se conservan en el reloj.

La solución inicial \(v_0\) satisface el flujo AC, con \(S_i=v_i\overline{(Yv)_i}\) y las condiciones conocidas de las barras PQ, PV y de referencia. Sea \(J\) la matriz barra–generador, \(Z\) la impedancia diagonal de las máquinas y \(Y_h\) la admitancia bajo la hipótesis \(h\). La tangente de la corriente de carga de potencia constante en \(v_0\) da el balance de Kirchhoff que resuelve el lector:

$$
(Y_h+JZ^{-1}J^\top)v-
\operatorname{diag}(\overline{S_{L,h}}/\overline v_0^2)\,\overline v
=JZ^{-1}E-2\overline{S_{L,h}/v_0},\qquad i=C_h v .
$$

Operaciones entre componentes eléctricos del mismo tipo se entienden por elemento. En coordenadas rectangulares se resuelve un sistema real de 78 ecuaciones. Cada rama aporta su matriz de dos puertos con tap y derivaciones, y \(C_h\) incorpora el extremo medido, orientación y calibración. Una falla añade \(1/(0.01+j0.10)\) a una diagonal. Una apertura quita la matriz de la rama. Un cambio de carga escala \(S_L\) en la barra. Un pulso de par actúa en la ecuación mecánica y el sesgo de instrumento en el mapa de observación.

Cada una de las diez máquinas aporta cuatro estados \(x=(\delta,w,p,\xi)\), ángulo, velocidad relativa, desviación de potencia del regulador y log-magnitud interna. Se usan

$$
\begin{aligned}
E&=|E^0|\exp(\xi+j\delta), & I_g&=Z^{-1}(E-J^\top v),\\
\dot\delta&=2\pi 60w, & M\dot w&=P_e^0+p+u_h-\Re(E\overline I_g)-Dw,\\
T_g\dot p&=-p-K_Rw, & \dot\xi&=-\xi/0.8.
\end{aligned}
$$

El paso de punto medio explícito de \(1/30\) s produce \(f_h\), y los fasores producen \(g_h\). El catálogo incluye 39 fallas en barra, 46 aperturas, 10 pulsos mecánicos, 19 cambios de carga y ocho sesgos de PMU. Una hipótesis \(e=(\tau,h)\) fija inicio, activo, clase, duración y amplitud nominal. Las duraciones son 15, 24, 30, 30 y 36 reportes por familia, respectivamente. La pérdida se observa directamente en la máscara. Un pulso y una pérdida cuyo inicio difiere a lo sumo en ocho reportes forman el evento mixto con dos identificadores. Los valores de carga, par, sesgo y calibración están en la [implementación física congelada](../../models/iekf_grid.py).

## 2. Barrido temporal con toda la historia

Usamos coordenadas relativas al equilibrio \(x_0\). Sean \(A=f'_0(x_0)\), \(C=g'_0(x_0)\) y \(H_k=M_kC\). Para construir una firma se propaga la red reducida bajo el evento durante \(d_h\) reportes. Si \(X_l=x_l^h-x_0\), los términos conocidos de entrada son

$$
B_l^h=X_{l+1}-AX_l,\qquad D_l^h=g_h(x_l^h)-g_0(x_0)-CX_l,\qquad 0\le l<d_h .
$$

Fuera de la intervención \(B_l^h=D_l^h=0\). El estado alcanzado al despeje continúa evolucionando hasta el último reporte. Para inicio \(\tau\) y factor de amplitud \(a\), el modelo afín auxiliar es

$$
x_{k+1}=Ax_k+a B_{k-\tau}^h+w_k,\qquad
r_k=H_kx_k+aM_k D_{k-\tau}^h+v_k .
$$

Aquí \(r_k=M_k(y_k-g_0(x_0))\). Se usa un prior gaussiano finito, con ruido de proceso \(Q_k\) y de medida \(R_k\). Los pisos por canal y la estimación robusta inicial son los del lector congelado. La escala de \(Q_k\) aumenta tras un salto medido y decae con los reportes sucesivos. La deducción gaussiana se refiere a estas escalas **una vez fijadas para el registro**.

Para entender qué minimiza el barrido, se pueden apilar todos los datos y marginalizar el estado. Con \(s_e\) la firma apilada y \(\Sigma\) la covarianza del registro observado,

$$
J_e(a)=\tfrac12(r-as_e)^\top\Sigma^{-1}(r-as_e),\quad
u_e=s_e^\top\Sigma^{-1}r,\quad v_e=s_e^\top\Sigma^{-1}s_e .
$$

Al anular la derivada, \(-u_e+a v_e=0\), resulta \(\hat a_e=u_e/v_e\) cuando \(v_e>0\), con ganancia de ajuste \(u_e^2/(2v_e)\). Si se exige \(a\ge0\), la solución es \(\max(0,u_e/v_e)\). Con \(v_e=0\) la amplitud es invisible en ese modelo. **La decisión ejecutada usa la amplitud nominal fija** \(a=1\), cuya log-verosimilitud relativa a continuación es \(L_e=u_e-v_e/2\). Esto mantiene comparables las fallas, los cambios topológicos y el resto del catálogo. Se exportan \(L_e\) y \(v_e\), suficientes para recuperar \(u_e\) y el ajuste escalar en el modelo auxiliar.

### Cómo se evita invertir una matriz de todo el archivo

Un Kalman lineal en ausencia de evento calcula las innovaciones \(\epsilon_k=r_k-H_km_k^-\), sus covarianzas \(S_k=H_k P_k^-H_k^\top+R_k\) y \(K_k=P_k^-H_k^\top S_k^{-1}\). Sean \(F_k=A(I-K_kH_k)\), \(U_k=AK_k\). Para un evento unitario, la diferencia de predicción entre filtros es

$$
z_0=0,\quad \nu_k=H_k z_k+M_kD_{k-\tau}^h,\quad
z_{k+1}=F_kz_k+B_{k-\tau}^h-U_kM_kD_{k-\tau}^h .
$$

Entonces \(u_e=\sum_k\nu_k^\top S_k^{-1}\epsilon_k\) y \(v_e=\sum_k\nu_k^\top S_k^{-1}\nu_k\). Para no repetir toda la recuperación por inicio, una pasada hacia atrás, con \(\beta_N=0,\ G_N=0\), acumula

$$
\beta_k=H_k^\top S_k^{-1}\epsilon_k+F_k^\top\beta_{k+1},\qquad
G_k=H_k^\top S_k^{-1}H_k+F_k^\top G_{k+1}F_k .
$$

Denotando \(d_k=M_kD_{k-\tau}^h\), \(b_k=B_{k-\tau}^h-U_kd_k\), y \(c=\min(\tau+d_h,N)\), basta evaluar

$$
\begin{aligned}
u_e &=\sum_{k=\tau}^{c-1}
     (d_k^\top S_k^{-1}\epsilon_k+b_k^\top\beta_{k+1}),\\
v_e &=\sum_{k=\tau}^{c-1}\nu_k^\top S_k^{-1}\nu_k+z_c^\top G_c z_c .
\end{aligned}
$$

Antes de \(\tau\), dos historias con el mismo pasado tienen idéntica verosimilitud por reporte. Esos datos sí determinan el estado de llegada. Durante el evento se evalúa su efecto directo y dinámico. Después del despeje, \(\beta\) y \(G\) conservan la evidencia restante, aunque el evento ya no inyecte corriente o par. Las pruebas contrastan cada casilla de un problema pequeño con el cálculo gaussiano denso, incluyendo pérdidas completas de observación, el último inicio y una modificación de datos posterior al despeje.

## 3. Dos episodios y contraste no lineal

Para dos firmas con amplitudes nominales, la log-verosimilitud afín conjunta es

$$
L_{e,f}=L_e+L_f-\sum_k\nu_{e,k}^\top S_k^{-1}\nu_{f,k}.
$$

El término cruzado evita contar dos veces la misma respuesta. El código vuelve a barrer todos los inicios del segundo evento condicionado a cada una de hasta dos semillas por familia. Los tramos activos de dos candidatos físicos/instrumentales modelados deben ser disjuntos. Sus recuperaciones sí pueden solaparse. El archivo de resultados incluye todas las historias que llegaron al ajuste no lineal. El número de semillas y la selección de sitios y pares limitan esta etapa.

Para cada historia retenida, con modo \(h_k\), se propaga \(m^-=f_{h_{k-1}}(m^+_{k-1})\) y su covarianza por el jacobiano de transición. Se actualiza mediante la derivada del costo

$$
J_k(x)=\tfrac12\|x-m^-\|_{(P^-)^{-1}}^2+
\tfrac12\|M_k(y_k-g_{h_k}(x))\|_{R_k^{-1}}^2 .
$$

Linealizando en \(x_j\) y anulando el gradiente se obtiene

$$
H_j=M_kg'_{h_k}(x_j),\quad K_j=P^-H_j^\top(H_jP^-H_j^\top+R_k)^{-1},\quad
x_{j+1}=m^-+K_j[M_k(y_k-g_{h_k}(x_j))+H_j(x_j-m^-)].
$$

Se mantienen fijos \(m^-,P^-\) hasta tres iteraciones, con actualización de Joseph. La evidencia usa la innovación **predictiva anterior al ajuste**. El control fijo conserva la covarianza usual. En la variante con incertidumbre, al restablecer el modo normal se añade una covarianza física de rango a lo sumo once,

$$
P_c^-\gets P_c^-+B_h^{\rm rec}(B_h^{\rm rec})^\top .
$$

Una columna es la mitad del desplazamiento dinámico simulado al despeje, con la rotación media ponderada por inercia retirada de los ángulos. Las otras diez actúan independientemente en los estados \(\xi_g\), con coeficientes \(\tfrac12\log|v_{g,\rm activo}/v_{g,\rm restaurado}|\). La media permanece continua. El factor \(1/2\) es una elección de diseño preestablecida. La incertidumbre se propaga y las mediciones siguientes la corrigen.

La log-evidencia de la historia \(s\), relativa a la normal para estabilidad numérica, usa **todos** los reportes. Para \(N\) reportes y \(n_s\) eventos modelados en la historia,

$$
\ell_s=-n_s\log(122N)-\tfrac12\sum_k
\left[e_{s,k}^\top S_{s,k}^{-1}e_{s,k}+\log|S_{s,k}|+m_k\log(2\pi)\right]-\log p_0(y).
$$

\(m_k\) es el número de coordenadas disponibles. Una medición ausente aporta cero. Se elige la historia de mayor \(\ell_s\). Para un diagnóstico \(b=(i,j,\text{clase})\), la probabilidad entregada es

$$
\mathcal T_b=\sum_{s:\,b\in s}\exp(\ell_s-\operatorname{logsumexp}_{s'}\ell_{s'}).
$$

La suma incluye las historias retenidas y las pérdidas observadas, con cada celda contada una sola vez por historia. Las líneas usan \(i<j\). Una celda sin representación lleva `NaN`. El conteo global y el par generador–PMU tienen sus propias salidas. La clase 0 del tensor significa ausencia de episodio en ese activo.

## 4. Suavizar la trayectoria antes y después del evento

Para la historia ganadora se guardan la estimación filtrada \(m_k^+,P_k^+\), la predicción \(m_{k+1}^-,P_{k+1}^-\) y la covarianza cruzada \(P_k^+A_k^\top\). Con \(A_k=f'_{h_k}(m_k^+)\), se inicializa en el último estado filtrado y se recorre el registro al revés:

$$
\begin{aligned}
J_k^{s}&=P_k^+A_k^\top(P_{k+1}^-)^{-1},\\
m_{k\mid N}&=m_k^+ +J_k^{s}(m_{k+1\mid N}-m_{k+1}^-),\\
P_{k\mid N}&=P_k^+ +J_k^{s}(P_{k+1\mid N}-P_{k+1}^-)(J_k^{s})^\top .
\end{aligned}
$$

El archivo guarda la trayectoria suavizada de los 40 estados y sus varianzas marginales. La evidencia para comparar eventos ya incorporó cada reporte una vez en la pasada predictiva. El suavizado estima retrospectivamente el estado, sin volver a multiplicar esa evidencia. [Rauch, Tung y Striebel](https://doi.org/10.2514/3.3166)

**Alcance de la optimalidad.** La puntuación gaussiana y el barrido de un evento son exactos para el modelo afín y la escala fijada. El máximo en la rejilla discreta es global en ese subproblema, y la amplitud libre tiene el óptimo escalar mostrado arriba. El suavizado gaussiano lineal da la media condicional de mínimo error cuadrático. En la red no lineal el IEKF y la pasada hacia atrás dependen de linealizaciones locales. El máximo final es exacto entre los valores de evidencia aproximada que se evaluaron. El cribado de pares, las amplitudes y duraciones fijas y la cobertura de ocho PMU impiden extenderlo a una garantía global sobre toda falla posible. [Bell y Cathey](https://doi.org/10.1109/9.250476)

## 5. Repetir una lectura

Desde la raíz del repositorio, con Python, NumPy y SciPy:

```powershell
python -m zipfile -e reproducibility/forensic_sweep/observations.zip output/sweep_example/input
python cli/forensic_sweep_read.py reproducibility/iekf/grid.json output/sweep_example/input/nominal_f01.npy output/sweep_example/result --compare
```

`decisions.json` contiene cada historia, su peso y sus llamadas. En `forensic.npz`, `state_reports` da los índices originales, `smoothed_state` y `smoothed_variance` tienen 40 columnas, y `full_uncertain_tensor` tiene forma \(39\times39\times8\). Para cada clase \(c\), `scan_class_c` almacena \(L_e\), `information_class_c` almacena \(v_e\) y `sites_class_c` identifica las columnas del barrido. Para obtener una diferencia por reporte entre dos historias de la misma lista, se usa `cli/forensic_sweep_contrast.py`. Sus índices `--row-a`, `--row-b` y `--episode` empiezan en cero. Comprueba la suma de las tres fases y las odds previas contra los pesos guardados.

El ensayo asociado usa archivos de 24 s. La longitud la toma del archivo. Almacenar los mensajes y covarianzas de toda una jornada tiene un costo de memoria creciente con su duración y no se validó aquí.

## 6. Resultado prospectivo con las ocho PMU

Se congelaron código, parámetros, cronogramas, semillas y regla de puntuación en `8853953` y se publicaron antes de generar los datos. Diez cronogramas de 24 s, repetidos en cuatro condiciones pareadas, produjeron 40 registros y 56 episodios etiquetados. Las condiciones fueron ruido nativo, ruido adicional, inercia de la planta +20 % y ambas perturbaciones. Las combinaciones generador 35/36 con y sin pérdida de PMU19 comparten instante, amplitud, perturbación previa y semilla. Los conteos agregados incluyen las cuatro vistas pareadas. En cada registro hubo 675 reportes tras el apagón inicial, así que el barrido evaluó 82 350 combinaciones de inicio, clase y sitio. El lector recibió un archivo anónimo y el caso estático. La repetición de `nominal_f01` en un entorno con NumPy y SciPy sin ANDES reprodujo ambos archivos de salida byte por byte.

| Lector | Detectados / 56 | Clase correcta / 56 | Clase, activo e inicio / 56 | Extras |
|---|---:|---:|---:|---:|
| IEKF anterior congelado | 52 | 48 | 36 | 0 |
| Dos anclas, recuperación fija | 48 | 48 | 36 | 0 |
| Dos anclas, incertidumbre al despeje | **52** | **52** | **40** | **0** |
| Barrido completo, recuperación fija | 48 | 48 | 36 | 8 |
| Barrido completo, incertidumbre al despeje | 48 | 48 | 36 | 8 |

Las cuatro variantes nuevas comparan historias hasta el último reporte. El control de dos anclas restringe los posibles inicios a ±5 reportes alrededor de las anclas del lector anterior. El IEKF anterior es una quinta ejecución independiente. Los aciertos exigen emparejamiento uno a uno dentro de ±8 reportes y ambos activos en el evento mixto. Las cinco lecturas localizaron las ocho cargas reales en BUS8 y produjeron cero falsas cargas en esa barra.

* **Cribado y decisión.** Excluyendo cuatro pérdidas puras de PMU resueltas por la máscara, 50/52 etiquetas con clase, sitio e inicio correctos estuvieron presentes en alguna historia no lineal del barrido completo, y 48/52 con anclas. La cobertura cuenta la presencia del episodio en alguna historia retenida. Para el pulso de BUS36 seguido de una apertura, la historia correcta quedó segunda en el caso nominal. Ganó una historia con la apertura y una carga espuria en BUS29. En otro cronograma, el barrido eligió un falso pulso en BUS37 tras una falla en vez de la carga posterior en BUS21. Esos dos cronogramas explican las ocho alarmas extra.
* **Resolución de generadores.** Con el mismo pulso y ruido base, el barrido identificó BUS36 tanto cuando la fuente era BUS35 como cuando era BUS36, con y sin pérdida de PMU19. La máscara identificó correctamente PMU19 en los episodios mixtos. Esto aísla una confusión de fuente que ya se presenta con las ocho PMU disponibles.
* **Antes, durante y después.** En `nominal_f01` comparamos dos historias con la misma carga en BUS8 y el mismo inicio de falla en el reporte 408. Solo cambia la barra de falla, BUS35 frente a BUS23. La diferencia de log-verosimilitud en ese orden fue 0 antes del inicio (363 reportes), −6.13 durante la falla modelada (15) y −48.90 tras el despeje (297). La suma −55.03 favorece a la barra equivocada. En este registro la evidencia ya favorecía a BUS23 durante la falla y se reforzó en recuperación. En el ensayo anterior la recuperación había invertido el orden.

![Tensión observada y evidencia acumulada de BUS35 frente a BUS23](nominal_f01_contrast.png)

El objetivo congelado exigía más diagnósticos exactos que el IEKF anterior sin aumentar las alarmas extra. El barrido completo incumplió ese objetivo. La variante con anclas e incertidumbre sí lo alcanzó en esta cohorte. Los archivos `summary.json`, `scores.json`, `seal.json` y `receipt.json` permiten comprobar las cifras, la integridad y cada error. Las cuatro colecciones de predicciones, una por condición, incluyen el tensor y la trayectoria suavizada de cada registro.

```powershell
python cli/forensic_sweep_contrast.py reproducibility/iekf/grid.json output/sweep_example/input/nominal_f01.npy output/sweep_example/result/decisions.json output/sweep_example/contrast --row-a 8 --row-b 7 --episode 1
python scripts/plot_forensic_sweep_contrast.py output/sweep_example/input/nominal_f01.npy output/sweep_example/contrast output/sweep_example/contrast.png
python scripts/report_forensic_sweep.py
```
