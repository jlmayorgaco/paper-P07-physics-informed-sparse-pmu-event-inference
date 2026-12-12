# Torque en BUS35 o BUS36 con una línea excluida del ajuste y pérdida de PMU29

**Pregunta.** Cuando se reconecta LINE6–7, o se pierde PMU29 durante el torque, ¿cuántas localizaciones adicionales aporta la física a un lector que tiene referencias de otras líneas? La prueba admite un torque en BUS35, un torque en BUS36 o ausencia de torque. El lector busca el inicio en los reportes 300–405 de un archivo individual. Desconoce la línea abierta, el instante de cierre, la inercia, la severidad, la duración y el control gemelo. Esta evaluación especializada mide ubicación, detección de torque y su asociación con pérdida instrumental. [Diseño](design.json) · [Método congelado](method.json)

## Qué se excluyó y qué se emparejó

Los ejemplos para aprender firmas, recuperación y ruido correspondieron a operación sin apertura previa y a aperturas de LINE16–17, LINE21–22 y LINE28–29. Los umbrales se calibraron en esas condiciones con otros bloques. El único dato específico de LINE6–7 disponible para el componente físico fue la red estática, que incluye sellos y terminales de todas las líneas candidatas. Los dos errores históricos motivaron la elección del dominio de prueba.

En cada bloque se sortean el estado previo, la inercia (0,95–1,22 veces el valor nominal), el ruido fasorial, el instante y la amplitud de torque (0,075–0,125 pu), y el reloj del hueco. Se cruzan dos contextos de red por tres intervenciones (BUS35, BUS36 y control sin torque). Una vista contiene las ocho PMU. La otra usa la pérdida instrumental de P07 en PMU29 durante 24–42 reportes, empezando entre cinco reportes antes y cinco después del instante programado. El control sin torque recibe el mismo hueco para que la pérdida sola no revele torque. Las dos vistas comparten la trayectoria de ANDES. La estimación usa las muestras de PMU29 anteriores y posteriores a su pérdida. [Generación y operador de máscara](../../cli/heldout_line_plant.py)

| Cohorte | Bloques independientes | Trayectorias ANDES programadas | Vistas PMU programadas |
|---|---:|---:|---:|
| Ajuste | 18 | 108 | 216 |
| Calibración | 19 | 114 | 228 |
| Prueba reservada | 24 | 144 | 288 |

## Cuatro estimadores sobre los mismos reportes

1. **Referencias.** Un control sin torque en cada triplete de ajuste permite identificar la respuesta incremental por fuente y duración. Se aprende la dependencia con la inercia por regresión regularizada. Ocho componentes de las recuperaciones de otras líneas forman una base \(B\). Cuando el prefijo PMU muestra una apertura y un cierre separados por 24 cuadros, el lector ajusta los coeficientes de \(B\) al prefijo y pronostica la continuación sin torque. Si la maniobra no se detecta, toma el incremento de fondo como cero.
2. **Añadir física al fondo.** El salto observado se compara con los saltos que predice la red para cuatro líneas. A \(B\) se le añaden tres trayectorias de la línea inferida que produce P07 con distintas inercias. Un tramo reservado al final del prefijo estima el peso \(\lambda\in[0,1]\) de esa ampliación. Se reajusta en el prefijo completo y se resta \((1-\lambda)\hat y_{\rm ref}+\lambda\hat y_{\rm ampliada}\). Un peso pequeño indica que el tramo previo aportó escaso respaldo a la ampliación física.
3. **Añadir física al torque.** El pronóstico de fondo usa referencias. Se regulariza la pendiente de inercia de la firma hacia la que predice la dinámica de máquina en BUS35 o BUS36. El brazo de referencias usa idéntica regresión y fuerza de regularización con centro cero.
4. **Híbrido primario.** Aplica ambas modificaciones. Referencias e híbrido reciben los mismos canales y usan umbrales calibrados por el mismo procedimiento. [Implementación](../../models/heldout_line_torque.py)

Para una fuente y duración, sea \(x_i=(M_i-1.085)/0.135\), con \(M_i\) el multiplicador de inercia, y \(g_i\) la traza normalizada a 0,10 pu. El estimador de sensibilidad y el pronóstico son

$$
\hat b=\frac{\sum_i (x_i-\bar x)g_i+3b_0}{\sum_i(x_i-\bar x)^2+3},
\qquad \hat g(x)=\bar g+(x-\bar x)\hat b .
$$

Se usa \(b_0=0\) en referencias y \(b_0=(g_{\mathrm{fís},1.22}-g_{\mathrm{fís},0.95})/2\) al incorporar física al torque. Durante la lectura se marginalizan alternativas de inercia, duración, amplitud e inicio. Los canales disponibles en dos reportes sucesivos determinan la innovación temporal \(e_k=r_k-0.65r_{k-1}\). Tras recuperarse una PMU hacen falta dos muestras consecutivas para formar esa diferencia. Con \(O_k\) las coordenadas válidas, la contribución de una firma de innovación \(\tilde g\) frente a ausencia de torque es

$$
\ell(\tilde g,a)=\sum_k\left[
a\,\tilde g_{k,O_k}^\top R_{O_kO_k}^{-1}e_{k,O_k}
-\tfrac12a^2\tilde g_{k,O_k}^\top R_{O_kO_k}^{-1}\tilde g_{k,O_k}
\right].
$$

Se invierte la covarianza marginal de los canales presentes. Con la misma disponibilidad para los rivales, sus normalizadores gaussianos se cancelan. La decisión de fuente usa la diferencia de log-evidencias marginales y la detección se calibra contra controles sin torque. Un hueco cercano a un torque declarado produce la etiqueta mixta con la PMU observada. [Regla y evaluación](../../cli/heldout_line_trial.py)

## Qué se fijó antes de probar

El diseño quedó publicado en b8a2f46 y el método y sus coeficientes en cd4b1ad antes de generar la calibración. Por brazo y condición de disponibilidad se usa el estadístico de orden 18 entre 19 máximos de déficit por bloque para publicar una o dos barras. Para la detección se usa el mismo rango en los máximos de los controles. Se compara el primer puesto incluso si no se supera el umbral de detección y se informa aparte lo que se publicó. La transferencia a una línea excluida cambia la distribución de calibración.

El contraste primario combina los **dos fallos que motivaron el estudio**, LINE6–7 con las ocho PMU y torque aislado con hueco en PMU29. Son cuatro torques por bloque, 96 en total. Se informan además la condición con ambas dificultades y el control aislado sin hueco. Se declara ventaja en ranking sólo si la diferencia neta es positiva y el contraste bilateral de signos por bloque tiene \(p<0.05\). El intervalo descriptivo del cambio usa remuestreo de los 24 bloques. Gemelos y vistas de un mismo bloque comparten ruido. La exactitud conjunta exige detección, inicio a ocho reportes, clase, barra y PMU correcta cuando corresponde.

## Reproducción

Los umbrales se publicaron en c60c9e6 antes de generar la prueba. Se generaron 108/108 trayectorias de ajuste, 111/114 de calibración y 144/144 de prueba. Tres simulaciones de un bloque de calibración fallaron y se contabilizaron con déficit infinito, sin reemplazarlas. Las predicciones ciegas se publicaron en 33c9ed0 antes de puntuar.

| Condición | Referencias, primera barra | Física sólo en fondo | Física sólo en torque | Híbrido | Híbrido, diagnóstico conjunto |
|---|---:|---:|---:|---:|---:|
| LINE6–7, ocho PMU | 26/48 | 24/48 | 29/48 | 25/48 | 2/48 |
| Aislado, hueco PMU29 | 26/48 | 26/48 | 26/48 | 26/48 | 2/48 |
| LINE6–7, hueco PMU29 | 26/48 | 25/48 | 29/48 | 24/48 | 1/48 |
| Aislado, ocho PMU | 26/48 | 26/48 | 26/48 | 26/48 | 4/48 |

En las dos condiciones primarias, referencias acertó 52/96 y el híbrido 51/96. El cambio fue −1,04 puntos porcentuales con intervalo de remuestreo del 95 % de −11,46 a +8,33 y contraste de signos por bloque de 1,00. Hubo 23 falsas alarmas de torque en los 48 controles del híbrido frente a 9 con referencias. El híbrido publicó 23 decisiones únicas en los 96 torques y erró 11. Los ángulos absolutos del registro pesaron tanto en la verosimilitud que se confundieron reloj y fuente. Incluso al sustraer el control gemelo, la firma híbrida sólo clasificó 27/48 torques en LINE6–7 con ocho PMU. Los fallos de reloj observados previamente en calibración motivaron un sucesor de métrica angular relativa, congelado antes de puntuar este lote. [Resultados](results.json) · [Auditoría](audit.json) · [Réplica independiente](../torque_relative_holdout_20261211/README.md)

~~~powershell
python cli/heldout_line_trial.py read registro_pmu.npy
python cli/heldout_line_trial.py verify
python reproducibility/torque_line_holdout_20261211/audit.py
python -m pytest -q tests/test_heldout_line_torque.py
~~~
