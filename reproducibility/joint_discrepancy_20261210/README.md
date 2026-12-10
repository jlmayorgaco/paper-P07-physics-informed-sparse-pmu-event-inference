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
