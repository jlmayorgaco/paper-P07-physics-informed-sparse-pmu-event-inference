# Cuándo publicar BUS35 o BUS36

**En 48 registros ANDES nuevos, la regla congelada publicó 20 ubicaciones únicas y acertó las 20. En los otros 28 registros devolvió {BUS35, BUS36}.** El ranking espectral acertó 37/48 si se le obligaba a escoger. Se evalúa un torque aislado en la ventana forense o un torque posterior a la apertura y reconexión de LINE16-17, con la misma pareja de fuentes y las mismas ocho PMU de P07.

## Regla congelada y prueba

En la confirmación espectral anterior, los cuatro errores de publicación única ocurrieron después de una apertura y reconexión. Se formuló una regla para detectar esa condición usando exclusivamente los fasores previos al torque. Los valores numéricos se ajustaron con los 62 archivos de aprendizaje y calibración del primer ensayo. Se publicaron el código, el umbral, el diseño de los nuevos pares y los hashes del predictor espectral en `8c24232` antes de generar datos de confirmación. Las predicciones se sellaron en `4204213` antes de puntuar. [Protocolo y umbral](freeze.json) · [Predicciones](predictions.json) · [Resultados](results.json)

En el prefijo de reportes 122 a 278 se centran los 32 canales alrededor del primer fasor válido del prefijo, se corrigen los saltos de ángulo y se dividen por sus escalas de ingeniería. Sea $v_k$ la mediana por canal de tres reportes consecutivos, y $J=\max_k\|v_{k+3}-v_k\|_2$. En desarrollo, el mayor $J$ sin maniobra fue 3,498 y el menor con maniobra fue 130,703. Su media geométrica fijó el umbral $J_*=21,3836$. La regla sobre un archivo individual es

1. Si $J\ge J_*$ o el prefijo está incompleto, publicar las dos barras.
2. En otro caso, aplicar la regla espectral congelada a los fasores de la ventana. Publicar BUS35 si $\Lambda>0,250535$, BUS36 si $\Lambda<-0,250535$, y ambas en el intervalo restante. El código emplea los umbrales sin redondear.

La prueba incluyó doce pares nuevos con torque aislado y doce con maniobra previa. Cada par incluyó una intervención en cada fuente con el mismo reloj, intensidad, duración, inercia, condiciones previas y ruido. La clasificación del contexto utiliza sólo el prefijo PMU de ese registro. La verdad del contexto se utiliza en el informe para contar errores. El rango temporal de la maniobra y el de la consulta de torque se fijaron con el diseño. [Código de generación, lectura y puntuación](../../cli/torque_context_trial.py)

| Condición verdadera | Marcados como maniobra | Acierto al forzar una barra | Únicas sin protección (erróneas) | Únicas con protección (erróneas) | Verdad incluida con protección |
|---|---:|---:|---:|---:|---:|
| Torque aislado, 24 registros | 0/24 | 23/24 | 20 (0) | 20 (0) | 24/24 |
| Maniobra previa, 24 registros | 24/24 | 14/24 | 17 (3) | 0 (0) | 24/24 |
| **Total** | **24/48** | **37/48** | **37 (3)** | **20 (0)** | **48/48** |

El detector de contexto respondió correctamente en los 48 registros de estas dos condiciones. La expansión del conjunto retiró 17 decisiones únicas tras la maniobra. Catorce de esas decisiones antes eran correctas y tres erróneas. Los 24 pares quedaron cubiertos completos con la nueva regla. Los veinte aciertos únicos son una medición condicional de este panel estratificado. Los resultados con LINE16-17 dejan pendiente medir otras maniobras, otras líneas, ventanas sin torque y competencias con otros generadores. Este estudio conserva el ranking y evalúa una decisión de publicación. El origen después de reconexión sigue siendo una pregunta de estimación abierta.

Los tres ensayos generaron 212 registros distribuidos en 106 pares. Las tres pruebas ciegas de 32, 32 y 48 registros responden preguntas distintas. [Física, fases y recursión Haar](../torque_pairs_20261211/README.md) · [Firma espectral y transferencia al catálogo completo](../torque_spectrum_20261211/README.md)
