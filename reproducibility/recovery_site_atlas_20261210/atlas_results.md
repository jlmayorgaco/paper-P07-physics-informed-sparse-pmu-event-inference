# ¿Las ocho PMU distinguen el origen de una falla en barra?

Comparamos dos lectores sobre los mismos 86 registros ciegos de ANDES y con el mismo detector. El primero ajusta la dirección del salto de tensión a una de las 39 hipótesis de Kirchhoff en la conexión y el despeje. El segundo compara los fasores con una referencia etiquetada independiente por barra. Ambos consideran las 39 barras de IEEE-39. La generación usó el simulador. La inferencia recibió únicamente los registros PMU, las firmas ajustadas y el modelo estático del lector eléctrico. [Código](../../cli/research_site_atlas.py)

## Diseño y sellado

Publicamos el diseño y el algoritmo en `11ef957` antes de generar datos. Para entrenar generamos 39 fallas aisladas, una por barra, con semillas independientes, inercia nominal y ruido instrumental. Guardamos las 39 firmas en `c8bd4cc` antes de generar la prueba. El diseño distribuyó al azar los 39 sitios entre cuatro bloques de prueba. Cada sitio apareció una vez en aislamiento y una vez después de una carga en BUS8. Cada bloque añadió un control tranquilo y otro con solo la carga. Las dos realizaciones de cada sitio compartieron ruido, inercia, reloj y perturbaciones previas. El lector de prueba recibió un archivo anónimo y un índice con identificadores y hashes, sin hora de falla ni indicador de carga. Las predicciones se publicaron en `a3e1a93` antes de calificar. [Reglas congeladas](freeze.json) · [Firmas etiquetadas](atlas.json) · [Registro de predicciones ciegas](predictions.json)

El detector selecciona la mayor caída conjunta de las ocho magnitudes de tensión en todo el archivo y busca la recuperación entre 6 y 30 reportes después. Exige caída y subida de al menos 0.015 en sus magnitudes logarítmicas agregadas. El lector de firmas se ancla en la caída medida. Usa 12 reportes de referencia, tres medias de 5 reportes durante la falla y seis medias de 10 en la recuperación. Cada media contiene 32 canales de tensión y corriente en las escalas del lector histórico. Para los vectores de fase activa y de recuperación, respectivamente de 96 y 192 coordenadas, elige

$$
\hat b=\arg\min_{1\le b\le39}\left(
 \frac{\|y_A-r_{b,A}\|^2}{96}+
 \frac{\|y_R-r_{b,R}\|^2}{192}\right).
$$

Cada fase pesa lo mismo en la suma. El lector también guarda las dos elecciones por separado y la diferencia entre las puntuaciones de las dos mejores barras. La diferencia se expresa en unidades de la distancia del método. El archivo de prueba termina después de las ventanas, y el disparador busca en el archivo completo. El ensayo evalúa lectura forense. [Extractor de firmas](../../models/fault_site_certificate.py) · [Detector y comparador físico](../../models/research_switch_location.py)

## Resultado

| Condición | Fallas previstas | Detectadas | Exactas, dos saltos de tensión y Kirchhoff | Exactas, firma activa | Exactas, firma de recuperación | Exactas, ambas fases | Falsas alarmas / controles |
|---|---:|---:|---:|---:|---:|---:|---:|
| Aislada | 39 | 38 | 22 | 38 | 31 | 38 | 0/4 |
| Tras carga transitoria en BUS8 | 39 | 38 | 21 | 38 | 12 | 38 | 0/4 |

El atlas ubicó correctamente las 76 fallas que pasaron la detección. BUS39 quedó por debajo del umbral en los dos contextos. En aislamiento, las amplitudes agregadas de caída y subida fueron 0.01244 y 0.01325. Tras BUS8 fueron 0.01240 y 0.01325. Los índices de inicio y despeje medidos quedaron un reporte después de las órdenes ANDES en las 76 fallas detectadas. Los 125 archivos contienen 720 reportes de ocho PMU. Los primeros 45 reportes representan la interrupción inicial común, y los 675 siguientes contienen las ocho marcas de disponibilidad. El umbral también dejó por debajo la referencia aislada de BUS39. En entrenamiento se conocía la presencia de la falla y se usó el instante de caída medido, como se había fijado. Los 78 denominadores de evaluación sí exigen detección. [Resultados por sitio y por registro](results.json) · [Observaciones de prueba](test.zip)

La firma activa por sí sola consiguió las mismas 76 ubicaciones. La recuperación tras la carga cambió la señal lo suficiente para que, aislada como único criterio, descendiera de 31 a 12 ubicaciones correctas. Esto muestra información de sitio aprovechable en los ocho emplazamientos para esta planta y este catálogo. La comparación modifica juntos la disponibilidad de etiquetas, las variables de entrada, la duración de la ventana y el tratamiento de la amplitud. El detector eléctrico admite amplitud compleja libre. Las plantillas conservan magnitudes absolutas de las variaciones y se entrenaron y probaron con impedancia de falla fija de $0.01+j0.10$ p.u.

La conclusión está condicionada a una falla en derivación de duración fija o a los controles declarados. El atlas necesita una falla aislada etiquetada en **cada una de las 39 barras**. Las ocho ubicaciones corresponden al operador sintético de tensión y corrientes de terminales de P07. La prueba cubre cuatro realizaciones independientes de perturbaciones compartidas. Cada barra se probó en un solo bloque y ambos contextos. Un cambio de impedancia, de duración, de planta o de conjunto de PMU requiere otra validación. [Diseño de planta y etiquetas, reservado para calificación](design.json)

## Reproducción

El ejecutable `cli/research_site_atlas.py` admite las etapas `freeze`, `reference`, `fit`, `test`, `predict` y `grade`, en ese orden. Cada etapa escribe archivos nuevos y conserva el resultado anterior. Para auditar resultados existentes, los archivos ZIP contienen los fasores sin etiquetas y un índice SHA-256 por registro. Los JSON de generación contienen los hashes del archivo ZIP y del sello correspondiente. Las semillas, las versiones y el hash del caso eléctrico figuran en el diseño y el protocolo publicados. [Referencias PMU](reference.zip) · [Sello de generación de prueba](test_generation.json) · [Sello de generación de referencias](reference_generation.json)
