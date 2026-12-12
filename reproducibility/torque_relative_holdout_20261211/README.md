# Localización de torque con ángulos relativos y máscara de PMU observada

En la calibración del [primer ensayo de línea excluida](../torque_line_holdout_20261211/README.md), numerosos torques se ubicaban en el último instante permitido por el barrido. La integral de una pequeña desviación de frecuencia produce una rotación angular común durante y después del pulso. Esa rotación puede contener evidencia de que hubo un desequilibrio, pero por sí sola aporta poca información para elegir entre dos generadores. Al permitir una rotación común desconocida en cada innovación, los 74 torques de calibración con ocho PMU y observación disponible quedaron a ocho reportes o menos de su inicio real con el lector de referencias. Este resultado se usó para desarrollar la corrección.

## La corrección en una ecuación

Sea \(O\) el conjunto de canales válidos en dos reportes consecutivos y \(W=(R_{OO})^{-1}\) su precisión marginal. Sea \(q_O\) el vector que una rotación de un radián añadiría a los canales observados. Por sitio tiene componentes proporcionales a \((0,1,0,180/\pi)\) antes del escalado instrumental. Para un residuo \(v=e-a\tilde g\), puede despejarse el desplazamiento angular \(\gamma\) que mejor explica la parte común de la medición.

$$
\hat\gamma={q_O^\top Wv\over q_O^\top Wq_O},\qquad
\min_\gamma (v-\gamma q_O)^\top W(v-\gamma q_O)
=v^\top\left(W-{Wq_O q_O^\top W\over q_O^\top W q_O}\right)v .
$$

La matriz entre paréntesis sustituye a la precisión del primer estimador en la comparación de firmas. Si el patrón de reporte cambia, se vuelve a seleccionar la submatriz de covarianza antes de invertir y proyectar. Un canal ausente no aporta un fasor cero. La resta elimina una sola dirección de referencia angular y conserva los desfases entre terminales, las magnitudes y el retorno de PMU29. Es el ajuste exacto de esa variable angular para una innovación con métrica fija. [Implementación](../../models/relative_line_torque.py) · [Pruebas de invariancia y disponibilidad](../../tests/test_heldout_line_torque.py)

## Ensayo prospectivo

Se conservó el banco ajustado exclusivamente a eventos aislados y a LINE16–17, LINE21–22 y LINE28–29. El ensayo añade 19 bloques nuevos de calibración con esas tres líneas y 24 bloques de evaluación con LINE6–7 y eventos aislados. Cada bloque contiene un BUS35, un BUS36 y un control sin torque para cada contexto, con vistas completas y con pérdida temporal en PMU29. Dosis, inercia, ruido y reloj se comparten dentro de cada bloque. La línea abierta se infiere del prefijo. Los dos generadores y la ventana amplia son parte del contrato de consulta. El lector utiliza las cuatro coordenadas fasoriales de P07 por instrumento y la disponibilidad. El simulador se bloquea en el proceso de predicción.

**Comparación principal.** Ambos brazos usan la nueva métrica angular y el mismo registro. Referencias utiliza trayectorias y sensibilidad a inercia aprendidas en los dominios de ajuste. El híbrido añade trayectorias físicas de la línea inferida al pronóstico de recuperación y una pendiente física al modelo de torque. Las dos ablaciones intermedias incorporan una de esas dos modificaciones. Para identificar el efecto de la referencia angular se congelaron también los dos controles con la métrica absoluta y umbrales recalibrados en los mismos bloques. El contraste primario usa 96 torques, correspondientes a LINE6–7 con ocho PMU y a torque aislado con hueco en PMU29. La combinación de ambos retos es una evaluación adicional.

El criterio registrado exige una diferencia positiva en primeras barras y \(p<0.05\) en el contraste bilateral de signos sobre los 24 bloques. La pérdida temporal se aplicó también a los controles sin torque. Las decisiones únicas se cuentan sólo cuando el lector detecta torque y emite un único generador. El diagnóstico conjunto exige además acertar el reloj dentro de ocho reportes y, en el mixto, asociar el hueco con el instrumento correcto. Cambian las semillas entre ajuste, calibraciones y pruebas. [Método y diseño congelados](method.json)

## Prueba ciega y decisión

El método se publicó en f3086a5 y los umbrales en 3f216b2 antes de generar la prueba. Las predicciones se sellaron en a03cb83 antes de puntuar. En calibración se generaron 111/114 trayectorias. ANDES falló en un triplete y se conservaron sus déficits infinitos en el cálculo por bloque. En prueba se generaron y procesaron las 144/144 trayectorias y sus 288 vistas. La auditoría reprodujo las decisiones relativas con valores NaN en todos los canales ausentes de las 144 vistas con hueco. [Calibración](calibration.json) · [Predicciones](test_predictions.json) · [Resultados](results.json) · [Auditoría](audit.json)

| Condición de prueba | Referencias | Referencias con física del fondo | Referencias con física del torque | Híbrido | Control con referencias y ángulos absolutos |
|---|---:|---:|---:|---:|---:|
| LINE6–7, ocho PMU | **44/48** | 32/48 | 41/48 | 31/48 | 23/48 |
| Torque aislado, hueco PMU29 | **45/48** | 45/48 | 41/48 | 41/48 | 21/48 |
| LINE6–7, hueco PMU29 | **44/48** | 31/48 | 40/48 | 31/48 | 23/48 |
| Torque aislado, ocho PMU | **46/48** | 46/48 | 41/48 | 41/48 | 21/48 |

La tabla cuenta primeras barras, incluidas las decisiones con dos candidatas. En los dos regímenes primarios, el cambio del híbrido frente a referencias fue **−17/96**, equivalente a −17,7 puntos porcentuales. Ganó en dos bloques, empató en seis y perdió en dieciséis. El contraste bilateral de signos dio \(p=0.00131\), y el intervalo descriptivo del 95 % por remuestreo fue de −25,0 a −9,4 puntos. El control de referencias pasó de 44/96 primeras barras con ángulos absolutos a **89/96 con la proyección angular**, sobre exactamente los mismos registros. Los coeficientes de las firmas son idénticos en ese contraste.

| Decisión en los dos regímenes primarios | Referencias relativas | Híbrido relativo |
|---|---:|---:|
| BUS35 y BUS36 correctas, de 48 por fuente | 46 y 43 | 35 y 37 |
| Torque detectado | 96/96 | 96/96 |
| Inicio, clase y fuentes correctos | **89/96** | 67/96 |
| Una barra publicada | 33/96 | 55/96 |
| Únicas erróneas | **1/33** | 13/55 |
| Verdad dentro del conjunto publicado | 95/96 | 83/96 |
| Falsas declaraciones de torque en controles sin torque | **0/48** | 19/48 |

**Qué falló en la transferencia física.** El selector por salto identificó LINE6–7 en los 48 torques con vistas completas. Aun así, al incorporar las trayectorias físicas al fondo, la mediana de la norma del error de recuperación relativa a la norma del torque pasó de 1,01 a 1,43 en la métrica de innovaciones proyectadas. En la métrica fasorial escalada previa a la proyección pasó de 0,184 a 0,233. El peso mediano elegido en el prefijo fue 0,168. El ajuste de prefijo podía favorecer una trayectoria cuya continuación en el intervalo de torque era peor. Al sustraer el gemelo exacto con ruido compartido como diagnóstico privilegiado, la firma empírica clasificó 46/48 casos y la firma con pendiente física 41/48. Las dos ablaciones permiten localizar pérdidas tanto en el fondo como en la firma de torque. [Errores y conteos por condición](results.json) · [Diagnóstico en la métrica de decisión](audit.json)

**Los dos errores históricos.** El lector de referencias situó ambos torques en BUS35 y en su inicio verdadero, el reporte 330. Tras LINE6–7 publicó sólo BUS35. En el mixto identificó PMU29, puso BUS35 primera y conservó \(\{35,36\}\). El híbrido también puso BUS35 primera en ambos y conservó las dos barras. Se trata de una relectura retrospectiva de los archivos que motivaron la investigación. La figura muestra las superficies temporales del híbrido, antes y después de proyectar el ángulo común, con la escala vertical relativa al máximo de cada panel. [Relectura individual](audit.json) · [Código de la figura](clock_figure.py)

![Cambio del instante preferido del híbrido al pasar a ángulos relativos en los dos archivos históricos](reloj_bus35.png)

**Decisión de uso.** Para la consulta BUS35/BUS36 bajo estas condiciones, la salida recomendada es la del brazo de referencias con ángulos relativos y máscara por reporte. La proyección usa la simetría física de referencia angular, mientras que el pronóstico de la maniobra y las firmas provienen de las referencias de ajuste. La mejora siguiente a someter a prueba es seleccionar el modelo de fondo por error de *continuación* en líneas completas dejadas fuera durante desarrollo. Así se evalúa directamente el horizonte donde se localizará el torque. Para una réplica de esa regla se debe reservar otra línea y congelar el criterio antes de leer sus eventos.

## Reproducción

~~~powershell
python cli/relative_line_trial.py read registro_pmu.npy
python cli/relative_line_trial.py verify
python reproducibility/torque_relative_holdout_20261211/audit.py
~~~
