# Revisión externa final de lectura

## Resolución posterior del autor, 4 de diciembre

Se conserva abajo el informe tal como se recibió. Sus dos advertencias
editoriales ya se atendieron: `sections/primary_results.tex` define la
elegibilidad con el reporte declarado y el retorno medido, ambos con el
borde inclusivo de 1,5 s; `sections/primary_latency.tex` separa el horizonte
observado del retraso restante. La tabla de referencia usa
“network-response banks” y “response-bank observer”; los comparadores se
denominan pipelines. Esta nota cierra esas ambigüedades de lectura, no los
requisitos científicos pendientes. La revisión de trazabilidad posterior
está en `FINAL_REVIEW_TRACEABILITY_20261204.md`.

## Dictamen de lectura

El hilo principal se sigue: el artículo define siete etiquetas, deriva una formulación finita de referencia y especifica por separado el observador determinista que generó las métricas. No encontré una contradicción que atribuya los resultados del observador al MHE/MAP, ni una afirmación de optimalidad. La tabla de correspondencia, el algoritmo 1 y la discusión hacen explícita esa limitación. Los puntos pendientes son de precisión editorial; ninguno cambia el dictamen científico.

## Hallazgos concretos

### WARN — La marca temporal que determina el plazo necesita una frase operativa

`sections/narrative_problem.tex:27–35` fija el plazo de 45 informes y distingue el instante del último informe usado del retorno de la decisión. `sections/primary_results.tex:16–24` dice que el plazo de 1.5 s incluye procesamiento y cola, pero no especifica en ese pasaje cuál de esos dos instantes se usa para declarar una detección elegible. Más adelante, `sections/primary_results.tex:151–156` dice que la exposición de recuperación usa el último informe recibido, no una marca absoluta de estación de trabajo. No es necesariamente una contradicción: pueden ser relojes distintos para métricas distintas; el lector, sin embargo, no puede reconstruirlo con certeza para la métrica principal.

**Aclaración suficiente:** indicar que la elegibilidad principal usa el tiempo de retorno medido desde la llegada causal del informe, y que la marca del último informe se reserva para reconstruir la exposición de recuperación; o describir la regla real si difiere. El criterio queda autosuficiente si define inicio, instante de entrega y borde inclusivo del plazo en una oración.

### WARN — Dos nombres aislados no identifican el objeto por sí mismos

En la tabla `tables/generated/reference_implementation_map.tex:9–13`, “Native event banks” y “measured reader” no se definen en el texto inmediato. El lector puede inferir que son las rutas de respuesta físicas del observador compuesto, pero “native” también puede significar código nativo o respuesta original; “reader” no es el nombre usado para los tres comparadores en `sections/primary_results.tex:5–7`. La misma etiqueta “three readers” aparece en el pie de `sections/primary_results.tex:135–141`.

**Aclaración suficiente:** reemplazar por “network-response banks”/“response-bank observer” y “pipelines” en tabla y pie, términos ya usados en el manuscrito. Es una corrección de nomenclatura, no una disputa sobre qué ejecutó el experimento.

## Dimensiones verificadas

| Dimensión | Estado | Evidencia y criterio |
|---|---|---|
| Promesa y alcance | PASS | `sections/focused_intro.tex:42–64` promete las siete clases y separa formulación de algoritmo evaluado; no atribuye optimalidad al observador. |
| Sección III y reproducibilidad conceptual | PASS | `sections/atlas_method.tex:324–376`, `397–434` y `sections/executed_observer.tex:154–195` distinguen MAP/evidencia, scores perfilados, compuertas, arbitraje y reglas de publicación. El solver lineal verifica la especialización gaussiana, no la evaluación de siete clases (`atlas_method.tex:328–336`; tabla en `reference_implementation_map.tex:13`). |
| Siete clases | PASS | Las etiquetas 1–7 están definidas en `sections/narrative_problem.tex:16–25`; la ruta y actualización por clase están resumidas en `tables/generated/reference_implementation_map.tex:26–32`. La clase 8 está explícitamente fuera de evaluación. No observé contradicción en las etiquetas mixtas. |
| Optimalidad/MHE | PASS | `sections/atlas_method.tex:371–376, 418–422` y `sections/closing_discussion.tex:4–16` niegan que las métricas sean una solución óptima o una comparación superior a MHT/GLRT emparejados; identifican el estimador integrado como trabajo pendiente. |
| Figuras y topología | PASS | La figura de eventos conserva paneles 0–8 y el pie (`narrative_problem.tex:4–14`) distingue trazas, máscara ilustrativa y clase desconocida. El unifilar muestra buses, ramas candidatas y los ocho canales; el pie y el conjunto `{2,5,6,10,19,22,29,39}` concuerdan (`narrative_problem.tex:87–100`). La figura de método identifica feedback y aclara que sus puntos son de reloj de medición, no tiempos de cómputo (`atlas_method.tex:17–26`). |

## Pregunta de lector que queda abierta

Para reproducir la puntuación principal: ¿el instante de publicación usado para el emparejamiento uno-a-uno es el retorno de cómputo medido en pared o el índice/tiempo del último informe consumido? Una sola definición en el contrato de entrega resolvería la única ambigüedad con impacto directo en la lectura de resultados.
