# Transferencia del cambio de referencia angular a siete clases

En diez registros nuevos de ANDES se comparó el mismo IEKF de P07 con tangente de carga fija y con tangente co-rotante. Las ocho PMU reportan tensión y corriente a 30 Hz. Cada lector recibe el archivo anónimo de 720 reportes y la red IEEE-39. Estima cuántos episodios hubo, de qué clase, en qué activo y cuándo. Los cinco escenarios de cada bloque comparten perturbaciones previas, reloj y semillas de ruido. Los dos bloques tienen semillas independientes. El segundo usa 20 % más de inercia. Ambos incluyen ruido nativo y ruido complejo adicional.

| Medida | Tangente fija | Tangente co-rotante |
|---|---:|---:|
| Eventos detectados a ±8 reportes | 12/14 | 12/14 |
| Clase correcta | 12/14 | 11/14 |
| Clase y activo correctos | 11/14 | 11/14 |
| Registros con conteo correcto | 8/10 | 8/10 |
| Declaraciones extra | 0 | 0 |
| Controles tranquilos con alarma | 0/2 | 0/2 |
| Cargas verdaderas en BUS8 localizadas | 2/2 | 2/2 |
| Declaraciones falsas de carga en BUS8 | 0 | 0 |

| Clase verdadera | Fija, clase y activo correctos | Co-rotante, clase y activo correctos |
|---|---:|---:|
| Falla en barra | 1/2 | 2/2 |
| Apertura de línea | 2/2 | 2/2 |
| Pulso mecánico de generador | 0/2 | 0/2 |
| Escalón de carga | 2/2 | 2/2 |
| Pérdida de PMU | 2/2 | 2/2 |
| Pulso mecánico con pérdida de PMU | 2/2 | 1/2 |
| Sesgo de sensor | 2/2 | 2/2 |

La tangente co-rotante corrigió la localización de una falla en BUS35 posterior a una carga en BUS8. El lector fijo la había situado en BUS23. En el mismo bloque el lector co-rotante atribuyó el evento mixto a la pérdida de PMU19 y omitió el pulso simultáneo en el generador de BUS38. Ambos lectores pasaron por alto los dos pulsos de BUS35 posteriores a la apertura de la línea 16–17. Cada perturbación física y cada intervención en un instrumento permanecen en el denominador del diseño. Hubo cero fallos de generación y lectura.

Hay dos ejemplos por clase y dos bloques independientes. La falla de BUS23 pertenece al bloque con inercia nominal y la de BUS35 al de inercia elevada. La prueba permite detectar regresiones concretas y fija su denominador. Una estimación poblacional del rendimiento por clase o una atribución al cambio de inercia requiere más bloques y un diseño cruzado.

## En qué etapa se pierden los torques

Después de puntuar el ensayo se inspeccionaron los candidatos temporales de los dos pulsos omitidos y del mixto que perdió la clasificación.

| Episodio | Reporte de la orden | Tiempos candidatos para la fuente correcta, tangente fija | Tiempos candidatos para la fuente correcta, tangente co-rotante |
|---|---:|---|---|
| Torque en BUS35 tras apertura, bloque 0 | 432 | 186 y 287 | 186 y 287 |
| Torque en BUS35 tras apertura, bloque 1 | 393 | 191 y 287 | 191 y 287 |
| Torque en BUS38 con pérdida de PMU19, bloque 1 | 227 | 228 y 582 | 250 y 582 |

Los dos pulsos de BUS35 quedaron fuera de las ventanas seleccionadas en ambos lectores. En el evento mixto, el lector fijo situó BUS38 en 228 y obtuvo el primer puesto con +70.75 unidades de log-peso frente a la continuidad. El lector co-rotante desplazó la primera ancla de 228 a 255 y evaluó BUS38 en 250, veintitrés reportes después de la orden. Cayó al puesto 14 con −121.14 frente a la continuidad. La pérdida de PMU19 sí se observó. Ninguna de esas tres omisiones permite saber cómo habría puntuado la hipótesis física con el reloj correcto. La auditoría vuelve a ejecutar los mismos lectores, verifica sus llamadas frente al sello previo y extrae rango y diferencia de log-peso frente a la hipótesis nula y la ganadora. [Auditoría por ventana](diagnostic.json) · [Reproducir la auditoría](inspect_misses.py)

## Rastro de evidencia

El commit `c145ac5` fijó el algoritmo, semillas, horarios, reglas de asociación y denominadores antes de generar las diez observaciones. El commit `74c4f3e` publicó las observaciones anónimas y los pronósticos de los dos lectores antes de ejecutar la calificación. El programa de inferencia bloquea la importación de ANDES. [Diseño](design.json) · [Índice de observaciones](observations.json) · [Fasores](observations.zip) · [Pronósticos sellados](predictions.json) · [Resultados por bloque y evento](results.json) · [Programa del ensayo](../../cli/research_seven_transfer.py)

Desde la raíz del repositorio, `python reproducibility/recovery_seven_transfer_20261210/verify.py` comprueba las huellas y recalcula el resultado de las predicciones selladas en una carpeta temporal. Con `--replay` ejecuta además ambos lectores sobre los diez archivos y compara las llamadas completas. La regeneración de ANDES requiere el entorno nativo de P07 y el diseño sellado.
