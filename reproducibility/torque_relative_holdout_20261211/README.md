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

## Reproducción

~~~powershell
python cli/relative_line_trial.py read registro_pmu.npy
python cli/relative_line_trial.py verify
python reproducibility/torque_relative_holdout_20261211/audit.py
~~~
