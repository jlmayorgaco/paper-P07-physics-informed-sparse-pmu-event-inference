# Diagnóstico forense de eventos con ocho flujos PMU en IEEE‑39

El lector reconstruye una historia física de 24 s a partir de 720 reportes de
tensión, corriente y disponibilidad. Estima el número de eventos, su clase, su
activo y su inicio. El piloto explora operación normal, una intervención o dos
intervenciones separadas. Admite como candidatos fallas de barra, aperturas de
línea, pulsos de torque y cambios de demanda. La máscara indica qué mediciones
están disponibles. El catálogo de este piloto contiene causas físicas.

## Red, Kirchhoff y dinámica no lineal

Cada rama o transformador activo aporta a la matriz de admitancias su sello
de dos puertos, con tap, fase y shunt. Para la topología \(q\), \(E_\ell\)
selecciona los extremos de la rama y \(Y_{\rm sh}\) incluye el shunt temporal
de una falla.

$$
Y(q)=\sum_\ell E_\ell^\top Y_\ell(q_\ell)E_\ell+Y_{\rm sh},
\qquad I=Y(q)V,\qquad S_i=V_i\overline{I_i}.
$$

El flujo de potencia resuelve el equilibrio AC para los setpoints de
generación y demanda. En la simulación dinámica, ANDES resuelve el balance
de inyección junto con los estados de las máquinas y sus controles.

$$
\dot x=f_q(x,V,u),\qquad 0=g_q(x,V,u).
$$

Una apertura quita un sello hasta el recierre. Una falla añade una admitancia
finita hasta el despeje. El pulso de torque actúa en la ecuación mecánica.
Un cambio de demanda modifica los setpoints P/Q bajo la ley de potencia
constante del piloto. El estado electromecánico transporta la historia
anterior a través de los cambios de modo.

El operador P07 toma las tensiones de las barras
\(\{2,5,6,10,19,22,29,39\}\) y las corrientes orientadas de los terminales
del mapa. El lector recibe esos ocho flujos y sus banderas de disponibilidad.
Cada historia evaluada usa la red **completa** de ANDES, con flujo de potencia
y solución no lineal en el dominio del tiempo. El paso nativo es \(1/128\) s y
la frecuencia de reporte de 30 Hz. La auditoría incluye el desequilibrio
nodal P/Q del flujo de potencia nominal. El mapa de corrientes conserva el
alcance del operador simulado de P07. [ANDES](https://doi.org/10.1109/TPWRS.2020.3017019) ·
[Auditoría de terminales](terminal_operator_audit_20261203.md)

Al linealizar la restricción algebraica sobre una trayectoria candidata,
\(g_v\delta v+g_x\delta x+g_u\delta u=0\). Si \(g_v\) es regular,
\(\delta v=-g_v^{-1}(g_x\delta x+g_u\delta u)\). En un modelo descriptor
singular se trabaja sobre el espacio tangente consistente. Esta es la
versión local de la propagación física desde una intervención hasta las
terminales medidas. El lector del piloto obtiene las firmas mediante
integraciones no lineales pareadas, incluida la integración del calendario
conjunto de cada hipótesis.

## Del pulso aislado al sistema de ecuaciones por historia

Después de un despeje, \(\mu_{\rm rec}\) predice la continuación sin otro
evento. Para una máquina candidata \(j\), con inicio y duración fijados,

$$
r=y-\mu_{\rm rec}=G\,\delta x+a s_j+\varepsilon,\qquad
\Sigma=GPG^\top+R.
$$

\(P\) representa la incertidumbre del estado previo, \(R\) la del error de
medición y \(s_j\) la respuesta en las coordenadas observadas. Suponemos
gaussianas centradas independientes para \(\delta x\) y \(\varepsilon\).
Al escribir \(W=\Sigma^{-1}\), el coste y su derivada son

$$
J_j(a)=\tfrac12(r-a s_j)^\top W(r-a s_j),\qquad
\frac{\partial J_j}{\partial a}=-s_j^\top Wr+a\,s_j^\top W s_j.
$$

Igualando la derivada a cero, y para curvatura positiva,

$$
\hat a_j=\frac{s_j^\top Wr}{s_j^\top W s_j},\qquad
J_j(0)-J_j(\hat a_j)
=\frac{(s_j^\top Wr)^2}{2s_j^\top W s_j}.
$$

Si la curvatura es cero, la respuesta de ese candidato desaparece en las
mediciones disponibles bajo el modelo. Si tratamos las correlaciones
temporales mediante innovaciones condicionadas, el aporte del nuevo reporte
al numerador y al denominador es

$$
u_j\leftarrow u_j+\tilde s_j^\top S^{-1}e,\qquad
v_j\leftarrow v_j+\tilde s_j^\top S^{-1}\tilde s_j.
$$

Cada historia \(h\) del piloto tiene un calendario de hasta dos eventos.
Primero se integra el calendario completo y se obtiene \(\mu_h\).
Para cada torque o cambio de demanda se calcula una secante restando la
trayectoria nativa de ese mismo calendario sin la intervención. Las secantes
forman \(D_h\). Sus coeficientes son correcciones fraccionarias gaussianas
alrededor de la amplitud nominal. La impedancia de falla y el estado de línea
son fijos en sus respectivas hipótesis físicas.

Tres integraciones tranquilas con semillas distintas ajustan un AR(1)
por coordenada y una covarianza espacial regularizada para las innovaciones.
Cuando falta la lectura anterior de un canal, su corrección AR se reinicia.
El mismo patrón de observación se aplica a todas las historias. El piloto
fija el equilibrio nominal y aprende la covarianza efectiva de innovación.
La formulación con \(GPG^\top\) describe cómo incorporar incertidumbre del
estado previo si se integra un estimador nativo por rama.

Una vez blanqueadas las innovaciones \(r_k,D_k\), para un prior propio
\(a\sim\mathcal N(0,\Lambda)\), derivar respecto a \(a\) da

$$
Q_k=\Lambda^{-1}+\sum_{i\le k}D_i^\top D_i,\qquad
u_k=\sum_{i\le k}D_i^\top r_i,\qquad
\hat a_k=Q_k^{-1}u_k.
$$

**Estado que guarda esta implementación por historia**: calendario, cursor,
energía acumulada \(E=\sum r_k^\top r_k\), vector \(u\) y matriz de Gram
\(A=Q-\Lambda^{-1}\). Con ellos se calcula tanto el ajuste de amplitud como
la evidencia. Hay cero, uno o dos coeficientes de corrección, según la
historia. Los estados electrodinámicos completos se integran dentro de ANDES
y la inferencia reutiliza las predicciones de terminal.

La reducción dinámica general usaría una base \(U_q\) por modo, comenzando
con las filas del operador de observación y cerrando con las direcciones
\(F_{r\leftarrow q}^{\top}U_r\) hasta estabilizar el rango. Esto preservaría
las direcciones visibles después de cambiar de topología. El piloto ejecuta
la reducción a estadísticas de amplitud dentro del catálogo de trayectorias.
La reducción del estado dinámico intermodo queda por integrar y verificar.

## Calcular evidencia, regresar en el tiempo y acotar la poda

Al completar el cuadrado e integrar \(a\), el log-peso de una historia es

$$
\log w_h=\log p(h)-\tfrac12 E+\tfrac12u^\top Q^{-1}u
-\tfrac12\log\det(Q\Lambda).
$$

Se omitió la constante gaussiana común a todos los calendarios. El prior
reparte la masa por número de intervenciones con pesos \(0.4,0.4,0.2\) para
cero, una y dos. Para cada número, los calendarios generados tienen el mismo
peso previo. La pasada hacia adelante suma las estadísticas por bloques.
La pasada hacia atrás suma el sufijo y lo combina con cada prefijo para
recuperar el posterior de amplitud del registro completo. El código coteja
las dos direcciones en los puntos de separación del calendario elegido.

Sea \(E_s,u_s,A_s\) la información del sufijo. Tras evaluar el prefijo, la
integral de la verosimilitud futura no puede superar su máximo sobre
amplitudes. Para \(A_s\) bien condicionado,

$$
\log U_h=\log w_{h,\mathrm{prefijo}}
-\tfrac12(E_s-u_s^\top A_s^{-1}u_s).
$$

Con un sufijo casi singular se conserva la cota uniforme y se aplica un
margen para redondeo. La justificación es
\(\int L_s(a)\,p(a\mid y_{\rm prefijo},h)\,da\leq\sup_a L_s(a)\).
Se completan historias en orden descendente de \(U_h\). Si \(W_{\rm ret}\)
es la suma de pesos completados y \(U_{\rm om}\) la suma de cotas pendientes,
la masa omitida es a lo sumo \(U_{\rm om}/(W_{\rm ret}+U_{\rm om})\).
Se detiene la expansión cuando la cota es como máximo 0.01 y el ganador
supera a todas las cotas pendientes. Un recuento exhaustivo del mismo
catálogo comprueba ambas condiciones. La cota también se registra en
escala logarítmica para conservar valores menores al rango de punto flotante.

El cribado correlaciona firmas ANDES desplazadas con el registro. Para
buscar el segundo evento usa el residuo respecto a la trayectoria no lineal
completa de la primera propuesta. El catálogo final cruza las alternativas
de los dos vecindarios. La cota posterior cubre las historias de ese catálogo.
La omisión de un inicio durante el cribado es un error diferente. El piloto
genera todas las trayectorias nativas antes de aplicar la cota y por eso la
poda controla las completaciones estadísticas y su error. El coste DAE de
todas las historias se incluye en el recibo.

## Ejecutar y verificar

Con ANDES 2.0.0, NumPy 2.3.5, SciPy 1.16.3 y el runtime P07 materializado:

```powershell
python cli/forensic_andes.py --workers 5 --output output/forensic_new
python -m pytest -q tests/test_forensic_pmu.py
```

El runtime usa el paquete [andes7-runtime.zip](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/download/andes7-replication-v1/andes7-runtime.zip)
con SHA-256 `0289828d713fe31491fd522da469150ea183613edea2223a12b8ee85316db0bf`.
Al extraerlo en `output/reproducibility/runtime`, el lector verifica
contra su manifiesto los archivos nativos que usa. Para analizar un registro
sin etiquetas se pasa `--record ruta/pmu.npy`.

El piloto genera un registro de desarrollo en un punto nominal conocido,
con ruido distinto del usado en el ajuste. Guarda el registro, el diseño,
las auditorías PFlow/TDS y la predicción. Después abre las etiquetas y
empareja por inicio con tolerancia de ocho reportes para contar por separado
detección, clase, sitio y extras. La comparación de ventanas en el mismo
residuo documenta el ajuste retrospectivo del cribado.

## Resultado del piloto de 24 s

| Evento | Activo | Inicio programado | Inicio estimado | Error |
|---|---|---:|---:|---:|
| Falla de barra | BUS32 | 174 | 174 | 0 reportes |
| Pulso de torque | BUS36 | 320 | 322 | 2 reportes |

El lector detectó, clasificó y ubicó **2/2** eventos con **0 declaraciones extra**. Para el pulso, el ajuste dio 0.11389 p.u. frente a 0.114 p.u. programado. El desequilibrio nominal máximo de P/Q fue 4.22e-09 y 2.34e-09 p.u., respectivamente.

Con una tolerancia de 1%, completó el peso de **1 de 25 historias** antes del recuento exhaustivo. El logaritmo decimal de la cota de masa omitida fue **-1704.41** y el del recuento exhaustivo **-1707.41**. Esos números cuantifican la poda en un banco nominal con hipótesis muy separadas. La ejecución sin caché hizo 38 integraciones nativas en 117.3 s de pared con cinco trabajadores. La discrepancia máxima entre las evidencias de la pasada adelante y atrás fue 4.37e-11.

**Sensibilidad del cribado.** Con una ventana de torque de 90 reportes, la hipótesis líder del segundo vecindario fue BUS38 en el reporte 370. La ventana de 180 reportes se eligió tras examinar ese fallo en el mismo registro. El resultado final es un piloto ajustado retrospectivamente. Sirve para probar el cálculo y para fijar una comparación en trayectorias nuevas.

[Registro, diseño, predicciones, recuento y auditoría nativa](../reproducibility/forensic_andes/pilot_20261209/)
