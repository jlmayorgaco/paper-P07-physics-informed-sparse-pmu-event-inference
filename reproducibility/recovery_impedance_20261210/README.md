# Transferencia a dos impedancias de falla nuevas

Dos bibliotecas de firmas ya calibradas buscaron el origen de una falla en derivación entre las 39 barras de IEEE-39. La primera tenía un ejemplo nominal por barra. La segunda había observado únicamente las 20 barras impares y extrapolaba la discrepancia del modelo físico mediante el grafo. Las cuatro fuentes verdaderas de esta prueba fueron BUS12, BUS14, BUS30 y BUS36. Ninguna tenía una referencia etiquetada en el segundo lector. Los lectores recibieron los fasores anónimos de las mismas ocho PMU y conservaron sus parámetros, transformaciones, biblioteca, puntuación y umbrales.

El escenario nominal de entrenamiento usa $z_f=0.01+j0.10$ p.u. en base de 100 MVA. Dos bloques nuevos de ANDES cruzaron las cuatro fuentes con escalas 0.65 y 1.5 de esta impedancia. El primer bloque tuvo una falla aislada y el segundo una carga anterior en BUS8. Dentro de cada bloque se conservaron el reloj, el punto de operación, las perturbaciones previas, la inercia y las semillas del ruido instrumental y adicional. La auditoría del dispositivo ANDES confirmó exactamente una intervención sobre los parámetros de falla por archivo y leyó $(r_f,x_f)$ después de resolver la simulación.

| Impedancia en p.u. | Detectadas | Atlas con 39 referencias, primera / primeras dos | Híbrido con 20 referencias, primera / primeras dos |
|---|---:|---:|---:|
| $0.0065+j0.065$ | 8/8 | 2/8 · 3/8 | 4/8 · 4/8 |
| $0.015+j0.15$ | 8/8 | 2/8 · 6/8 | 4/8 · 5/8 |
| Ambas | 16/16 | 4/16 · 9/16 | 8/16 · 9/16 |

Hubo cero fallos técnicos. En los dos bloques, BUS14 ocupó el primer lugar con la impedancia pequeña. Con la impedancia grande ambos lectores eligieron BUS32. BUS14 quedó séptima en el atlas y sexta en el híbrido. En ambos bloques, BUS36 pasó de ocupar el cuarto puesto con la impedancia pequeña al primero con la grande. Las dos primeras opciones suministradas por cada lector son un ranking. Su inclusión empírica de 9/16 no constituye cobertura calibrada.

Los 16 registros contienen una falla. Este ensayo mide el efecto de una amplitud de impedancia diferente en dos bloques y cuatro fuentes. La resistencia y la reactancia se escalaron juntas, por lo que las trayectorias conservan la razón $X/R$. Los contextos pertenecen a padres distintos. El diseño no estima la tasa de falsas alarmas ni el efecto independiente de la historia de carga.

## Control retrospectivo con una amplitud positiva por sitio

Después de calificar el ensayo se repitió la lectura cambiando únicamente el ajuste de amplitud. Si $a$ y $r$ son los vectores medidos de falla activa y recuperación, se apilan como $z=(a/\sqrt{d_a},r/\sqrt{d_r})$, con las dimensiones originales $d_a,d_r$. Para cada firma $s_b$, ponderada del mismo modo, se ajusta una sola amplitud compartida entre ambas fases.

$$
\widehat{\gamma}_b=\max\left(0,\frac{z^\top s_b}{s_b^\top s_b}\right),
\qquad
J_b=\|z-\widehat{\gamma}_b s_b\|_2^2 .
$$

El lector ordena las 39 barras por $J_b$. Cada archivo usa sólo sus fasores y la biblioteca congelada. La amplitud ajustada permite comparar la forma de las señales y carece de calibración como impedancia física.

| Registros con falla | Banco | Amplitud fija, primera / primeras dos | Amplitud perfilada, primera / primeras dos |
|---|---|---:|---:|
| Impedancias nuevas | Atlas de 39 | 4/16 · 9/16 | 14/16 · 16/16 |
| Impedancias nuevas | Híbrido de 20 | 8/16 · 9/16 | 8/16 · 8/16 |
| Impedancia nominal | Atlas de 39 | 76/78 · 76/78 | 73/78 · 76/78 |
| Impedancia nominal | Híbrido de 20 | 71/78 · 76/78 | 64/78 · 67/78 |

En el estrés, las dos primeras opciones incorrectas del atlas perfilado fueron BUS23 para BUS36 y BUS2 para BUS30. En ambos casos la barra verdadera ocupó el segundo lugar, la impedancia fue la pequeña y el bloque tenía carga previa. En la cohorte nominal dos fallas quedaron sin detectar y se cuentan como errores para todos los métodos. Los ocho controles nominales siguieron sin alarmas. Entre las 38 fallas nominales de las barras pares sin referencias para el híbrido, su primera opción pasó de 33 a 27 aciertos al perfilar. Este contraste exploratorio puede orientar una prueba independiente sobre variación de impedancia y transferencia a sitios sin etiquetas. [Predicciones y resultados del control](profiled.json) · [Código para repetirlo](profile_scale.py)

## Sellado y reproducción

El diseño, las semillas, el código generador, las versiones y los hashes de las dos bibliotecas quedaron fijados en el commit `88566d0` antes de simular. El archivo anónimo, la auditoría de impedancias y las clasificaciones de 39 barras por archivo y lector se publicaron en `76cb664` antes de calificar. [Diseño](design.json) · [Auditoría nativa](generation.json) · [Registros PMU](observations.zip) · [Ranking sellado](predictions.json) · [Resultados por sitio y padre](results.json)

Desde la raíz del repositorio, `python reproducibility/recovery_impedance_20261210/verify.py` vuelve a leer los fasores, comprueba los valores de falla registrados y recalcula ambos rankings y su calificación con los modelos congelados. [Generador, lectores y calificación](../../cli/research_impedance_stress.py)
