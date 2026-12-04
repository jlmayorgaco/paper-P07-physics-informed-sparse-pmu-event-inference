# Addendum R1 — aclaraciones de formulación

Este addendum precisa tres puntos de la formulación del manuscrito. No cambia el informe original y no afirma errores numéricos que el texto por sí solo no permite comprobar.

## 1. Dimensiones de covarianza en (12)

**Clasificación: imprecisión confirmada en la frase; no error numérico demostrado.** En PDF p. 7, §III-D, inmediatamente después de (12), dice: “All covariance dimensions follow the selected observations.” Literalmente, eso no puede describir todas las covarianzas allí escritas: (R_t) es la covarianza de las coordenadas observadas seleccionadas en (y_t), pero (P_a) vive en el espacio de estados diferenciales (x_a), y (Q_t) en el espacio de ruido de transición (w_t). Esos espacios no se reducen al número de canales PMU presentes. La siguiente frase, “Missing coordinates have no residual rows”, sí corresponde a la likelihood de observación.

Es plausible que “covariance dimensions” se refiera solo a las covarianzas de observación; en ese sentido la explicación es una omisión de precisión, no evidencia de que se hayan dimensionado mal las matrices en el solver. Recomendación: escribir que (R_t) y las filas de (r_t) siguen las coordenadas seleccionadas; (P_a) y (Q_t) siguen las dimensiones de estado y transición correspondientes. No se necesitan datos nuevos para corregir la frase.

## 2. Lados de la conmutación en el DAE y en (\mathcal H)

**Clasificación: omisión de correspondencia explícita; no error numérico afirmado.** PDF p. 3, §II-A, confirma que el voltaje archivado puede representar el punto DAE previo al switch mientras la corriente de rama usa el intervalo etiquetado posterior. El texto dice que el banco de respuestas conserva “the two report alignments”. En cambio, (12), PDF p. 7, escribe una única observación (M_t\mathcal H_{q_h(t)}(x_t,z_t)) para el reporte (t); (M_t) selecciona canales disponibles, pero la ecuación no muestra selector temporal/por canal de qué lado del switch genera cada coordenada.

La documentación de los dos alineamientos podría bastar para el **lector evaluado** si cada respuesta conserva la mezcla correcta de lado pre/post para voltajes y corrientes; esa relación no queda explícita en el texto. Para el MHE de referencia, tampoco se demuestra que una sola (\mathcal H_{q_h(t)}) codifique una observación simultáneamente mixta. Sin acceder a la implementación y los registros no concluyo que las cifras estén mal: es una brecha de especificación, no un error numérico confirmado.

Recomendación: definir un operador de observación de reporte con el modo/lado asignado a cada canal —por ejemplo, (\mathcal H_{t,j}^{-}) o (\mathcal H_{t,j}^{+})— y explicar cómo los dos alineamientos del banco implementan esa asignación en los instantes de switch. Si el muestreo del MHE siempre usa un alineamiento global homogéneo, precisar ese supuesto y justificar su compatibilidad con la convención mixta descrita.

## 3. Parámetros (\eta), y dimensiones de (C_m\beta_t)

**Clasificación: omisión de definición; no error numérico demostrado.** PDF p. 5, Tabla 2, describe (\eta) solo como parte de “network mode and physical event parameters”; PDF pp. 7–8 menciona amplitud de input incierta y acota (h) como familia, activo y tiempos de aplicación/remoción. No se da un vector completo de parámetros por clase ni sus soportes/unidades. Asimismo, en (12), (C_m\beta_t) debe tener el tamaño de (r_t), pero no se define formalmente (C_m) como selector/embedding de las coordenadas sesgadas ni se dice si (\beta_t) es constante en la ventana, por reporte o por canal. El resto del artículo acota la corrupción probada a sesgo de magnitud, con paquete disponible y ángulos preservados; esto sugiere el alcance, pero no fija dimensiones.

La falta de definiciones no prueba que los cálculos tengan matrices incompatibles: pueden estar definidas en el código o registro de parámetros no incluido en el modelo matemático del artículo. Sí dificulta reproducir e interpretar (12)–(14). Recomendación: enumerar (\eta_h) por clase con unidades, soporte/prior y si es discreto o continuo; definir (C_m\in\mathbb R^{n_{o,t}\times n_{\beta,m}}), qué filas contiene tras la máscara y (\beta_t\in\mathbb R^{n_{\beta,m}}), incluyendo su estructura temporal y qué coordenadas de magnitud altera.
