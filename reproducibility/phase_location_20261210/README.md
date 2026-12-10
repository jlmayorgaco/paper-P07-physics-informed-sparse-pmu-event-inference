# Diagnóstico de información PMU y error de firma

## Qué pregunta resuelve este ensayo

La prueba anterior acertó la primera barra en 6/24 con evidencia marginal, aunque sus conjuntos incluyeron 24/24. Este ensayo distingue la ambigüedad instantánea de la pérdida de información debida al predictor reducido y a su representación de severidad. Se comparan firmas con el mismo operador PMU, reloj detectado y métricas, y se evalúa después la corrección en un lote independiente.

El lector sigue usando las ocho tensiones y ocho corrientes de terminal de P07. La geometría estática de inyección compleja tiene grupos de barras indistinguibles. Esa equivalencia permite amplitudes complejas arbitrarias en un salto instantáneo. Una plantilla del transitorio completo, condicionada a una familia de fallas, puede distinguir algunos miembros. La falta de separación en el salto no demuestra ausencia de información en toda la recuperación.

## Diagnóstico retrospectivo

`development.json` conserva el análisis del lote ya puntuado `stochastic_tensor_20261210/test.zip`. Sus resultados sirven para desarrollar la corrección y no son su validación nueva.

| Método con las mismas ventanas y ponderación por fase | Primeras barras correctas /24 |
|---|---:|
| Firma nominal física, amplitudes separadas | 9 |
| Firma nativa calibrada, amplitud fija | 12 |
| Firma nativa calibrada, amplitud común ajustada | 20 |
| Firma nativa calibrada, amplitud independiente por fase | 22 |
| Evidencia estocástica anterior, sin cambios | 6 |

Estos resultados demuestran que el desempeño 6/24 no constituye un techo empírico impuesto por las ocho PMU. La comparación física/nativa cambia también el acceso a información de calibración. El banco nativo utiliza una referencia independiente en cada una de las 39 barras. La discrepancia interpolada anterior sólo usaba referencias de barras impares. Este ensayo no sostiene transferencia a barras sin etiquetas.

La comparación de amplitud fija/común/separada usa exactamente el mismo banco nativo y los mismos datos. Elimina parte de la confusión entre severidad y fuente y permite que el nivel relativo de la fase activa y la recuperación varíe entre registros. El incremento de 20 a 22 corresponde a separar amplitudes bajo la ponderación congelada. Un diagnóstico exploratorio previo sin ponderar las dos fases por su tamaño había dado 18 con amplitud común. No se debe mezclar ese número con esta ablación controlada.

## Corrección y ecuación explícita

La firma s_b tiene tres promedios de la fase activa, con duración normalizada por los dos bordes observados, y seis promedios de diez reportes de recuperación. Se resta la media prefalla y se mantienen las escalas de canal del lector anterior. Cada fase se divide por la raíz de su número de coordenadas, 96 y 192.

Para cada barra se calcula la firma física nominal f_b y se mide una referencia independiente z_b^ref. La discrepancia de sitio es d_b=z_b^ref-f_b. La firma corregida es f_b+d_b=z_b^ref. Esto equivale a calibrar por completo las fuentes conocidas. El predictor en prueba utiliza las mediciones de referencia archivadas y las ecuaciones del ajuste, sin consultar ANDES.

En cada fase p se minimiza J_bp(a)=||z_p-a s_bp||², con a>=0. La derivada se anula en a=dot(s_bp,z_p)/dot(s_bp,s_bp). El óptimo restringido y el score final son

    a_bp = max(0, dot(s_bp,z_p)/dot(s_bp,s_bp)),
    D_b = ||z_A-a_bA s_bA||² + ||z_R-a_bR s_bR||².

La solución es el mínimo global de este subproblema por amplitud. La amplitud es una variable efectiva de respuesta y no un estimador directo de R o X. La plantilla nominal y la normalización temporal aproximan la variedad de transitorios a severidades y duraciones diferentes. Su capacidad de transferencia se mide en prueba, sin actualizar la plantilla.

## Congelación y decisiones

El método, los bancos y el diseño se publicaron en `a7bda10`, antes de generar calibración. Se programaron 19 bloques nuevos de calibración y 12 de prueba. Cada bloque contiene falla aislada, la misma condición tras una carga en BUS8 y control con carga sin falla. R/X independientes varían entre .7 y 1.6 veces los nominales; duración en {9,14,19}; ruido, inercia y pequeñas perturbaciones varían por bloque. La fuente verdadera se toma entre las barras pares y las 39 compiten en inferencia.

Cada método calibra por separado la diferencia de costo entre la barra verdadera y el mínimo. Se toma el máximo de los dos contextos del bloque y el elemento 18 de los 19 máximos. El lector estocástico conserva su score de -log probabilidad y su condición de masa .95 para emitir una ubicación única. Los fallos de generación, detección o extracción reciben puntaje infinito. El conjunto de prueba contiene las barras cuya diferencia de costo no supera el umbral.

La versión guarded conserva el conjunto calibrado de amplitudes separadas. Cuando es único pero alguna fase favorece otra barra, agrega los ganadores de fase. Esa ampliación conserva la cobertura y puede reducir las decisiones únicas. La garantía conformal es marginal bajo intercambiabilidad de bloques. El riesgo de error condicionado a emitir una sola barra se informa por separado.

El ensayo estudia una sola falla en derivación con ocho flujos completos. La extensión a siete clases, instrumentos ausentes o ruido instrumental distinto requiere nueva validación.

## Reproducción

`cli/research_phase_location.py` admite freeze, fit, generate, predict, calibrate y grade. Generate y predict reciben --stage calibration o test. Se generan los archivos de prueba después de publicar los umbrales. Los procesos de inferencia bloquean importaciones de ANDES. Los hashes vinculan el código, las 39 referencias, sus etiquetas, el banco, las evidencias estocásticas y las observaciones.

`python -m pytest tests/test_phase_signature.py -q` compara la solución explícita con NNLS independiente, comprueba las restricciones de signo, el anidamiento de los ajustes y el rechazo de ventanas incompletas. Las tres pruebas pasaron.
