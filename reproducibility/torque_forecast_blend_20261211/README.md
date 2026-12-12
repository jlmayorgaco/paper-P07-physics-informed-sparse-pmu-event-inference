# Localización de torque tras reconexión mediante dos pronósticos de la maniobra

Se estima la señal que produciría **la reconexión sin otro torque** y se resta de los fasores observados antes de clasificar la fuente. En cada registro el lector busca el cierre de LINE16–17, ajusta el estado de recuperación usando únicamente los reportes anteriores al 300 y evalúa un torque BUS35/BUS36 en la ventana registrada. El clasificador espectral y las ocho PMU son los mismos que en la prueba histórica de 14/24. Las decisiones se toman archivo por archivo, sin acceso al simulador, a la fuente verdadera ni a su gemelo.

## Corrección y contraste

Sea $P_m$ la trayectoria propia de P07 para una apertura de 24 reportes y posterior reconexión, con factor de inercia $m$. La red se resuelve con los sellos de admitancia, terminales instrumentados, balance de corriente y dinámica de máquina. Sea $D_m$ la interpolación entre las trayectorias medidas **sin torque** en siete valores de inercia. El peso $w_c$ de cada canal se obtuvo minimizando el error de predecir una réplica reservada de la maniobra con las otras dos y la física. Se usaron 21 referencias independientes. La confirmación mantiene fijos esos pesos y combina los pronósticos completos

$$
S_{m,c}=w_c P_{m,c}+(1-w_c)D_{m,c},\qquad
r_c=y_c-\hat a S_{\hat m,c}.
$$

El prefijo determina $\hat m$ y $\hat a$ por mínimos cuadrados acotados. Los 32 canales de $S$ y de $y$ se centran en las mismas 18 muestras previas a la ventana de localización. El residual alimenta el clasificador congelado de potencia relativa por frecuencia y terminal. Cada componente tiene una interpretación comprobable: un canal que asigna poco peso a la física sigue la trayectoria medida sin torque, incluso para inercias entre nudos.

La motivación fue una diferencia algebraica del ensayo anterior. Si $I$ interpola y $P_j$ denota la física en los siete nudos, combinar discrepancias como $P_m+(1-w)I(D_j-P_j)$ agrega a la fórmula anterior $(1-w)[P_m-I(P_j)]$. Ese término podía reintroducir una oscilación física fuera de fase donde las referencias ya habían detectado error del modelo. Las dos fórmulas, las referencias solas, la física sola y la señal original compitieron en archivos idénticos con el mismo localizador. [Física y primer ensayo](../torque_separation_20261211/README.md) · [Derivación de los pesos y segundo ensayo](../torque_reliability_20261211/README.md) · [Implementación final](../../cli/torque_forecast_blend.py)

## Congelación y uso

Se publicó el método y el diseño en `c4f232a`. Se calibró la regla de una o dos barras en **19 pares nuevos**, con independencia de las pruebas anteriores. Para cada par se usa el mayor déficit de la barra verdadera. Se toma el valor en posición 18 como umbral y se amplían conjuntos vacíos a ambas fuentes. Los umbrales se publicaron en `fd65da6` antes de generar los archivos de prueba. Para la confirmación se programaron **24 pares de torque**, uno por barra, cada uno acompañado de un control de la misma maniobra sin torque. Los tres comparten condición inicial perturbada, relojes, inercia y semillas de ruido. Sólo al puntuar se reúnen los archivos de un mismo trío. [Diseño congelado](freeze.json) · [Calibración](fit.json)

Desde la raíz del proyecto se puede localizar un registro P07 con este comando.

~~~powershell
python cli/localize_reclosed_torque.py registro_pmu.npy
~~~

El lector recibe una matriz NumPy de reportes por ocho flujos por cinco campos, con los ángulos, magnitudes, unidades, máscara y reloj registrados en P07. La salida indica la primera barra, las barras publicadas, el score, el umbral y la estimación realizada con el prefijo. En este estudio el score del clasificador requiere superar $0,459699$ para publicar sólo BUS35 o caer por debajo de $-0,459699$ para publicar sólo BUS36. La intensidad y duración del torque varían en prueba; se presupone su presencia en la ventana. La aplicación a archivos continuos sin segmentar requiere además el detector de eventos. [Lector para un registro](../../cli/localize_reclosed_torque.py)

## Confirmación ciega

Se generaron y leyeron los 72 archivos finales. Se sellaron sus predicciones en `b8fc15e` antes de revelar qué archivos correspondían a BUS35, BUS36 o al control sin torque. Los 24 controles se utilizaron exclusivamente para diagnóstico posterior. [Predicciones selladas](test_predictions.json) · [Resultados por brazo y bloque](results.json)

| Método | Primera barra correcta | BUS35 / BUS36 correctas, de 24 cada una | Una barra publicada | Únicas erróneas | Verdad en el conjunto |
|---|---:|---:|---:|---:|---:|
| Regla histórica tras reconexión | 37/48 | 15 / 22 | 0 | 0 | 48/48 |
| Fasores originales, umbral recalibrado | 37/48 | 15 / 22 | 22 | 3 | 45/48 |
| Sustracción física sola | 27/48 | 23 / 4 | 2 | 0 | 48/48 |
| Referencias sin torque solas | 41/48 | 21 / 20 | 32 | 0 | 48/48 |
| Pesos aplicados a discrepancias | 32/48 | 11 / 21 | 14 | 2 | 46/48 |
| **Pesos aplicados a pronósticos completos, primario** | **41/48** | **21 / 20** | **31** | **0** | **48/48** |

El primario publicó 31 ubicaciones únicas correctas y 17 pares de barras. Los siete errores de ranking quedaron en ese segundo grupo. La regla histórica conservaba ambas barras en los 48 casos. Frente al ranking sin sustracción, el método final acertó más casos en nueve pares, empató en diez y acertó menos en cinco. El contraste bilateral de signos por par da $p=0,424$. El cambio de 37 a 41 es descriptivo en este panel; el experimento ofrece una medición más directa de la separación de señales y de la resolución que se pudo publicar. Las referencias solas produjeron exactamente los mismos 48 primeros puestos y una única correcta adicional con su propio umbral. Estos datos respaldan la cancelación informada por registros de la maniobra y no aportan evidencia de superioridad del híbrido sobre las referencias de esta misma línea.

### Cuánto de la maniobra quedó y cuánto del torque se conservó

Sea $y_0$ el fasor centrado y escalado del control gemelo sin torque, $y$ el archivo con torque y $t=y-y_0$ su incremento medido. Por cada evento se calculó la fracción de fondo restante $\|y_0-\hat y_0\|/\|y_0\|$, el error relativo al torque $\|y_0-\hat y_0\|/\|t\|$ y la proyección conservada $\langle y-\hat y_0,t\rangle/\|t\|^2$. En la versión final sus medianas fueron **0,234**, **0,171** y **0,999**, respectivamente. En la física sola la primera fue 4,581; en las referencias solas, 0,233. La cifra 0,999 describe la amplitud en la dirección de la señal verdadera y admite errores en otras direcciones. Al darle el incremento del gemelo al clasificador como diagnóstico privilegiado, la primera barra fue correcta en 48/48 ocasiones. El control comparte la realización del ruido con el evento, por lo que no es una medición disponible al operar la red. La auditoría reconstruyó el pronóstico de cada registro usando únicamente los reportes 0–299. [Auditoría y cálculo retrospectivo](audit.json) · [Código de comprobación](audit.py)

![Oscilación de maniobra y señal incremental en la corriente de PMU22 para el primer BUS35 de la prueba](separacion.png)

**Relectura del panel que motivó el experimento.** En los mismos 24 registros históricos posteriores a la reconexión, el ranking pasó de **14/24 a 22/24**. Se publicaron 16 barras únicas, 15 correctas y una errónea, y ocho conjuntos de dos barras. Es una relectura retrospectiva de un régimen que ya se había inspeccionado. El único error de publicación en esa relectura ilustra la incertidumbre que persiste tras observar 31/31 decisiones únicas correctas en la prueba independiente.

El alcance es torque en BUS35/BUS36, ocho flujos PMU completos a 30 Hz y la apertura previa registrada de LINE16–17. Las 21 referencias de maniobra pertenecen a esa misma línea. Queda abierta su transferencia a otras maniobras y topologías, a relojes sin segmentar y a la decisión global entre las siete clases. El trabajo completo de esta iteración produjo 351 registros ANDES en tres cohortes con calibraciones y evaluaciones propias. El artículo principal conserva sus resultados publicados anteriores.
