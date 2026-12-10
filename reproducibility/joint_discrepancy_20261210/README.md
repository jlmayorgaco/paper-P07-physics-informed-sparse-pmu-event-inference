# Corrección conjunta de barra, impedancia y duración

## Diseño

La congelación original es `cc6a939`. Se programaron 80 referencias, 57 archivos de calibración y 36 de prueba nuevos. El ajuste utiliza sólo las veinte barras impares y cuatro esquinas de factor de impedancia y duración. Calibración y prueba reservan las diecinueve barras pares y condiciones intermedias. Las 39 barras compiten en cada lectura.

La impedancia es Z = s(0.01+j0.10) p.u. La relación X/R se conserva. Las referencias usan s en {0.5,2} y duración en {9,24} reportes. La grilla física incorpora s=1 y duración=15. Los bloques independientes de calibración y prueba toman s uniforme en [0.6,1.8], duración entera uniforme entre 10 y 23, barra par uniforme, ruido y desajuste de inercia. Cada bloque contiene una falla aislada, la misma condición tras una carga en BUS8 y un control con carga en BUS8. Los contextos emparejados comparten parámetros y ruido. Se usan 19 bloques de calibración y 12 de prueba.

## Solución explícita

Cada celda (barra, factor, duración) tiene una firma física de 288 coordenadas. Se usan tres promedios de la fase activa y seis de la recuperación. Los datos se alinean a los instantes de conexión y despeje observados. Se resta la mediana prefalla y se conservan las escalas de canal anteriores. Las cuatro variables por instrumento son magnitud y ángulo de tensión y corriente. Las ocho ubicaciones son {2,5,6,10,19,22,29,39} con el operador de terminales de P07.

Los pesos eléctricos son w_ij=(|Y_ij|+|Y_ji|)/2. El laplaciano eléctrico se divide por su diagonal media. El laplaciano del producto es

    L = L_E ⊗ I_9 + I_39 ⊗ (L_s ⊗ I_3 + I_3 ⊗ L_d).

Los laplacianos de condiciones son caminos de tres puntos con pesos unitarios. El orden de las 351 celdas es barra, factor, duración. En las referencias A, el error de la física es d_A=z_A-f_A. La energía de Dirichlet tiene derivada L_UU d_U+L_UA d_A. Igualarla a cero entrega

    d_U = -solve(L_UU, L_UA d_A),     firma corregida = f+d.

El mínimo es único cuando cada componente contiene una referencia. Suponer que el error real es suave en ese producto es una hipótesis que se contrasta con archivos nuevos.

## Regla para una o varias barras

La distancia por celda suma el error cuadrático medio de cada fase y 0.01 veces el error de duración en reportes al cuadrado. Se toma el mínimo sobre las nueve condiciones de cada barra. En cada archivo positivo de calibración, el puntaje es la distancia de la verdad menos la menor distancia de las 39 barras. Cada bloque conserva el máximo de sus dos contextos. El umbral q es el elemento 18 de los 19 puntajes ordenados. Los fallos de generación, detección o extracción reciben infinito.

En prueba se publica C={b: D_b-min_j D_j <= q}. Una barra significa ubicación única. Varias indican ambigüedad. Un fallo de detección emite conjunto vacío. Si q es infinito, las detecciones devuelven las 39 barras y la calibración pierde utilidad. En ese caso, las abstenciones de detección impiden atribuir cobertura de extremo a extremo a la regla vacua.

Con umbral finito y bloques intercambiables, el argumento de rango conformal controla marginalmente el error simultáneo de los dos contextos al 10 %. El estudio debe informar cobertura, tamaño, decisiones únicas equivocadas, fallos de detección y falsas alarmas. Las distancias del tensor carecen de interpretación como probabilidades bayesianas.

## Ejecución

El programa es `cli/research_joint_discrepancy.py`. Sus acciones son freeze, generate, fit, predict, calibrate y grade. Generate y predict reciben --stage train, calibration o test según corresponda. Se ajusta y calibra antes de generar prueba. Los procesos de ajuste y predicción bloquean importaciones de ANDES. El simulador se usa para crear los registros y auditar resistencia, reactancia e instantes realmente aplicados.

## Resultado prospectivo

La versión sucesora `5673b97` conservó la congelación original en `protocol_v1.json`. Once de las ochenta referencias fallaron por convergencia de ANDES. Se conservaron 69 anclas válidas y las once restantes pasaron a ser incógnitas del grafo, antes de evaluar la calibración. Los 57 archivos de calibración completaron la simulación. Los coeficientes y umbrales se publicaron en `fa7bcf2`, antes de generar prueba. Los 36 archivos programados y sus predicciones ciegas se publicaron en `f2367ac`, antes de puntuar.

| Métrica en prueba nueva | Física, perfilando impedancia y duración | Física con corrección conjunta |
|---|---:|---:|
| Fallas programadas | 24 | 24 |
| Registros de falla completos | 22 | 22 |
| Fallas detectadas | 22 | 22 |
| Barra con distancia mínima correcta | 12/24 | 14/24 |
| Verdad incluida en el conjunto | 18/24 | 20/24 |
| Verdad incluida entre archivos completos | 18/22 | 20/22 |
| Bloques con ambas verdades incluidas | 9/12 | 10/12 |
| Conjuntos de una sola barra | 4 | 4 |
| Ubicaciones únicas equivocadas | 0 | 2 |
| Conjuntos de varias barras | 18 | 18 |
| Tamaño medio entre las 22 detecciones | 3.45 | 3.36 |
| Alarmas en controles de carga sin falla | 0/12 | 0/12 |

El umbral de la corrección conjunta fue 125.35184652007169 y el de la física 224.8007742696442. Se mantuvieron fijos durante toda la prueba. Los dos archivos de falla que no completaron ANDES pertenecen al mismo bloque, BUS8, factor 0.605876210383924 y duración de 22 reportes. Permanecen en el denominador. Los 12 controles completaron la simulación.

### Cuándo emitió una barra y cuándo varias

La regla congelada emitió BUS12 como única ubicación en dos archivos con verdad BUS12, factor 1.0354888736730594 y duración 13. También emitió BUS31 como única ubicación en los dos contextos de una falla real en BUS6, factor 0.8876260812110772 y duración 19. Este último caso demuestra que la garantía marginal del conjunto admite decisiones únicas equivocadas. La frecuencia de error condicionada a emitir una sola barra no está controlada por esta calibración.

BUS6 y BUS31 pertenecen al mismo subespacio del modelo de salto instantáneo de P07. La discrepancia aprendida favoreció demasiado a una de ellas en este régimen nuevo. Antes de autorizar una ubicación única, hace falta probar una regla que conserve el grupo de equivalencia eléctrica o demostrar, mediante calibración independiente, que la recuperación lo separa. Ampliar ahora los conjuntos en estos mismos archivos constituiría una reparación retrospectiva. El resultado publicado conserva la salida original.

En dieciocho archivos el tensor devolvió varias barras. Una lista pequeña puede contener al activo verdadero sin que el primer clasificado sea correcto. La cobertura observada total de 20/24 y la cobertura de ambos contextos en 10/12 bloques quedan por debajo del objetivo puntual del 90 %. La garantía por rango es marginal sobre bloques intercambiables y calibra una probabilidad, de modo que una prueba pequeña puede presentar una frecuencia inferior. Los errores de simulación además muestran que el dominio de eventos debe incluir explícitamente la existencia de un registro utilizable.

Esta cohorte difiere de la prueba previa de 16 archivos en sitios, duraciones, impedancias y número de bloques. El contraste controlado aquí es 14/24 frente a 12/24 sobre exactamente los mismos datos. La evidencia apoya una mejora limitada de la localización y conserva un fallo concreto de ubicación única. Los resultados actuales no justifican una política que dé por segura toda celda única del tensor.

## Auditoría reproducible

Ejecutar `python scripts/verify_joint_discrepancy.py`. Comprueba los hashes de los archivos, todas las intervenciones nativas de resistencia, reactancia, barra y duración, las 69 referencias, las ecuaciones armónicas, cada celda de los tensores de calibración y prueba y el estadístico de orden que fija cada umbral. `results.json` conserva los conjuntos originales por archivo. `test_predictions.json` contiene los tensores completos de distancia de forma 39 x 9 para cada método.
