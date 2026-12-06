# Revisión del manuscrito de siete clases

**Dictamen del 5 de diciembre de 2026.** Revisión mayor antes del envío bajo el objetivo declarado por los autores. El artículo muestra que, en la planta ANDES nominal, ocho flujos fasoriales permiten localizar casi todas las fallas y aperturas. Queda por demostrar que el observador cumple las cuatro métricas y el presupuesto de alarmas en el diagnóstico conjunto de siete clases.

## Lectura del manuscrito

| Duda del lector | Cambio en el artículo |
| --- | --- |
| ¿Por qué hacen falta mediciones en varias barras? | La introducción parte de dos generadores con respuestas similares en una barra. Un segundo terminal aporta información cuando registra una diferencia a tiempo. La sección III expresa el mismo límite en las coordenadas del estimador. |
| ¿Qué aporta el observador frente a un filtro de hipótesis múltiples? | La sección II reconoce la precedencia de la comparación de hipótesis y de la sustracción de respuestas previas. El aporte específico es asociar una intervención física localizada con el estado del receptor durante la recuperación. Queda abierta la comparación con un filtro multihipótesis con las mismas siete salidas. |
| ¿Cuál de los estimadores produjo las alarmas? | En la sección III, el diagrama del ajuste local acompaña ahora la derivación del algoritmo ejecutado. El apartado bayesiano posterior identifica las incertidumbres que integraría un estimador conjunto. La minimización cuadrática resuelve la amplitud para una ventana, firma y rango fijados. |
| ¿Se evaluó una GNN? | La sección II distingue un grafo eléctrico de un grafo de interacciones aprendido entre PMU. Los dos comparadores ejecutados, ExtraTrees y la CNN espectral adaptada de Li y Wang, se describen una sola vez en la sección III. Ambos usan el catálogo físico para ubicar eventos. |
| ¿Qué se puede inferir de los datos ciber? | La sección III describe cómo se observa una pérdida, se detecta un sesgo local y se identifica el generador con los canales supervivientes. La sección IV explica por separado los errores de plazo, clase y ubicación. La intención de quien causó una interrupción no se observa en estos datos. |

## Recuento a partir de las alarmas

Se usaron el diseño y los tres archivos de predicciones por registro en [el archivo de alarmas selladas](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/blob/32a9e1f3dbda656bd3afa18ccc21eb69caeec7cf/reproducibility/andes7/clocked-alarms.zip). En cada uno de los 555 registros se emparejaron las alarmas con los eventos en orden de aparición. Se exigió detección dentro de 45 reportes y entrega antes o en 1,5 s. Entre las alarmas elegibles se eligió primero la más temprana por reporte de detección y después por hora de entrega, antes de comprobar clase y sitio. Las alarmas sobrantes cuentan como falsos positivos de la clase declarada en macro-F1. El caso mixto requiere acertar ambos sitios. El recuento reproduce las tres matrices de confusión y los resultados agregados del [archivo científico original](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/blob/32a9e1f3dbda656bd3afa18ccc21eb69caeec7cf/reproducibility/andes7/results.json).

| Método | Detectados / 510 | Familia / 510 | Diagnóstico exacto / 510 | Macro-F1 | Extras |
| --- | ---: | ---: | ---: | ---: | ---: |
| Observador físico | 441 | 424 | 413 | 0,794 | 100 |
| ExtraTrees, ajuste primario | 98 | 98 | 98 | 0,135 | 11 |
| CNN espectral, adaptación | 99 | 97 | 97 | 0,138 | 10 |

Las nueve pérdidas aisladas que quedaron sin detección a tiempo tuvieron una alarma con la PMU correcta después del plazo. En los 30 eventos mixtos hubo 20 diagnósticos exactos, cuatro clasificados como carga y seis sin emparejamiento a tiempo. Las 30 corrupciones de magnitud se localizaron a tiempo bajo el modelo nominal. Los tres métodos guardaron silencio en los 165 registros enteramente tranquilos. Eso deja fuera los intervalos de recuperación, donde también importa la frecuencia de alarmas.

## Qué falta para sostener una afirmación más amplia

El registro de cierre contiene 14 requisitos. El verificador devuelve tres cerrados, nueve parciales y dos abiertos. Las cuatro métricas primarias quedan bajo 0,96 y las 100 extras superan el máximo de siete. Los requisitos científicos conservan las clasificaciones de los autores. [Registro de cierre y evidencia pendiente](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/blob/32a9e1f3dbda656bd3afa18ccc21eb69caeec7cf/reproducibility/review_closure.json)

La comparación decisiva es prospectiva. En los 121 eventos de desarrollo con entrenamiento ampliado, ExtraTrees obtuvo macro-F1 de 0,903 con una extra y el observador obtuvo 0,814 con 21. El observador produjo más diagnósticos exactos, 99 frente a 94. Para establecer qué parte de la ventaja procede del modelo físico, los métodos deben calibrarse bajo el mismo presupuesto de alarmas y evaluarse congelados en condiciones independientes, con el reloj de entrega. Quedan pendientes los barridos controlados de parámetros de planta y la validación del modelo de error de los fasores bajo ese reloj. Antes del envío también queda por sustituir el marcador de la fotografía de Yessica.

## Comprobaciones editoriales

El paquete LaTeX compiló en una carpeta vacía. El artículo tiene 19 páginas y el suplemento matemático, tres. Las citas y referencias internas del artículo quedaron resueltas. La consulta en la copia local de Retraction Watch no dio coincidencias por título o DOI para las 28 entradas citadas. El verificador confirmó los 16 hashes protegidos, los nueve paneles de eventos y la presencia del unifilar en el PDF. La revisión visual incluyó el diagrama de decisión y las figuras de resultados a tamaño de publicación.
