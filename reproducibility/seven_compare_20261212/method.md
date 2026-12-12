# Cómo se obtiene una decisión con ocho PMU

El lector es forense. Una entrada es un arreglo NumPy de 720 reportes a 30 Hz, ocho terminales en orden 2, 5, 6, 10, 19, 22, 29, 39 y cinco campos. Se usa el formato exportado por P07. Un CSV de ondas instantáneas abc necesita otra conversión.

| Campo | Uso |
|---|---|
| 0 | Logaritmo de magnitud relativa de tensión |
| 1 | Ángulo de tensión en radianes |
| 2 | Magnitud de corriente en amperios según la convención P07 |
| 3 | Ángulo de corriente en grados |
| 4 | Disponibilidad, 1 cuando hay reporte |

Cada fasor se refiere a su primer reporte válido. Se envuelven los ángulos y se escala por \((0.0025,0.003,6,0.35)\). El archivo de red fija el terminal de corriente de cada instrumento. Para PMU2 y PMU10 se conserva la medición del extremo remoto. No se introducen frecuencia, ROCOF ni canales abc como observaciones independientes. Los primeros 45 reportes se ocultan. Una caída de disponibilidad se extiende a al menos 36 muestras para impedir que las duraciones sintéticas de 33 y 34 revelen la clase. Los valores enmascarados se descartan antes de todo cálculo.

## De una firma al tiempo y al origen

1. **Cambios abruptos.** Para cada falla en derivación, apertura temporal de línea o cambio de carga, se apilan tres incrementos al inicio y tres al despeje. El centro de cada firma de entrenamiento es la mediana por coordenada. Para observación \(z\) y plantilla \(s\), minimizar \(\|z-as\|^2\) da \(a=s^\top z/(s^\top s)\). Se exigen \(0.48<a<1.6\) y coseno superior a 0.75. Se exploran los tiempos de 68 a 625, considerando las duraciones registradas de 15, 24 y 30 reportes. Un sesgo necesita cambios locales concordantes de magnitud de tensión y corriente con poca variación de fase de corriente. La pérdida de PMU exige transición de disponible a ausente. Se cuenta una intervención física con su despeje como un episodio.
2. **Contraste de torque.** En entrenamiento se resta al registro de maniobra más torque su control con igual maniobra, estado previo y ruido. Se divide por la dosis relativa a 0.1 y se promedian las diferencias por barra y duración. Los pares son únicamente ejemplos de entrenamiento. En prueba el lector tiene un solo archivo. Las ventanas cubren 24 muestras previas y 96 desde el centro. Se reescala por \((0.65,0.55,0.75,0.06)\), se promedian ternas, se quita la media de las primeras seis ternas y se aplica \(x_k-0.82x_{k-1}\). Esto da \(39\times8\times4=1248\) componentes. El primer 39 aquí indica intervalos temporales.
3. **Error de recuperación.** A partir de los pesos \(1/(x_\ell\,tap_\ell)\) se arma el laplaciano \(L\) de las 46 ramas. Al eliminar las 31 barras no instrumentadas queda \(K=L_{pp}-L_{pu}L_{uu}^{-1}L_{up}\). Con \(A=\mathrm{diag}(K)-K\), donde \(\mathrm{diag}(K)\) conserva únicamente la diagonal, y \(D=\mathrm{diag}(A\mathbf1)\), se usa \(W=(I+D^{-1/2}AD^{-1/2})/2\). Es una aproximación eléctrica real de la conectividad. Esta etapa no resuelve la dinámica AC completa.

Las filas de \(B\) son ventanas en reposo y recuperaciones del entrenamiento, comenzando 27 reportes después del último despeje en registros con intervención. La segunda matriz de momentos regularizada y sus restricciones al conjunto de terminales presentes durante toda la ventana son

\[
 C=\frac{B^\top B}{n}+0.35I+
 0.1[I_{39}\otimes(I_8-W)\otimes I_4],
 \qquad C_M=MCM^\top.
\]

Cada firma \(s\) es específica de barra, duración y desplazamiento temporal. Se resuelve una vez \(C_M w=Ms\) y se guardan \(w\) y \(v=(Ms)^\top w\). Esto se repite para ocho PMU y cada ausencia individual. Si dos terminales faltan dentro de la ventana, se omite ese candidato de torque. Para un registro \(x\), la operación central es \(u=(Mx)^\top w\). El ruido bajo el modelo local se aproxima como gaussiano. La amplitud relativa tiene prior normal de media uno y precisión \(\lambda=1/0.3^2\). Al completar el cuadrado,

\[
 J(a)=\tfrac12\|Mx-aMs\|^2_{C_M^{-1}}+\tfrac{\lambda}{2}(a-1)^2,\qquad
 J'(a)=(v+\lambda)a-u-\lambda,
 \qquad \widehat a=\frac{u+\lambda}{v+\lambda}.
\]

La segunda derivada positiva garantiza el mínimo de esta función. Integrando en toda la recta se obtiene el logaritmo de la razón de evidencias frente al fondo

\[
 \ell=\tfrac12\left[\frac{(u+\lambda)^2}{v+\lambda}-\lambda-
                   \log(1+v/\lambda)\right].
\]

4. **Tiempo común.** El barrido inicial usa una malla de tres reportes entre 69 y 624. Se excluyen ventanas próximas a saltos detectados, estimaciones de amplitud fuera de \([0.45,1.65]\) y máximos redundantes. La evidencia gruesa determina la activación. En cada máximo se mantiene fijo el vector observado y se desplaza la firma entre −18 y +18 reportes. Se prueban 24, 30 y 36 reportes de duración por barra. Los 222 valores \(\ell_{bdh}\) se comparan sobre las mismas muestras y la misma máscara. Así se evita favorecer artificialmente un pulso largo adelantando el centro de lectura.

\[
 L_b=\log\sum_{d,h}\exp(\ell_{bdh}),\qquad
 \hat b=\arg\max_b L_b,\qquad
 (\hat d,\hat h)=\arg\max_{d,h}\ell_{\hat bdh}.
\]

Se informa una barra para el torque si \(|L_{35}-L_{36}|\ge\log 19\), y ambas en los demás casos. Se puntúa siempre la primera elección. El umbral expresa odds condicionales con pesos uniformes dentro del modelo. La selección del centro, los filtros previos y la estimación del fondo impiden interpretarlo como una garantía de 95% de aciertos. Si la caída de PMU y el torque distan a lo sumo ocho reportes, se emite un evento mixto y deben acertarse ambos activos. En la salida, **score** del torque es la evidencia gruesa, **margin** es la separación marginal refinada y **source_set** indica el conjunto. Los puntajes de otras clases usan sus criterios propios y no son probabilidades comparables.

## Diseño del contraste experimental

Cada bloque incluye maniobra con BUS35, maniobra con BUS36, maniobra sola, carga y falla, falla aislada, torque y carga, pérdida seguida de sesgo, evento mixto y operación tranquila. Las realizaciones dentro de un bloque comparten las perturbaciones iniciales, el ruido y la inercia. Se separaron 20 bloques para entrenar, seis para calibrar y doce para probar. Las escalas de inercia varían de 0.95 a 1.22, el ruido añadido de 0.0005 a 0.0015 y la dosis mecánica de 0.075 a 0.125. El ruido de tensión y corriente está correlacionado por construcción. Las siete clases representan fallas en derivación en 12, 20, 23 y 35, maniobras en 6–7, 16–17, 21–22 y 28–29, torque en 35 y 36, carga en 8, 21 y 27, pérdida de PMU, torque con pérdida y sesgo local. El protocolo fija las combinaciones. Todas las fuentes tienen ejemplos de entrenamiento.

Las tres referencias aprenden sobre ventanas móviles de 90 muestras con 18 de prefijo. Un ejemplo es positivo dentro de cinco muestras del comienzo. Las salidas representan la clase y el activo eléctrico conjunto, con clase cero de fondo. Para 5 y 6 se localiza la caída observada de disponibilidad más cercana y para 7 el máximo cambio local de magnitudes. Cada modelo busca sus propios instantes y rechaza fondo. Se suprimen máximos vecinos a 60 muestras. P07 usa 60 para los saltos y 96 para los torques. Son lectores completos con información previa distinta. La comparación incluye el beneficio del diseño físico y de los pares de entrenamiento de P07.

| Referencia | Ajuste |
|---|---|
| ExtraTrees | 400 árboles y 1320 características por ventana. Hitos temporales, cambios, extremos, dispersión, diferencias sobre el grafo y energía en tres bandas. |
| GNN | Mezcla de cada nodo con sus vecinos por la matriz \(W\), convolución temporal compartida y lectura de los ocho nodos. 25 946 parámetros. |
| TNN | Transformer temporal de dos capas, cuatro cabezas y posición aprendida. 106 098 parámetros. |

El umbral por modelo maximiza aciertos de tiempo más aciertos de clase más aciertos conjuntos menos cuatro veces las llamadas sobrantes. Los empates favorecen menos sobrantes, más aciertos conjuntos y luego un umbral mayor. Para las redes se examinan cuatro puntos de entrenamiento. Es un presupuesto acotado y una sola semilla por arquitectura. P07 también usó la calibración para diseñar el registro temporal común.

El emparejamiento minimiza distancia temporal uno a uno dentro de ocho reportes, antes de mirar clase y fuente. Una llamada fuera de tolerancia puede generar una omisión y un sobrante. Una fuente errada dentro de tolerancia es un error de activo. El F1 conjunto usa \(2N_{\rm exactos}/(N_{\rm reales}+N_{\rm llamadas})\). El remuestreo preserva bloques enteros. Los intervalos son descriptivos y no corrigen por múltiples comparaciones. Esta prueba no cubre líneas inéditas, todos los generadores, ráfagas arbitrariamente próximas, sesgos desconocidos ni días enteros de servicio.
