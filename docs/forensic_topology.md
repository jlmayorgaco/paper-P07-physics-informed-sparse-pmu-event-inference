# Estado dinámico forense de P07 durante cambios de topología

Este sucesor del [primer lector forense](forensic_andes.md) conserva
incertidumbre electromecánica a través de la apertura, el recierre, la falla
y el despeje. El experimento pregunta si el estado transportado mejora la
atribución frente a fijar las trayectorias nativas. Ambos lectores reciben
los mismos ocho flujos de tensión, corriente y disponibilidad y compiten
sobre el mismo catálogo de historias.

## Banco no lineal y carta dinámica

Para una historia \(h\), ANDES resuelve flujo de potencia y luego integra la
DAE no lineal del IEEE-39 completo. \(x_h(k)\) es su estado diferencial y
\(y_h(k)\) la predicción de terminal. Una apertura o una falla modifica la
admitancia y las restricciones de corriente de Kirchhoff. El recierre o
despeje cambia de nuevo las ecuaciones algebraicas. Los estados
electromecánicos evolucionan a través de ambos cambios. Las corrientes
observadas conservan el operador de ramas y transformadores de P07.
[Modelo físico y operador](forensic_andes.md#red-kirchhoff-y-dinámica-no-lineal)

Por cada historia se integran dos trayectorias adicionales. Cada una recibe
una perturbación pequeña de torque antes del primer reporte disponible.
Las dos perturbaciones actúan en generadores distintos. Definimos la
matriz de secantes diferenciales

$$
B_{h,k}=
  [\,x_{h,1}(k)-x_h(k),\ x_{h,2}(k)-x_h(k)\,]
  = U_{h,k}T_{h,k}.
$$

El QR delgado \(U_{h,k}T_{h,k}\) se calcula sobre el estado diferencial nativo.
Los dos coeficientes \(c\) de incertidumbre tienen prior estándar normal.
En la carta del reporte \(k\), \(z_k=T_{h,k}c\), y el desplazamiento
diferencial es \(U_{h,k}z_k\). El filtro transporta la media y la covarianza
con

$$
F_{h,k}=T_{h,k}T_{h,k-1}^{-1},\qquad
m_k^-=F_{h,k}m_{k-1},\qquad
P_k^-=F_{h,k}P_{k-1}F_{h,k}^{\top}.
$$

Los coeficientes de amplitud existentes se añaden como coordenadas con
transición identidad. La carta se actualiza aun sin cambio discreto y
se audita explícitamente en los reportes de apertura/recierre y
falla/despeje. Dos secantes de medición nativas, procesadas con la máscara,
el AR y el blanqueo del lector forense, definen \(D_{h,k}\). En las nuevas
coordenadas, el operador de observación es
\(D_{h,k}T_{h,k}^{-1}\), extendido con las amplitudes estáticas.

La actualización de información usa \(J_k=(P_k^-)^{-1}+H_k^\top H_k\).
Para la innovación \(e_k\), despejar \(J_k\Delta m_k=H_k^\top e_k\)
da la corrección del estado. La evidencia de innovación se acumula con su
término cuadrático y cambio de logdeterminante. Esto permite cotejar el
filtro móvil con la integral gaussiana por lotes sobre los coeficientes
originales. La igualdad corresponde al modelo local con dos secantes
propagadas y ruido de proceso cero. La dinámica nominal sigue siendo no
lineal. El experimento usa una carta de dimensión dos elegida a priori y
queda pendiente demostrar el rango de un cociente observable general.

## Protocolo congelado

El [protocolo](../reproducibility/forensic_topology/freeze_20261209.json)
se publicó en [el commit de congelación](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/0e9f746)
antes de generar observaciones. Incluye los hashes del lector, del runtime
y del caso. Fija los tres calendarios, las semillas de ruido, los candidatos,
las ventanas de 90 y 180 reportes, tres alternativas por vecindario, el prior
por número de eventos, la tolerancia de poda del 1 % y la puntuación. Los
primeros 45 reportes se ocultan al lector para que la prehistoria mecánica
actúe como incertidumbre de estado. Los eventos puntuados comienzan después
de ese prefijo.

El lector de referencia fija las trayectorias electrodinámicas. Conserva
los ajustes de amplitud del lector anterior, las mismas plantillas, los
mismos vecindarios y el mismo calendario de candidatos. El lector móvil
añade las secantes de prehistoria y transporta la distribución entre sus
cartas. Los dos recorren retrospectivamente los mismos registros. La cota
de poda y el recuento exhaustivo se refieren al catálogo generado por el
cribado. Cualquier fallo nativo se conserva como fallo de registro.

Con el runtime P07 materializado, desde la raíz del repositorio:

```powershell
$p = 'reproducibility/forensic_topology/freeze_20261209.json'
$i = 'output/topology_inputs'
$o = 'output/topology_reconstruction'
python cli/forensic_topology.py generate --protocol $p --inputs $i
python cli/forensic_topology.py reconstruct --protocol $p --inputs $i --output $o --workers 7
python cli/forensic_topology.py score --protocol $p --output $o
python -m pytest -q tests/test_forensic_dynamic_state.py tests/test_forensic_pmu.py
```

Las salidas de reconstrucción se sellan antes de que la etapa de puntuación
empareje eventos con las etiquetas. Los tres registros corresponden al
operador nominal IEEE-39 y sirven como comprobación controlada. El objetivo
de revisión de siete clases y la entrega causal de 1.5 s pertenecen al
ensayo principal.

## Resultado de los tres registros nuevos

| Registro | Exactos con estado móvil | Extras con estado móvil | Exactos con estado fijo | Extras con estado fijo |
|---|---:|---:|---:|---:|
| Apertura, recierre y torque | 2/2 | 0 | 2/2 | 0 |
| Falla, despeje y recuperación | 1/1 | 0 | 1/1 | 1 |
| Sin evento nuevo | 0/0 | 0 | 0/0 | 1 |

El lector móvil ubicó la apertura en la línea 1–39 en el reporte 176, el pulso en el generador de la barra 36 en el 337 y la falla en la barra 29 en el 213. El inicio del pulso se estimó dos reportes tarde, 66.7 ms. El lector fijo añadió un cambio de carga en la barra 27 durante la recuperación y un pulso en la barra 38 en el registro sin evento nuevo.

El estado móvil transportó dos coordenadas dentro de los 170 estados diferenciales del simulador. Los 4 cambios auditados fueron apertura, recierre, aplicación de falla y despeje. La discrepancia de transporte máxima en los coeficientes fue 1.11e-16. La actualización recursiva y la evidencia gaussiana por lotes difirieron como máximo en 3.27e-11 unidades logarítmicas.

Se completaron 1, 2, 5 de 16 historias en los tres registros, respectivamente. La mayor cota posterior de poda fue 3.62e-11. Los recuentos exhaustivos confirmaron cada ganador. La campaña requirió 353.8 s de pared en la reconstrucción de los tres registros.

Este ensayo prueba transporte de estado y reconstrucción retrospectiva en escenarios nominales predeterminados. La prehistoria se generó dentro de la familia de incertidumbre representada por las dos secantes. Hacen falta trayectorias reservadas con prehistorias distintas, ruido y parámetros perturbados, más exposición normal y las siete clases para medir el alcance del método. El banco nativo se integra antes de acotar la poda estadística.

[Entradas, predicciones selladas, puntuación y auditorías](../reproducibility/forensic_topology/trial_20261209/)
