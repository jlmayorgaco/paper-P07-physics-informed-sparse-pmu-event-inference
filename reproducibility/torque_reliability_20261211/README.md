# Fiabilidad por canal de la predicción de reconexión

La calibración del primer ensayo favoreció las trayectorias medidas sin torque frente a mezclar una proporción fija de física. Se mantuvieron el circuito, las 21 referencias, la búsqueda de reloj e inercia, el clasificador espectral y el corte de información en el reporte 299. Cambió el peso asignado al modelo de P07 en cada uno de los 32 canales.

Para cada réplica independiente de maniobra $i$ en el nudo de inercia $j$ se reserva su trayectoria $y_i$ y se promedian las otras dos en $D_{-i}$. Tras eliminar el nivel constante de cada canal, $u_i=y_i-D_{-i}$ y $v_i=p_{m_j}-D_{-i}$. El peso minimiza el error de predicción del registro reservado

$$
w_c=\operatorname{clip}_{[0,1]}
\frac{\sum_i\langle u_{ic},v_{ic}\rangle}{\sum_i\langle v_{ic},v_{ic}\rangle}.
$$

Es el mínimo cuadrático exacto para ese canal, esas referencias y esa clase de combinaciones. Los pesos físicos variaron entre $3,90\cdot10^{-7}$ y 0,350, con mediana $4,64\cdot10^{-5}$. La fórmula primaria conservó la trayectoria física $p_m$ a cada inercia candidata e interpoló su discrepancia con los siete nudos. Si $I$ denota la interpolación y $D_j$ la trayectoria de referencia por nudo, la predicción fue $p_m+(1-w)I(D_j-p_{m_j})$. Los únicos datos de prueba usados para elegir el índice de inercia y la escala fueron los fasores anteriores a 300. [Pesos y banco](bank.npz) · [Ajuste por canal](../../models/reclosure_reliability.py)

## Resultados

Se congeló el método en `6ba5f48`, los umbrales en `0258984` y las predicciones en `bdea143`. Se usaron 19 pares nuevos de calibración y 24 tríos independientes de prueba, con las mismas distribuciones de maniobra y torque que el primer ensayo. Los 48 eventos y los 24 controles sin torque se generaron correctamente. [Diseño](freeze.json) · [Umbrales](fit.json) · [Predicciones](test_predictions.json) · [Resultados](results.json)

| Método | Primera barra correcta | Únicas | Únicas erróneas | Verdad incluida |
|---|---:|---:|---:|---:|
| Regla histórica de dos barras | 36/48 | 0 | 0 | 48/48 |
| Señal original, umbral recalibrado | 36/48 | 18 | 2 | 46/48 |
| Física sola | 28/48 | 7 | 2 | 46/48 |
| Referencias de maniobra solas | **43/48** | 43 | 1 | 47/48 |
| Corrección fija anterior | 32/48 | 19 | 4 | 44/48 |
| Fiabilidad por canal en la discrepancia, primaria | **34/48** | 7 | 1 | 47/48 |

La corrección por canal redujo el error mediano de pronóstico relativo al fondo real de la maniobra de 0,864 a 0,531 frente al híbrido fijo. Las referencias solas alcanzaron 0,176 y el clasificador aplicado al incremento medido con el gemelo acertó 48/48. Al releer el panel histórico de 14/24, la versión por canal acertó 16/24. [Auditoría de pesos, prefijo y resultados históricos](audit.json) · [Ejemplo en PMU22](separacion.png)

La parametrización introducía un error incluso cuando $w_c$ se acercaba a cero. Como función de la inercia, $p_m$ puede tener curvatura entre nudos. La diferencia entre la fórmula anterior y combinar las dos trayectorias completas es $(1-w)[p_m-I(p_{m_j})]$. El control en la calibración de este ensayo pasó de 28/38 a 35/38 al quitar ese término. Un tercer ensayo, con otras semillas y umbrales congelados por separado, comprobó esa modificación. [Confirmación de la combinación de pronósticos completos](../torque_forecast_blend_20261211/README.md)
