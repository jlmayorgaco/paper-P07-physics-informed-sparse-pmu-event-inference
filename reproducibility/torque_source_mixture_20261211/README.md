# Cómo integrar la física y las firmas de P07 en un estimador por historias

**Resultado del 11 de diciembre de 2026.** En el archivo ANDES de V2, integrar tres intensidades de torque al puntuar cada generador redujo de 1,202 a 0,462 la pérdida logarítmica media de la fuente verdadera. La ubicación de máxima evidencia siguió siendo correcta en 9 de 12 episodios. Las tres confusiones BUS35→BUS36 pertenecen al mismo bloque de planta. Esta prueba aísla la severidad del torque, condicionada a la cronología inferida por V2. El diseño completo descrito a continuación es una propuesta de integración. [Registro de las cinco familias de métodos](../../docs/REGISTRO_DE_IDEAS_P07.md) · [Ensayo prospectivo anterior de siete clases](../seven_successor_20261210/README.md)

## Una predicción física por historia

Una historia $h$ especifica cuándo ocurre cada episodio, su clase, activo y duración. Incluye la operación normal, el despeje y la continuación de la recuperación. Un parámetro $a$ recoge la severidad desconocida del episodio. Una falla cambia el sello de admitancia. Una apertura cambia los sellos de rama y de corriente terminal. Un pulso de carga cambia $S_L$, y uno de torque actúa sobre la ecuación de máquina. Un sesgo o pérdida de PMU cambia la observación. El episodio mixto conserva el generador y el instrumento. Con varias intervenciones simultáneas se construye el modo físico conjunto y se resuelven sus ecuaciones.

Sea $A_e$ la matriz que inserta los dos terminales de la rama $e$ en las 39 barras. Sea $q=q(h,k,a)$ el modo instantáneo. Con tensiones y corrientes complejas, las ecuaciones de referencia son

$$
Y_q=\sum_e A_eY_{e,q}A_e^\top+Y_{{\rm sh},q},\qquad
Y_qV+\overline{S_L\oslash V}=\Pi_g I_g,\qquad I_g=(E-\Pi_g^\top V)\oslash Z_g.
$$

Así, un mismo $V$ satisface el balance de corriente de Kirchhoff, el balance de potencia $S_G-S_L=V\odot\overline{Y_qV}$ y la medida de corriente $I_{\rm term}=D_qV$ en el terminal con su orientación real. Los sellos $Y_{e,q}$ incluyen los parámetros complejos de líneas y transformadores. $\Pi_g$ inserta en la red las corrientes de los generadores.

En coordenadas de velocidad por unidad, $E=|E_0|\odot\exp(\phi+\mathrm i\delta)$ y $P_e=\Re(E\odot\overline I_g)$. El núcleo de la dinámica es

$$
\dot\delta=\omega_0\omega,\qquad
M\dot\omega=P_{e0}+p_m-P_e-D\omega+\tau_q(a)+B_\eta\eta,\qquad
\eta_{k+1}=\exp(-\Delta t/\tau)\eta_k+\nu_k .
$$

$M,D$ son diagonales, $p_m$ es la desviación de potencia mecánica y $\eta$ representa torque de recuperación de media cero. V2 usa cuatro columnas de $B_\eta$, obtenidas de los primeros modos del laplaciano real ponderado por las magnitudes de admitancia y reducido a las barras de generador. $Y_q$ determina las corrientes complejas, mientras que el laplaciano comparte variación espacial entre generadores. La representación tiene 44 estados por historia, con diez ángulos, diez velocidades, diez estados de gobernador, diez de tensión interna y cuatro de recuperación. El lector de P07 usa un tangente de carga en referencia angular móvil y un paso de punto medio con Jacobiano. Esta aproximación conserva un error de modelo que se puede medir. ANDES suministró los registros externos archivados. La inferencia usa las ecuaciones de P07. [Modelo y ecuaciones del lector](../seven_successor_20261210/README.md) · [Base del grafo](../../models/stochastic_evidence.py)

## Cómo aprovechar las firmas aprendidas

Sea $D_k=(m_k,y_k^{\rm obs})$ el reporte. Las ocho PMU de este archivo aportan magnitud y ángulo de tensión y corriente, y disponibilidad por flujo. Sea $g_q(x,a)$ el operador de terminales y $C_{m_k}$ la selección de filas disponibles. Una opción para la integración completa es aprender la discrepancia $d$ de la media física en bloques de desarrollo independientes y usar un único modelo de observación

$$
y_k^{\rm obs}=C_{m_k}\{g_q(x_k,a)+d_{h,a,k}\}+\epsilon_k.
$$

Por ejemplo, apilando discrepancias de barra, impedancia y duración, sea $A$ la matriz que selecciona las referencias observadas y sea $r_{\rm cal}$ la diferencia entre datos y predicciones en desarrollo. El ajuste cuadrático con covarianza $R_c$ y laplaciano simétrico $\mathcal L$ da

$$
(A^\top R_c^{-1}A+\lambda\mathcal L)\hat d=A^\top R_c^{-1}r_{\rm cal}.
$$

Se necesita que las observaciones fijen los modos nulos. Para firmas vectoriales se extienden los operadores a sus canales. Con anclas exactas y restantes celdas libres resulta $\mathcal L_{UU}\hat d_U=-\mathcal L_{UA}d_A$, la extensión armónica ya estudiada. Se debe comprobar la transferencia en barras y regímenes retenidos. El fallo conocido BUS6/BUS31 muestra el coste de suponer suavidad equivocada. La incertidumbre de la corrección entra en la distribución predictiva, incluida su dependencia temporal cuando procede. La dependencia entre un clasificador y los fasores que recibió debe modelarse si se usa su salida en esa misma verosimilitud. [Prueba de transferencia del grafo producto](../joint_discrepancy_20261210/README.md)

## Actualización del estado y del tensor

En la rama $(h,a)$, $m^-,P^-$ son la predicción de estado y su covarianza. Para las filas disponibles, $g_i$ es la medida predicha en la iteración $x_i$, $H_i$ su Jacobiano y $R$ la covarianza de observación. Una expansión de Taylor da el subproblema

$$
J_i(x)=\tfrac12\|x-m^-\|^2_{(P^-)^{-1}}+
       \tfrac12\|y-g_i-H_i(x-x_i)\|^2_{R^{-1}} .
$$

Al imponer $\nabla_xJ_i=0$ resulta

$$
x_{i+1}=m^-+P^-H_i^\top(H_iP^-H_i^\top+R)^{-1}
           [y-g_i+H_i(x_i-m^-)] .
$$

Esto resuelve el subproblema linealizado para covarianzas definidas positivas. El IEKF vuelve a calcular $g_i,H_i$ manteniendo fijo el prior del reporte. Cada rama propaga su media y covarianza por su propio modo y conserva su peso y la historia que determina sus futuras transiciones. La aproximación gaussiana a la log-verosimilitud predictiva usa la innovación previa $e_k$ con $S_k=H_0P^-H_0^\top+R$, una vez por reporte

$$
\ell_{ha,k}=-\tfrac12(e_k^\top S_k^{-1}e_k+\log|S_k|+n_k\log(2\pi)).
$$

Aquí $n_k$ cuenta las filas presentes. Si se infiere el mecanismo de indisponibilidad, se incorpora su log-verosimilitud predictiva y se condiciona la del fasor en la máscara. El ensayo de torque toma la máscara como dada. La ley general usa la predictiva integrada de cada rama, que coincide con la gaussiana anterior en un modelo afín gaussiano. Para un banco finito y severidad constante durante el pulso,

$$
w_{ha,0}=\pi_{ha},\qquad
w_{ha,k}=
\frac{w_{ha,k-1}\exp(\ell_{ha,k})}{\sum_{r,j} w_{rj,k-1}\exp(\ell_{rj,k})},
\qquad
\mathcal T_{ijc,k}=\sum_{h,a} w_{ha,k}\,
\mathbf1\{(i,j,c)\ \text{ocurrió en la ventana bajo }h\}.
$$

En una búsqueda que va creando historias, antes de la actualización se reparte el peso del padre según la probabilidad de sus transiciones. Una severidad compartida por todo el pulso se integra una vez sobre la trayectoria. Permitir que cambie independientemente en cada reporte definiría otra planta. La diagonal identifica activos de barra, y las celdas de rama usan un orden canónico de los terminales. Para un mixto se guarda además el par generador–PMU. La presencia por celda admite simultaneidad. El conteo requiere su propio marginal $P(N=n\mid D)=\sum_{ha:N(h)=n}w_{ha}$. Para localizar un episodio se condiciona en ese episodio.

Con la distribución correcta, la media $\sum_{ha}w_{ha}E[x\mid h,a,D]$ minimiza error cuadrático de estado. La barra con mayor masa marginal minimiza probabilidad de equivocarse al dar una sola barra. Con coste de omisión $c_o$ y coste por candidato $c_s$, el riesgo de publicar un conjunto $C$ de ubicaciones para **un** episodio es $c_o[1-\sum_{b\in C}p_b]+c_s|C|$. Añadir $b$ cambia el riesgo en $c_s-c_op_b$. Si se permite abstención con coste propio, se compara también esa acción. Esta decisión exige fijar costes y evaluar la fiabilidad de $p_b$ en bloques independientes. Dos fuentes con distribución observada idéntica e igual prior tienen error binario mínimo $1/2$. La recuperación posterior puede cambiar ese límite si sus distribuciones difieren. En línea se usan datos hasta $k$. En forense las mismas historias pueden recibir evidencia hasta el final del registro y sus trayectorias pueden suavizarse hacia atrás. El óptimo de Bayes supone verosimilitud, catálogo, prior y pérdida especificados. [Kalman, 1960](https://doi.org/10.1115/1.3662552)

### Una condición suficiente para certificar el ganador del modelo

Supóngase que las hipótesis de ubicación son excluyentes para el episodio consultado. Para cada componente retenido $s=(h,a)$ se dispone de una masa aproximada **sin normalizar** $v_s$ y de una cota de error $\epsilon_s$ en su log-masa. Sea $U_D$ una cota superior de la masa total omitida o fallida, en las mismas unidades y bajo el mismo prior. Definimos

$$
L_b=\sum_{s\in R_b}v_s e^{-\epsilon_s},\qquad
U_b=\sum_{s\in R_b}v_s e^{+\epsilon_s}+U_D .
$$

La masa exacta de $b$ está en $[L_b,U_b]$, por suma de intervalos positivos. Si $L_b>\max_{c\ne b}U_c$, ninguna alternativa admisible puede cambiar la primera barra. Para una regla que exija probabilidad mínima puede usarse la cota $L_b/(L_b+U_{\neg b})$, donde $U_{\neg b}$ suma los límites superiores retenidos de los competidores y agrega $U_D$ una sola vez. Un ganador de ranking puede tener probabilidad modesta. Aun con un ganador certificado dentro del modelo, la frecuencia de error en planta se debe validar. V2 todavía carece de esas cotas para la búsqueda general. Para esta ablación se enumeraron todas las 30 componentes de su catálogo condicional discreto. El error de aproximación de la verosimilitud física sigue sin acotarse.

### Medir qué distingue dos fuentes después de variar la severidad

Para planear el contraste BUS35/BUS36 se puede usar un diagnóstico local. Sean $\mu_{35},\mu_{36}$ las dos trayectorias de fasores apilados en las filas observadas y $\Sigma$ una covarianza común, definida positiva en esas filas. Sea $B$ la matriz de sensibilidades de las trayectorias a las variaciones admisibles de torque, duración y estado de llegada. Para dos tangentes distintas, se concatenan las dos bases. La distancia mínima entre las dos familias afines con coeficientes libres es

$$
u=\Sigma^{-1/2}(\mu_{35}-\mu_{36}),\quad A=\Sigma^{-1/2}B,\qquad
\min_z\|u-Az\|^2=\|(I-AA^\dagger)u\|^2=\Delta_\perp^2.
$$

En efecto, $A^\top A\hat z=A^\top u$, y la proyección $AA^\dagger u$ es única incluso si los coeficientes no lo son. $\Delta_\perp$ mide qué parte de la diferencia espacial sobrevive a las variaciones admitidas en las ocho PMU. Para dos medias conocidas tras esa proyección, ruido blanco gaussiano en el subespacio restante e iguales priors, el test de razón de verosimilitudes equivale a un umbral en el punto medio y su error es $\Phi(-\Delta_\perp/2)$. Un cero expresa indistinguibilidad de **ese contraste proyectado**. Los rangos físicos de severidad, los priors, la curvatura y las covarianzas diferentes pueden aportar información adicional. Este diagnóstico aún no se midió en el ensayo de torque. Estimarlo por fase con firmas de referencias independientes y con las de la física permitiría contrastar la geometría que predice P07 con la que muestran los datos.

## Experimento ejecutado sobre los registros del lector V2

Se seleccionaron los doce archivos para los que la historia ganadora sellada contiene exactamente un torque. Se conservan tiempos inferidos, duración del lector, otros modos, máscara, covarianzas de despeje y todos los reportes. Se sustituyen fuente y amplitud, y se reproduce hasta el final cada combinación de diez generadores y tres torques. La observación de una pérdida de PMU se conserva también en los casos mixtos. Se eligieron por criterio de ingeniería $a=(0{,}08,0{,}10,0{,}12)$ pu y masas $(1/4,1/2,1/4)$, iguales para las diez fuentes con prior uniforme. Las discrepancias y las duraciones nuevas descritas en el diseño general quedan pendientes de prueba. Esta comparación reutiliza un bloque cuyo error ya se conocía al diseñarla.

En cada archivo, $s_{ba}$ es el score de V2 con esa fuente e intensidad, con la misma resta de base normal y penalización común por historia. La referencia nominal usa $\operatorname{softmax}_b(s_{b,0{,}10})$. La mezcla usa $\operatorname{softmax}_b[\log\sum_a p(a)\exp(s_{ba})]$. Las dos rutas compiten sobre los mismos diez generadores. El score nominal del ganador archivado se verificó contra V2 con tolerancia absoluta $10^{-6}$ en los doce archivos. Las 360 reproducciones devolvieron scores finitos. El prefijo normal heredado escala sólo el bloque físico de $Q$ ante choques. Tras el primer inicio, la rutina común de reproducción aplica la escala a todo $Q$, incluidas las coordenadas de recuperación. Esta distinción de la implementación se conservó en ambos brazos. [Reproducción por historia](../../models/forensic_sweep.py) · [Propagación del prefijo](../../models/seven_recovery.py)

| Resultado sobre los mismos 12 episodios | Torque nominal | Mezcla de intensidades |
|---|---:|---:|
| Fuente de mayor peso correcta | 9/12 | 9/12 |
| Pérdida logarítmica media de la fuente verdadera, nats | 1,202 | 0,462 |
| Brier multiclase medio, suma sobre diez fuentes | 0,489 | 0,342 |

| Secuencia, las tres con fuente verdadera BUS35 | Peso BUS35 nominal | Peso BUS35 marginal | Peso BUS36 marginal | Log-razón BUS36/BUS35 nominal → marginal |
|---|---:|---:|---:|---:|
| Línea seguida de torque | 0,98 % | 17,64 % | 82,36 % | 4,615 → 1,541 |
| Torque con pérdida de PMU | 1,96 % | 26,97 % | 73,03 % | 3,914 → 0,996 |
| Torque seguido de carga | 0,28 % | 8,22 % | 91,78 % | 5,868 → 2,412 |

Los otros nueve episodios conservaron su fuente correcta. El cambio en los pesos demuestra sensibilidad a la severidad dentro de esta discretización. La tasa de aciertos, las tres repeticiones del error en una misma condición y la ausencia de BUS36 como verdad impiden atribuir el resto del error a las ocho PMU. Una prueba informativa emparejaría BUS35 y BUS36 como fuentes verdaderas bajo la misma severidad, duración, estado inicial y ruido en cada par. Se congelarían antes nuevas realizaciones, priors, modelos de discrepancia y regla de decisión única. Comparar las log-razones durante la intervención y en la recuperación condicionada en todo lo anterior identificaría en qué tramo se invierte el orden. Un control con referencia de ambas fuentes, aprendida en otros bloques, ayudaría a separar error del predictor e información de los canales.

Los datos y el código para reproducir el recuento se encuentran en [scores por fuente e intensidad](replay.json), [módulo del estimador](../../models/torque_source_mixture.py) y [lector de archivo y verificación](../../cli/torque_source_mixture.py). Desde la raíz, use una ruta de salida nueva

~~~powershell
python cli/torque_source_mixture.py output/replay_torque_mixture.json
~~~

El JSON identifica con SHA-256 las observaciones y predicciones de origen, conserva los 30 scores por archivo y registra la verdad de referencia tras puntuar. El ensayo anterior de siete clases mantiene sus denominadores prospectivos, con 44 episodios programados, 42 disponibles y bien clasificados, 39 diagnósticos exactos y cero extras. Los doce episodios de esta ablación forman parte de esa cohorte.
