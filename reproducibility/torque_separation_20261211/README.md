# Separar el torque de la recuperación tras reconectar LINE16–17

**Pregunta.** Con un torque en BUS35 o BUS36 después de una apertura de 24 reportes y posterior reconexión de LINE16–17, ¿se puede pronosticar la señal que habría quedado en las ocho PMU sin ese torque? La regla anterior conservaba siempre ambas barras en este régimen. La nueva regla estima la recuperación y aplica el mismo clasificador espectral de P07 al residual. ANDES se usa para generar referencias y pruebas. El lector emplea las ecuaciones de P07, los parámetros congelados y un único archivo PMU.

## Cómo se separan las dos señales

Se arma la red a partir de los sellos complejos de sus ramas y transformadores. El modo abierto retira el sello de LINE16–17 de $Y_{\rm bus}$ y modifica el operador de corriente terminal cuando corresponde. Al reconectar se restaura el modo normal y se conserva el estado de máquina alcanzado durante la apertura. Para cada uno de 55 multiplicadores efectivos de inercia $m$ se simula la apertura y la recuperación **sin aplicar torque nuevo**. Se usa el modelo de P07 de carga tangente en referencia angular móvil, balance de corrientes, dinámica swing, estado de gobernador y tensión interna. El resultado $p_m(u)$ predice los 32 canales normalizados de las ocho PMU a $u$ reportes de la reconexión. [Modelo eléctrico](../../models/iekf_grid.py) · [Referencia angular y medición](../../models/research_corotating_grid.py)

En siete valores de inercia se estimó la diferencia entre esa trayectoria y la observada en 21 simulaciones independientes que contienen sólo la maniobra. Para el nudo $j$, con $n_j=3$ referencias y media suavizada $\bar y_j$, el banco híbrido usa

$$
d_j=\frac{n_j}{n_j+0{,}25}(\bar y_j-p_{m_j}),\qquad
s_m=p_m+\operatorname{interp}_m\{d_j\}.
$$

La interpolación es lineal entre inercias. Se comparan cuatro brazos con el mismo localizador de potencia espectral relativa. El primero recibe los fasores originales. El segundo resta $p_m$. El tercero resta la interpolación de las referencias observadas. El cuarto, el primario, resta $s_m$. El brazo de referencia permite medir cuánto añade la física a una biblioteca de maniobras etiquetadas de esta línea.

En un registro nuevo se estima el instante de cierre buscando los dos saltos fasoriales separados por las 24 muestras conocidas de apertura. Se utilizan los reportes posteriores al cierre desde $\hat t_c+2$ hasta el 299. La ventana de búsqueda del torque empieza en 300. Con las medias por canal del prefijo eliminadas, $v$ es el prefijo medido y $s_m^-$ la parte correspondiente de la firma. En cada brazo con sustracción, las incógnitas son una amplitud y el índice de la trayectoria

$$
\hat a_m=\operatorname{clip}_{[0{,}25,1{,}75]}
\frac{\langle v,s_m^-\rangle}{\langle s_m^-,s_m^-\rangle},
\qquad
\hat m=\arg\min_m \|v-\hat a_m s_m^-\|^2 .
$$

Son el ajuste acotado de mínimos cuadrados para cada firma y la búsqueda exhaustiva en su banco. El índice efectivo de inercia sirve para predecir el movimiento observado. La inferencia no recibe la inercia ni el reloj verdaderos de la prueba. Para la ventana de 192 reportes se centra la trayectoria pronosticada en las mismas 18 muestras anteriores que el operador PMU. La entrada del localizador es $r=y-\hat a_{\hat m}s^+_{\hat m}$ en esas coordenadas. El torque puede interactuar de forma no lineal con el estado posterior a la reconexión. Por ello la señal de referencia para puntuar la separación es la diferencia entre dos ejecuciones no lineales ANDES emparejadas, con y sin torque. [Predicción implementada](../../models/reclosure_separation.py) · [Lectura y puntuación](../../cli/torque_separation_trial.py)

## Ensayo y congelación

El diseño se publicó en `4bbbf97` y el predictor ajustado en `db44083`. Se generaron 21 referencias, 19 pares independientes de calibración y 24 tríos de prueba. Cada trío contiene BUS35, BUS36 y un control sin torque que comparte con ambos el reloj, la maniobra, las condiciones previas, la inercia y las semillas de ruido. La intensidad del torque varía entre 0,075 y 0,125 pu, su duración es 24, 30 o 36 reportes y la inercia varía entre 0,95 y 1,22 veces la nominal. Los flujos corresponden a las barras 2, 5, 6, 10, 19, 22, 29 y 39. Todos los archivos se leen por separado con identificadores opacos. La asociación de cada evento con su control se revela al puntuar las predicciones selladas. [Diseño](design.json) · [Congelación del ajuste](training.json)

La regla de publicación se calibra en cada brazo mediante el mayor déficit de la barra verdadera dentro de cada par de calibración. El umbral es el valor en posición 18 de 19. Se incluyen las barras cuyo déficit cae dentro del umbral y se amplía un conjunto vacío a ambas. El objetivo de cobertura marginal por par bajo intercambiabilidad es 90 %. El error observado entre decisiones únicas se informa aparte. También se aplica intacta la regla histórica de responder con ambas barras ante la maniobra. Las cantidades primarias son aciertos top-1, decisiones únicas correctas y erróneas, cobertura de registros y de pares completos. El control sin torque mide el pronóstico de recuperación; estas pruebas presuponen que se está localizando un torque y no evalúan detección frente a operación sin torque.

## Resultado ciego de la corrección fija

El umbral se selló en `8d84998` antes de generar los 72 registros de prueba. Las predicciones se publicaron en `3b5b094` antes de puntuar. ANDES generó todos los registros programados. [Umbrales](fit.json) · [Predicciones por archivo](test_predictions.json) · [Resultados](results.json)

| Método, mismo clasificador espectral | Primera barra correcta | Únicas | Únicas erróneas | Verdad incluida | Pares completos cubiertos |
|---|---:|---:|---:|---:|---:|
| Regla histórica de dos barras | 38/48 | 0 | 0 | 48/48 | 24/24 |
| Sin sustracción, umbral recalibrado | 38/48 | 28 | 3 | 45/48 | 21/24 |
| Sustracción física | 25/48 | 5 | 2 | 46/48 | 22/24 |
| Sólo referencias de maniobra | **45/48** | 46 | 2 | 46/48 | 22/24 |
| Híbrido con peso fijo, primario | **30/48** | 7 | 1 | 47/48 | 23/24 |

La primera versión híbrida falló su objetivo de mejorar el ranking sobre el mismo panel. También pasó de 14/24 a 13/24 al releer los archivos históricos que motivaron el desarrollo. La comparación con el control sin torque explica por qué. Si $y_0$ es la trayectoria de maniobra realmente generada en el gemelo y $\hat y_0$ el pronóstico, se midió $\|y_0-\hat y_0\|/\|y_0\|$ en los 192 reportes y 32 canales centrados y escalados. La mediana del cociente fue 4,681 con física sola, 1,211 con el híbrido fijo y 0,266 con referencias solas. El clasificador habría acertado 47/48 si hubiese recibido el incremento exacto calculado restando el gemelo. Ese último cálculo utiliza información exclusiva de la evaluación. El aporte de la corrección en las referencias fue real; el peso físico fijo introdujo error en los canales que dirigían la decisión. [Comprobación numérica y relectura histórica](audit.json) · [Pronóstico y residual en el primer trío](separacion.png)

La diferencia entre 24/38 del híbrido fijo y 35/38 de las referencias ya había aparecido en calibración. Motivó un segundo método con pesos por canal ajustados exclusivamente a maniobras sin torque y con nuevos conjuntos de calibración y prueba. [Confirmación independiente de la corrección por canal](../torque_reliability_20261211/README.md)
