# Cuándo las ocho PMU permiten elegir una barra

El estimador recibe un par de barras rivales, la clase de falla en derivación y el contexto anterior conocido. Devuelve una barra o ambas para **un solo evento**. Antes de recibir la medición de prueba, el método ya ha fijado qué pares admiten una decisión única. El valor medido determina cuál de las dos barras elegir cuando el par es separable. En este ensayo se consideran todos los pares entre las barras 11, 12, 13, 20, 33 y 34 en IEEE-39. Solo se usan los fasores de las ocho PMU de P07. Las dos historias previstas son falla aislada y falla 150 reportes después del inicio de una carga transitoria en BUS8.

## Derivación de la matriz de sensibilidad

P07 resuelve el flujo AC inicial y el balance de corrientes de la red con cargas de potencia constante linealizadas en ese equilibrio. En coordenadas rectangulares, para el modo de red $h$, las tensiones algebraicas cumplen $K_hv=b_h(x,\eta)$. Los parámetros $\eta$ representan variación de inercia, carga o impedancia de falla. La derivada del balance y su solución son

$$
K_h\,dv=db_h-(dK_h)v,\qquad
dv=K_h^{-1}\big[db_h-(dK_h)v\big].
$$

La admitancia de falla se agrega en la diagonal de la barra candidata. La matriz de los terminales convierte las tensiones en corrientes medidas. El estado $x$ contiene ángulo, velocidad, potencia mecánica y log-magnitud de tensión interna de las diez máquinas. La ecuación de oscilación acopla $P_e=\mathrm{Re}(E\overline{I_g})$ con la velocidad. Si $F_h$ es este campo dinámico y $\Delta=1/30$ s, P07 usa

$$
x_m=x+\tfrac{\Delta}{2}F_h(x),\qquad f_h(x)=x+\Delta F_h(x_m),\qquad
A_k=I+\Delta F'_h(x_m)\left(I+\tfrac{\Delta}{2}F'_h(x)\right).
$$

Sea $z$ el vector de perturbaciones normalizadas y $X_k=\partial x_k/\partial z$. Para la observación $g_h$ de los 32 canales, la regla de la cadena produce

$$
X_{k+1}=A_kX_k+\partial_z f_h,\qquad
Y_k=(\partial_x g_h)X_k+\partial_z g_h.
$$

En esta implementación se usan los jacobianos de estado del modelo de P07. Para las cuatro derivadas parciales de parámetro se evalúan diferencias centrales del paso o de la observación **al mismo estado**, con incremento $10^{-4}$ en la coordenada normalizada. Los 55 componentes de $z$ son:

- 40 perturbaciones del estado al inicio de los doce reportes prefalla. Se inyecta una diagonal con escalas 0,008, 0,0004, 0,05 y 0,005 por máquina.
- 11 perturbaciones al despeje. Una dirección es la mitad del desplazamiento de la máquina respecto del inicio de la falla, retirando la rotación angular común ponderada por inercia. Las diez restantes afectan las log-magnitudes internas con coeficientes $\tfrac12\log|v_{g,\rm activo}/v_{g,\rm restaurado}|$. Las columnas se suman a $X_k$ antes de medir la primera muestra restaurada.
- Cuatro perturbaciones de parámetro. Una unidad equivale a 0,20 en log-inercia común, 0,02 en la fracción de carga previa de BUS8 y 0,20 en cada log-componente resistiva y reactiva de la impedancia de falla. El centro usa una carga previa del 10 % cuando corresponde y $z_f=0.01+j0.10$ p.u.

Se resta la media de los doce reportes prefalla y se promedian tres tramos de 15, 15 y 30 reportes que empiezan en la falla. Así entran la falla activa y dos tramos de recuperación. Las diferencias angulares respetan el período de cada canal. Cada resumen de 32 canales se escala con los pisos del lector P07. Denotamos este operador local por $D$. La proyección común $P$ conserva cuatro direcciones de las firmas físicas activas y cuatro de recuperación, calculadas antes de usar datos etiquetados. La covarianza de ruido se estima con diferencias entre reportes ruidosos y limpios en ventanas de controles tranquilos independientes. Se aplica contracción del 5 % hacia la diagonal y blanqueo por Cholesky $W$. Para cada sitio y contexto se obtiene

$$
s_b=WPD\,g_b(x^0_{0:T}),\qquad B_b=WPD\,[Y_0;\ldots;Y_T]\in\mathbb R^{8\times55}.
$$

Los ocho componentes finales son contrastes temporales y espaciales de los 32 canales. El cálculo físico y las derivas se verifican con perturbaciones centrales de **toda la trayectoria no lineal**, incluyendo la carga previa y el despeje. [Implementación](../../models/minimax_sites.py) · [Pruebas numéricas](../../tests/test_minimax_sites.py)

## Radio, distancia y decisión

La familia de medias admisibles para el sitio $b$ es $\mathcal C_b=\{s_b+B_b z:\|z\|_2\le\rho_b\}$. Se calcula una descomposición $B_b=U_b S_b V_b^\top$. El menor esfuerzo de perturbación que explica la media limpia $m$ en las ocho coordenadas es

$$
q_b(m)=\min_{B_bz=m-s_b}\|z\|_2
      =\|S_b^{-1}U_b^\top(m-s_b)\|_2.
$$

Se exige rango fila completo y se conserva el espectro singular. Para cada barra y contexto, $\rho_b$ es el máximo de 19 puntuaciones de calibración obtenidas de trayectorias ANDES limpias e independientes entre bloques. La vista limpia permite calibrar la discrepancia de la **media**. La vista ruidosa se reserva para la decisión. Con medias intercambiables dentro de una barra y contexto, el rango de una media futura da cobertura marginal de al menos $19/20$. La calibración por sitio permite construir pares sin usar sus resultados de clasificación.

Para el par $i,j$, sea $L_b=\rho_bU_bS_b$. Resolvemos el problema convexo de mínima distancia entre $s_i+L_i u$ y $s_j+L_jv$, con $\|u\|,\|v\|\le1$. Dos puntos factibles dan una cota superior de $d_{ij}$. Una dirección unitaria $n$ da una cota inferior comprobable:

$$
d_{\rm inf}=\max\{0,n^\top(s_j-s_i)-\|L_i^\top n\|-\|L_j^\top n\|\}
\ \le d_{ij}\le\
\|s_j+L_jv-s_i-L_i u\|.
$$

Para medias dentro de los conjuntos y ruido aditivo $N(0,I)$, cualquier regla binaria debe afrontar las dos medias más cercanas. Su error óptimo con probabilidades iguales es $\Phi(-d_{ij}/2)$. El hiperplano perpendicular al segmento más corto alcanza esa cota en el peor caso porque toda media de cada conjunto queda al menos a $d_{ij}/2$ del plano. Para conjuntos que se tocan o se solapan, el peor error de una decisión forzada minimax con aleatorización alcanza $1/2$. [Precedente de pruebas gaussianas entre conjuntos convexos](https://arxiv.org/abs/1311.6765)

En el algoritmo numérico se publica **una barra** solo si $d_{\rm inf}\ge2\Phi^{-1}(0.95)=3.289707\ldots$. El umbral de decisión en la proyección $n^\top y$ es el punto medio entre $\sup_{\mathcal C_i}n^\top m$ e $\inf_{\mathcal C_j}n^\top m$. Cuando falta la ventana de ocho PMU, la distancia es insuficiente o el intervalo numérico cruza el umbral, la salida contiene ambas barras. La cota del 5 % se refiere al modelo gaussiano con la media contenida y a una decisión forzada. La calibración marginal del radio, el ruido coloreado de ANDES, la estimación del inicio y las clases ajenas al catálogo limitan su interpretación operativa. Aun con las hipótesis gaussianas, si el radio falla en el 5 % de los casos, combinar ambos presupuestos da hasta $0.05+0.95(0.05)=0.0975$ de error en general, bajo las condiciones de independencia y cobertura pertinentes.

## Diseño congelado

Se registraron seis sitios, los 15 pares y ambos contextos antes de evaluar resultados. Se generaron 12 controles tranquilos, 19 bloques de calibración con ambos contextos y los seis sitios, y ocho bloques de prueba generados después de sellar los radios, separadores y 30 pronósticos. Cada bloque comparte ruido, reloj, inercia y perturbaciones previas entre sitios y contextos. Se varían la inercia nominal o aumentada en 20 %, el ruido instrumental, la dosis previa de carga y el estado anterior. Los datos de prueba contienen 96 registros ANDES diferentes. Cada uno se lee frente a cinco rivales que incluyen su sitio verdadero, para un total de 480 decisiones emparejadas. La unidad de replicación independiente es el bloque.

El lector recibe el par y el contexto, y estima el inicio por la mayor caída de tensión conjunta entre dos reportes completos. Las predicciones sobre los fasores ruidosos se sellan antes de abrir las medias limpias de prueba para auditar los radios. Dos controles de decisión forzada usan el centro físico nominal o el centroide empírico de calibración en las mismas coordenadas. La evaluación es condicional a la clase y al par propuesto. [Diseño nativo](design.json) · [Congelación del método](method.json)

## Resultado prospectivo

Las únicas comparaciones que admitieron una barra fueron 11–20, 11–33 y 11–34 con falla aislada. Acertaron 48 de 48 decisiones. Los demás 27 contrastes de par y contexto devolvieron ambas barras en 432 de 480 lecturas. El clasificador que elige siempre el centro físico acertó 368 de 480. El centroide ajustado en calibración acertó 480 de 480, incluidas las 432 abstenciones. Así, el certificado identificó un subconjunto de localizaciones confiables. Gran parte de su pérdida de resolución es compatible con un sesgo del modelo y el tamaño de los conjuntos admitidos. Los radios contuvieron la media limpia de prueba en 48/48 casos aislados y 42/48 tras la carga en BUS8. [Comparación completa por par, radios y figura](results.md) · [Resultados por registro](results.json)

Los conjuntos son aproximaciones tangentes en el espacio de observación. Un único radio por celda amplía simultáneamente las 55 direcciones normalizadas. Un radio grande puede incluir combinaciones que la dinámica ANDES completa nunca visita. Un par sin separación minimax puede por ello ser fácil de clasificar en las realizaciones concretas de la planta. Los resultados por par permiten contrastar esas dos afirmaciones.

## Repetir una lectura

El diseño se publicó en `2a28f9e`. La implementación de las derivadas y del estimador se congeló en `72f3b87`. Los 12 radios y las 30 decisiones de separabilidad se publicaron en `f7475ea`, antes de generar el primer registro reservado. La carpeta incluye las muestras limpias y ruidosas con hashes independientes y el ajuste completo, incluidos los jacobianos en las coordenadas finales. [Coeficientes, radios y pronósticos](estimator.json)

Desde la raíz de P07, estos comandos reproducen una lectura sobre el mismo par, con y sin la carga anterior. La verificación recorre las 480 decisiones y vuelve a calcular los 228 puntajes de calibración.

```powershell
python -m zipfile -e reproducibility/minimax_sites/test_pmu.zip output/minimax_demo
python cli/minimax_read.py output/minimax_demo/pmu/4e2ffadad3feb88e.npy isolated --pair 11 20
python cli/minimax_read.py output/minimax_demo/pmu/ae6c431428eb2fe1.npy bus8 --pair 11 20
python scripts/verify_minimax_sites.py
python -m pytest -q tests/test_minimax_sites.py
```
