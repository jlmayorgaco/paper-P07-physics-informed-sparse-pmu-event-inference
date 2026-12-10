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

## Prueba prospectiva nueva

La calibración, sus 57 archivos y los umbrales se publicaron en `e7a94e4`, antes de generar la prueba. Los 36 archivos nuevos y las predicciones ciegas quedaron publicados en `ab0c6a2`, antes de puntuar. No hubo fallos de generación en calibración ni prueba. La prueba contiene doce bloques, 24 fallas y doce controles de carga. Las fuentes sorteadas fueron {2,4,8,10,20,22,24,26,28,30,32}. Las 39 candidatas permanecieron activas.

| Método en los mismos registros nuevos | Primera barra correcta /24 | Verdad en conjunto /24 | Ubicaciones únicas | Únicas equivocadas | Tamaño medio |
|---|---:|---:|---:|---:|---:|
| Firma física, amplitudes separadas | 6 | 18 | 6 | 6 | 3.00 |
| Firma nativa, amplitud fija | 16 | 22 | 2 | 0 | 3.67 |
| Firma nativa, amplitud común ajustada | 21 | 24 | 16 | 0 | 1.67 |
| Firma nativa, amplitudes por fase | **21** | **24** | **17** | **0** | **1.38** |
| Anterior + acuerdo de fases para singleton | 21 | 24 | 7 | 0 | 1.79 |
| Tensor estocástico anterior sin cambios | 16 | 22 | 9 | 0 | 2.38 |

Todos los métodos detectaron las 24 fallas y dieron cero alarmas en los doce controles. Las 17 decisiones únicas del lector principal pertenecen a nueve bloques. Los dos contextos de un bloque no son ensayos independientes. Cero errores observados en esas decisiones no establece por sí solo un riesgo de error pequeño en otra planta o en otra distribución de contingencias.

El lector de amplitudes separadas corrigió seis primeras ubicaciones que el tensor estocástico equivocó y perdió una que ese tensor acertó, con ganancia neta de cinco. El resultado anterior 6/24 del tensor estocástico pertenece a otro lote. En esta comparación el mismo tensor obtuvo 16/24. Por tanto, el contraste prospectivo correcto es **16/24 frente a 21/24** sobre los mismos archivos, y no 6/24 frente a 21/24 entre cohortes.

El umbral de amplitudes separadas fue 5.471843948416154 en unidades de diferencia de score. Se mantuvo congelado. Los siete conjuntos no únicos tuvieron dos o tres barras. La versión que exige acuerdo de fases amplió diez salidas únicas y conservó la cobertura.

## Qué causa quedó corregida

La comparación física/nativa bajo exactamente el mismo perfil de amplitudes dio 6 frente a 21 aciertos. El operador de medición es el mismo. Esto señala una limitación importante de las firmas producidas por el modelo reducido y su calibración de fuentes. La calibración nativa contiene información adicional sobre cada una de las 39 fuentes, y ese acceso debe contarse como costo del método. No demuestra que el modelo físico carezca de utilidad ni que las ocho PMU identifiquen siempre cualquier evento.

Dentro del mismo banco nativo, pasar de amplitud fija a amplitud común ajustada elevó el acierto de 16 a 21. La severidad afecta el nivel de la firma y puede desplazar una decisión hacia otra barra si se compara con amplitudes rígidas. Separar la amplitud de ambas fases conservó los 21 aciertos y redujo el tamaño medio del conjunto de 1.67 a 1.38. El ensayo confirma utilidad para los conjuntos de esta separación, sin mostrar una ganancia adicional de primera ubicación frente a la amplitud común.

La corrección aplicada es una calibración de las firmas por fuente y una eliminación explícita de amplitudes desconocidas. No cambia las ecuaciones internas del generador reducido para reproducir GENROU/AVR completos. La prueba distingue lo que el operador PMU permite recuperar con referencias calibradas del desempeño del predictor reducido actual.

## Tres errores que permanecen

Una falla real en BUS22, aislada, colocó BUS35 primera y devolvió {22,35}. La misma condición después de BUS8 colocó BUS22 primera. Su resistencia y reactancia fueron 1.0757632734000473 y 0.7243413896007496 veces los valores nominales, con duración de nueve reportes. Las dos barras comparten un subespacio del modelo de salto.

Las dos fallas reales de BUS20, aislada y después de BUS8, colocaron BUS33 y BUS34 primeras respectivamente. Ambas devolvieron {20,33,34}. Sus factores de resistencia y reactancia fueron 1.546372772152381 y 1.4554998624891975 y su duración catorce reportes. Esos sitios pertenecen al grupo estático {19,20,33,34}.

Los tres errores de ranking quedaron dentro de conjuntos que contenían la verdad. Se concentran en grupos eléctricamente ambiguos en el salto. La equivalencia instantánea no prueba que toda la dinámica sea indistinguible bajo las impedancias y estados admitidos. Hace falta una prueba de identificabilidad de la trayectoria completa o referencias que cubran esos regímenes para atribuirlos definitivamente a la ubicación de las PMU.

## Auditoría de resultados

Ejecutar `python scripts/verify_phase_location.py`. Comprueba las 39 referencias independientes y sus etiquetas, los archivos y hashes, todas las intervenciones nativas de R/X/duración, los relojes detectados, las amplitudes y los scores de las 39 hipótesis en cada archivo, los estadísticos de calibración y cada conjunto emitido. Esta auditoría y las tres pruebas de regresión pasaron. Los resultados por archivo están en `results.json`, y las amplitudes y costos completos en `test_predictions.json`.
