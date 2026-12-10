# Perfil físico iterado y ubicación conservadora

## Qué cambia

La referencia anterior interpola errores de firmas en un grafo de barra, factor de impedancia y duración. Este ensayo incorpora la optimización de parámetros físicos y estados latentes a cada explicación de fuente. Conserva el grafo eléctrico dentro del solucionador de Kirchhoff de P07 y el marco de centro de inercia. Las firmas sintéticas de calibración anteriores suministran la corrección residual fija. La inferencia usa las ocho ubicaciones PMU de P07 y sus terminales auditados.

Se evalúan las 39 barras sin cribado por ranking. Cada hipótesis tiene 52 variables continuas. Las dos primeras son log(Rf/.01) y log(Xf/.10). Las 40 siguientes perturban el estado inicial de las diez máquinas. Las diez restantes representan perturbación de flujo al despeje. Los estados iniciales tienen escalas por bloque de .008 rad, .0004 de velocidad relativa, .05 de potencia y .005 de flujo. La perturbación de flujo al despeje tiene escala .03. Los parámetros normalizados de estado tienen prior cuadrático unitario. La precisión de prior de cada log-impedancia es .25. Son elecciones explícitas del protocolo.

Las ecuaciones de Kirchhoff y swing de `CorotatingGrid` propagan el estado y sus sensibilidades. El modelo eléctrico conserva la aproximación tangente de cargas PQ de P07. La sensibilidad de R y X se calcula por diferencias centrales en coordenadas logarítmicas, mientras que las sensibilidades de los estados se propagan con los jacobianos del integrador. Se observan magnitud y ángulo de tensión y corriente, con máscara de disponibilidad. El resumen usa tres promedios durante la falla y seis después del despeje, restando la media prefalla. Cada fase se normaliza por la raíz de su número de coordenadas.

## Paso derivado y ejecutado

Para una hipótesis de barra, el residuo normalizado es r(theta). Se usa una pérdida Huber de umbral uno por coordenada más el prior cuadrático. En cada paso, w_i=min(1,1/|r_i|), H=J'WJ+P y g=J'Wr+P theta. La ecuación local es H Delta=-g.

Separando las dos variables de impedancia e de los cincuenta estados latentes n, se resuelve

    S = H_ee - H_en solve(H_nn,H_ne)
    Delta_e = solve(S, -g_e + H_en solve(H_nn,g_n))
    Delta_n = -solve(H_nn, g_n+H_ne Delta_e).

Se limita cada factor de impedancia al intervalo [.4,2.5]. Después de aplicar los límites al incremento de evento, se vuelve a calcular el incremento de estados condicionado a ese incremento. Se acepta únicamente un descenso del objetivo no lineal con paso 1 o .25. Se realizan dos iteraciones por hipótesis. Esto da un estimador iterativo verificable y un óptimo del subproblema cuadrático sin límites activos. Dos iteraciones no garantizan el mínimo global del modelo no lineal.

La duración se inicializa con los dos bordes observados. Después del ajuste se comparan también las duraciones enteras adyacentes, conservando los parámetros continuos obtenidos y agregando .01 veces el desplazamiento temporal al cuadrado. Esta es una búsqueda local discreta de duración. No es una optimización global conjunta de todos los posibles relojes del registro.

La discrepancia aprendida se interpola desde el banco anterior usando duración y media geométrica de los factores R y X. Ese banco se entrenó con X/R fijo. La extrapolación a R/X independientes es una hipótesis explícita del ensayo. Las sensibilidades del modelo físico sí permiten variar R y X por separado. Una futura calibración de discrepancias con resistencia y reactancia independientes puede cambiar esta hipótesis.

## Conjuntos y grupos

Cada método calibra su propio umbral de distancia relativa con 19 bloques nuevos. El puntaje de bloque es el máximo de los dos contextos de falla. El estadístico de orden 18 fija el umbral. Un fallo de simulación o de detección recibe infinito. La salida de un fallo de detección es una abstención sin ubicación. Un fallo numérico de alguna hipótesis física devuelve las 39 barras, conservando la incertidumbre.

Se comparan tres salidas en la misma prueba: el banco de producto anterior, el perfil físico iterado y el perfil físico con cierre de sus conjuntos por equivalencia eléctrica. La equivalencia se calcula a partir de las bases de inyección compleja del solucionador `SwitchLocation`, exigiendo distancia de Frobenius entre proyectores menor que 1e-9. El cierre añade todos los miembros del grupo de cada candidato aceptado. Aumenta o conserva la cobertura y puede aumentar el tamaño de conjunto. Un grupo instantáneo puede ser distinguible durante la recuperación. El cierre elige conservar ese grupo mientras no se valide su separación dinámica.

Las matrices S se guardan mediante sus autovalores como diagnóstico local. Contienen el prior, de modo que un autovalor positivo por sí solo no demuestra identificabilidad por las PMU. Los costos perfilados tampoco constituyen probabilidades posteriores bayesianas calibradas.

## Congelación y prueba

El método, los parámetros y el diseño se publicaron en `a4029a7`. Se programaron 19 bloques de calibración y 12 de prueba. Cada bloque tiene una falla aislada, la misma condición después de una carga en BUS8 y un control con carga sin falla. Las barras verdaderas se toman entre las pares, sin referencias propias en el ajuste del banco. R y X varían independientemente entre .7 y 1.6 veces los valores nominales. La duración varía de 9 a 19 reportes. Los bloques tienen ruido y desajuste de inercia. Los archivos de prueba se generan después de publicar los umbrales.

El generador verifica R, X, barra y duración aplicados realmente por ANDES. Los procesos de inferencia bloquean importaciones del simulador. La ejecución estudia una falla en derivación. La integración con el conteo y las siete clases sigue requiriendo otra prueba.

## Reproducción

Usar `python cli/research_physical_profile.py` con las acciones freeze, generate --stage calibration, predict --stage calibration, calibrate, generate --stage test, predict --stage test y grade. Los archivos existentes se conservan. Los coeficientes se enlazan por hash al banco `joint_discrepancy_20261210/models.npz`.

Las pruebas `python -m pytest tests/test_physical_profile.py -q` verifican el complemento de Schur contra el sistema completo, las sensibilidades iniciales y de despeje contra diferencias centrales de las trayectorias, y el rechazo de ventanas incompletas.

## Resultado prospectivo

Los coeficientes, los umbrales y los 57 archivos nuevos de calibración quedaron publicados en `5c5a32d` antes de generar prueba. Los 36 archivos de prueba programados y las predicciones ciegas se publicaron en `7f90f73` antes de puntuar. Los umbrales de distancia relativa fueron 49.902518948487625 para el método anterior y 14.024873684964106 para el perfil físico. Los valores tienen escalas distintas y se calibraron por separado.

| Métrica en la misma prueba | Banco anterior | Perfil físico | Perfil con grupos |
|---|---:|---:|---:|
| Fallas programadas | 24 | 24 | 24 |
| Registros de falla completos y detectados | 22 | 22 | 22 |
| Primera barra correcta | 8/24 | 14/24 | 14/24 |
| Verdad incluida en el conjunto | 17/24 | 21/24 | 22/24 |
| Verdad incluida entre registros completos | 17/22 | 21/22 | 22/22 |
| Ubicaciones únicas emitidas | 6 | 2 | 0 |
| Ubicaciones únicas equivocadas | 2 | 0 | 0 |
| Tamaño medio entre detecciones | 2.95 | 3.23 | 3.55 |
| Alarmas en controles de carga | 0/12 | 0/12 | 0/12 |

Los dos archivos que no completaron ANDES fueron los dos contextos de BUS34, con factores de resistencia 0.9807441415480909 y reactancia 0.7730015500666771, y duración de 19 reportes. Siguen en los denominadores de las 24 fallas programadas. Los doce controles completaron la generación. No hubo fallos numéricos de hipótesis durante la inferencia.

### Ejemplos de resolución y ambigüedad

El perfil físico emitió únicamente BUS2 en los dos contextos de una falla real en BUS2. Ambos aciertos pertenecen a un mismo bloque y no establecen por sí solos una tasa de error pequeña entre decisiones únicas. El cierre conservador amplió esas salidas a {2,30}, por la equivalencia del salto instantáneo. Esto muestra su costo en resolución.

Para BUS6, el perfil devolvió {6,31} en los dos contextos y ubicó BUS6 primera en ambos. El banco anterior devolvió {6}. Aunque las tres decisiones incluyeron la verdad en este bloque nuevo, el perfil mantiene explícitamente el rival eléctrico que había causado ubicaciones únicas erróneas en el ensayo anterior.

Una falla verdadera en BUS36 tras BUS8 recibió {22,23,35} en el perfil físico, con BUS23 primera. El cierre añadió BUS36 por el grupo {23,36} y recuperó la cobertura. Esa corrección amplía un conjunto y conserva el ranking original. El cierre no demuestra que se haya resuelto la fuente exacta.

### Qué se puede afirmar

El ajuste físico ganó seis primeras ubicaciones correctas y cuatro inclusiones de la verdad frente al banco anterior, sobre exactamente los mismos archivos nuevos. El cierre de grupos añadió otra inclusión a costa de conjuntos mayores. En todas las hipótesis físicas de calibración el objetivo descendió. Se comprobaron las restricciones de parámetros y el descenso en todas las hipótesis válidas de prueba. La comparación es emparejada y pequeña, con doce bloques, de los cuales uno no produjo observaciones completas. La evidencia apoya una mejora de este lector forense para una falla en derivación. La integración de siete clases, el uso causal online y una decisión única con riesgo condicionado controlado requieren validación adicional.

El sistema guarda los parámetros y los costos de cada una de las 39 hipótesis en `test_predictions.json`. El tensor sigue siendo un catálogo de explicaciones físicas puntuadas y conjuntos calibrados. Los costos robustos perfilados no son una probabilidad posterior ni una prueba de óptimo global.

## Auditoría de resultados

Ejecutar `python scripts/verify_physical_profile.py`. Comprueba los archivos y sus hashes, todas las intervenciones nativas de resistencia, reactancia y duración, límites y descenso de los ajustes, los umbrales por rango y todos los conjuntos publicados. También recalcula directamente el objetivo de seis ajustes de barra almacenados, incluyendo BUS6 y BUS31, desde sus parámetros y trayectorias físicas. Las tres pruebas de regresión pasaron.
