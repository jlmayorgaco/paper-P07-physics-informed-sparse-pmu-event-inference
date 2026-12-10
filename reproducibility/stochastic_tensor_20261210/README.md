# Recuperación estocástica y evidencia marginal para el tensor

## Alcance y congelación

El método y el diseño se publicaron en `92c57ac`. Se compara el perfil físico anterior con dos lectores de evidencia marginal, con y sin recuperación estocástica. La prueba es forense y condicional a la detección de una falla en derivación. Las 39 barras compiten. Los ocho sitios de tensión son {2,5,6,10,19,22,29,39}, con las corrientes de terminal del operador auditado de P07. Dos corrientes corresponden al extremo remoto de su tensión asociada.

Hay 19 bloques nuevos de calibración y 12 de prueba. Cada bloque contiene falla aislada, la misma falla después de una carga en BUS8 y un control con carga sin falla. La fuente se toma uniformemente entre las barras pares, sin referencias propias en el ajuste de la discrepancia. R y X varían independientemente entre .7 y 1.6 veces .01 y .10 p.u. La duración se toma de {9,14,19} reportes. Se varían el ruido, la inercia y las pequeñas perturbaciones previas. Los archivos de prueba se generan después de publicar las evidencias y reglas de calibración.

## Recuperación dinámica estocástica

El estado medio se propaga mediante Kirchhoff, swing, gobernador y flujo del modelo `CorotatingGrid` de P07, con sus cargas PQ tangentes expresadas en el marco angular móvil. En la recuperación se incorpora una perturbación de torque en cuatro modos eléctricos de generadores. Es una representación de incertidumbre del predictor. El generador ANDES conserva sus perturbaciones, ruido y desajustes nativos del protocolo. Este ensayo no introduce una difusión OU verdadera como nueva excitación de planta.

Los modos son los cuatro autovectores de menor autovalor del laplaciano eléctrico de magnitudes de admitancia, reducido a los terminales de generadores mediante complemento de Schur. La perturbación de torque es U eta. Sus coordenadas tienen dinámica OU con tau=.6 segundos y desviación estacionaria .005 p.u. por coordenada. Estos valores son elecciones congeladas del ensayo.

En nudos separados cinco reportes se usa la transición exacta de OU

    eta_(j+1) = a eta_j + sigma sqrt(1-a²) xi_j,
    a=exp(-5/(30 tau)), eta_0 ~ N(0,sigma² I), xi_j ~ N(0,I).

El torque se mantiene entre nudos. Su efecto sobre la trayectoria se propaga con los jacobianos del modelo. Se usa una aproximación discreta del incremento de velocidad de swing dt U eta/M. La tensión se obtiene del balance algebraico en cada reporte. Se integran incertidumbres de 40 estados de llegada y diez perturbaciones de flujo al despeje, con las mismas escalas del lector anterior.

## Evidencia marginal

La ventana de observación tiene doce reportes prefalla y 75 después del inicio observado. El resumen tiene tres medias de cinco reportes y tres medias de veinte, en tiempos fijos. La frontera de despeje observada no define las ventanas del lector marginal. Se restan las medias prefalla, se aplican las escalas de canal y se divide por sqrt(96). Son 192 coordenadas. La covarianza base de ruido y error de resumen se supone I en estas unidades. Es un modelo de trabajo, cuya adecuación se evalúa mediante calibración y prueba.

Para una celda b,R,X,d, la media mu se calcula con la trayectoria no lineal y la corrección aprendida congelada. El modelo local de incertidumbre es

    z = mu + A a + B w + epsilon,
    a,w,epsilon independientes N(0,I).

A contiene las respuestas de llegada y despeje. B contiene las respuestas a los nudos OU. La integración gaussiana es analítica:

    C_gaussian = I + A A',
    C_stochastic = I + A A' + B B',
    log p(z|celda) = -.5[(z-mu)' C^-1 (z-mu) + logdet(C) + 192 log(2 pi)].

La incertidumbre de estados está linealizada alrededor de la trayectoria media. Esta integración es exacta para ese modelo gaussiano condicional. La media conserva la dependencia no lineal de resistencia, reactancia y duración.

Para integrar la severidad se usa cuadratura de Gauss-Legendre de tres nodos por eje, con pesos normalizados de la distribución uniforme [.7,1.6]. Se suman las tres duraciones con prior uniforme. El prior de barra es uniforme entre 39. La masa de una celda es proporcional a su verosimilitud por sus pesos de severidad, duración y barra. El tensor tiene 39 x 3 x 3 x 3 = 1053 celdas y suma uno. Su marginal de barra suma las 27 celdas de cada activo.

La discrepancia aprendida proviene del banco anterior entrenado en barras impares. Sus promedios de fase se reconstruyen como una curva a tramos para aplicar el nuevo operador temporal fijo. Se interpola por duración y media geométrica de los factores R/X. Su extrapolación a R y X independientes es una hipótesis pendiente de validar. Las probabilidades son condicionales al catálogo de una falla detectada, al modelo gaussiano y a la cuadratura. La normalización no garantiza calibración en la planta.

## Una barra o varias

Cada lector marginal calibra el puntaje -log p(barra verdadera|z). El perfil anterior calibra la diferencia entre el costo de la verdad y el menor costo. Se toma el máximo de ambos contextos por bloque y el elemento 18 de los 19 máximos ordenados. Los fallos de generación o detección reciben infinito.

El conjunto marginal incluye las barras cuyo -log posterior no supera el umbral. Si queda una sola barra con probabilidad de modelo inferior a .95, se amplía a las dos primeras. Esta ampliación conserva la cobertura del conjunto original. La variante conservadora agrega los compañeros de equivalencia del salto eléctrico, calculados por distancia de proyectores menor que 1e-9. Una falla numérica de evidencia devuelve las 39 barras y queda registrada. Una falla de detección produce abstención vacía. Un umbral infinito da un conjunto vacuo para las detecciones y no garantiza cobertura de los registros sin observaciones.

La calibración por bloques ofrece una propiedad marginal bajo intercambiabilidad. La regla de probabilidad .95 es una condición operativa del modelo. El riesgo real condicionado a emitir una sola barra se mide por separado y no se deduce del softmax ni del objetivo marginal de cobertura.

## Reproducción

`cli/research_stochastic_tensor.py` admite freeze, fit, generate, predict, calibrate y grade. Generate y predict reciben --stage calibration o test. El ajuste y la predicción bloquean importaciones de ANDES. Los coeficientes se guardan por duración, con factores de Cholesky triangulares empaquetados en float32 y medias y priors en float64. Los hashes enlazan coeficientes, protocolo y datos. El generador reutiliza la intervención nativa auditada de resistencia, reactancia y duración del ensayo físico anterior.

`python -m pytest tests/test_stochastic_evidence.py -q` comprueba la integración gaussiana contra una densidad multivariante independiente, la normalización de evidencia, la regla de masa de singleton, la covarianza positiva añadida por OU, la precisión del empaquetado y el rechazo de ventanas incompletas.
