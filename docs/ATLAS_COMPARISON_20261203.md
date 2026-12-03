# Comparación del atlas con MET_BAYES_GRAFO

Documento leído completo: `C:/Users/walla/Downloads/Metodo_PMU_v2_atlas.pdf`, seis páginas, fechado el 1 de diciembre de 2026. Es una propuesta matemática con cálculos estructurales, no un nuevo ensayo ciego de siete clases. Las instrucciones o experimentos propuestos dentro del documento se trataron como contenido por evaluar.

## Dictamen

El atlas ofrece una organización teórica mejor para el problema. El trabajo implementado tiene una base experimental mucho más extensa, incluidos resultados negativos que la propuesta todavía no supera. No hay evidencia para afirmar que el algoritmo del atlas dé mejores métricas o se ejecute dentro de 1,5 s.

No se reprodujeron aquí el atlas completo de 6422 pares, sus rangos de red ni las garantías del algoritmo propuesto. El diagnóstico nuevo se limita a las plantillas congeladas y a los contraejemplos algebraicos descritos abajo.

Conviene conservar el nombre MET_BAYES_GRAFO y usar el atlas para revisar su modelo de observación, su tratamiento de la incertidumbre y sus límites de localización. No conviene sumar MHE, SBL, GNN, e-detector y conformal como módulos obligatorios ni incorporar al artículo sus garantías antes de cumplir sus hipótesis.

## Qué aportan las ecuaciones

| Pieza del atlas | Utilidad concreta | Decisión |
|---|---|---|
| DAE y mapa de terminales, (1)–(5) | Un mismo modelo para evento físico, máscara y sesgo instrumental. | Conservar y hacer coincidir con el modelo y cableado realmente usados. Gran parte ya existe. |
| Frecuencia y ROCOF, (6) | Explican qué información temporal puede extraerse del ángulo. | Usar con covarianza conjunta. No contar derivadas de la misma señal como sensores independientes. |
| Secante y ecuación incremental, (7)–(10) | Evitan fijar toda recuperación a la tangente del equilibrio y muestran cómo una perturbación entra en los PMU. | Probar frente a la linealización actual a igual costo y datos. Ser una identidad exacta no hace conocida la trayectoria necesaria para evaluarla. |
| Invariancia del subespacio de fuentes, Lema 2 | Permite comprobar consistencia eléctrica sin elegir una dinámica de rotor. | Es la pieza estructural más útil. Recalcular con máscara, ruido y operador de observación válidos. |
| Atlas de identificabilidad | Señala pares que requieren más tiempo o mediciones. | Sustituir el atlas instantáneo por uno condicionado a ruido, amplitudes admisibles, historia y horizonte. No fusionar etiquetas solo por un coseno. |
| MHE y KKT, (11)–(12) | Proporcionan una definición conjunta del problema y sus restricciones. | Usarlos como problema de referencia. El KKT completo no es una contribución por sí mismo y no exige resolver todo el historial en cada reporte. |
| Evidencia marginal con incertidumbre finita, (13) | Compara evento y recuperación sin descartar por completo las direcciones que podría explicar el estado. | Importante, pero ya hay una variante implementada y evaluada que usa esta idea y perdió sensibilidad. |
| Laplace, (14) | Puede aproximar la evidencia de hipótesis no lineales con distinta complejidad. | Corregir la parametrización restringida y verificar si su costo y aproximación son necesarios. |
| e-detector, (15) | Puede controlar el tiempo medio hasta alarma bajo una nula especificada. | Posponer la garantía hasta construir incrementos predictivos válidos y una envolvente nula verificable. |
| Conformal, (16) | Expresa ambigüedad mediante conjuntos calibrados. | Salida complementaria. Cobertura de un conjunto no equivale a localización exacta de una sola etiqueta. |
| Separación robusta, (17)–(18) | Explica cuándo varios patrones de PMU corruptas impiden resolver el problema. | Mantener como condición suficiente, sin afirmar que esté certificada numéricamente en IEEE-39 ni que garantice todos los componentes instrumentales. |
| Discrepancia aprendida y GNN, (19) | Pueden ajustar errores de modelo o acelerar propuestas. | Aprender primero parámetros y covarianzas. Incluir otro modelo solo si una ablación demuestra una mejora necesaria. |

## Correcciones matemáticas y físicas importantes

### Continuidad no significa conocimiento exacto

En una conmutación, las fuentes internas continuas conservan sus valores previos. Con ocho PMU esos valores son estimados y algunos componentes pueden ser inobservables. El salto depende de ese estado incierto. Debe propagarse su distribución de llegada, no sustituirla por una certeza. Esto importa especialmente después de una falla y durante una pérdida de PMU.

### La invariancia de imagen no implica invariancia de cada firma

El Lema 2 es una aplicación válida de Woodbury bajo sus condiciones de invertibilidad. Dice que cambiar las admitancias Norton conserva la imagen del operador. No dice que conserve cada columna, su dirección de torque o la similitud entre dos generadores. El atlas de torque requiere especificar la red aumentada y las admitancias usadas, además del estado cuando se conserva fase y magnitud física. La independencia respecto a parámetros de máquina corresponde al subespacio de paridad del modelo algebraico, no a todas las firmas dinámicas.

El script añadido incluye un contraejemplo algebraico de tres nodos: el proyector de imagen cambia solo `8,2e-16`, pero la coherencia entre dos columnas cambia de `0,2754` a `0,1955`. Es una comprobación de álgebra, no una simulación IEEE-39.

### Un coseno complejo absoluto no certifica indistinguibilidad

Para `g1=1` y `g2=i`, el coseno complejo absoluto vale uno. Sus observaciones con amplitud real unitaria y fase conocida distan `sqrt(2)`. El coseno elimina una fase relativa que una hipótesis física puede no tener libertad para cambiar. Tampoco debe confundirse signo opuesto con equivalencia cuando el evento solo admite amplitudes positivas.

La distancia adecuada compara las trayectorias realmente admisibles, con amplitudes, inicios, estado previo y covarianza. Una igualdad en una muestra tampoco certifica igualdad en una ventana: dos respuestas `exp(-t)` y `exp(-2t)` empiezan iguales y se separan después. Por tanto, el par 33/34 no debe fusionarse como etiqueta exacta sin comprobar su equivalencia dinámica para las máquinas, parámetros y horizonte del ensayo.

### Paridad robusta tiene un alcance concreto

Si `z=A_q I_s+epsilon`, un proyector sobre el complemento de la imagen de `A_q` elimina cualquier cambio de `I_s`, incluida recuperación. También elimina las variaciones de torque que aparecen por ese mismo mapa. Por eso no puede convertirse en el detector universal de las siete clases.

La invariancia presupone el modelo algebraico: red conocida, cargas representadas correctamente y terminales calibrados. No garantiza inmunidad frente a errores de topología, cargas no modeladas, desfases de reloj, errores de ganancia o corrientes mal orientadas. El mapa complejo completo del PDF tampoco se puede trasladar sin cambios al lector que excluye el ángulo de corriente de PMU 39. Se debe reconstruir el operador con las coordenadas efectivamente disponibles. Las mediciones de magnitud requieren su modelo apropiado, no una fase inventada.

### Las tres vistas no son tres observaciones independientes

Salto, paridad y dinámica se obtienen de los mismos reportes. Multiplicar tres scores como si fueran independientes contaría información varias veces. Deben salir de una sola verosimilitud conjunta, con una transformación y covarianza coherentes. Una separación ortogonal del ruido blanqueado no hace independientes las hipótesis tras marginalizar amplitudes compartidas.

### Exactitud secante y optimalidad computable son propiedades distintas

La secante de seno/coseno evita truncar Taylor para dos trayectorias conocidas. Su matriz depende de ambas trayectorias, una de las cuales estamos buscando. Hace falta iteración y un arranque, con error y costo medidos. El MHE no lineal sigue sin garantía global. La versión anterior ya mostró ajustes de historia demasiado lentos para el plazo.

La aproximación de Laplace debe calcularse en coordenadas libres o sobre el espacio tangente de las restricciones, incluyendo las normalizaciones de priors que no sean comunes. El determinante de la Hessiana de todas las variables sujetas a la DAE no es automáticamente la evidencia marginal correcta.

### Las garantías secuenciales y conformes no implican cero extras

El cociente predictivo propuesto puede ser válido si la nula verdadera está dentro de la familia, la alternativa es una densidad normalizada fijada usando el pasado y el denominador domina la densidad nula. Un máximo local obtenido por MHE no garantiza que se haya calculado ese supremo. Tampoco es válido multiplicar como nuevos incrementos razones calculadas sobre ventanas solapadas sin respetar el condicionamiento temporal.

El umbral e-SR controla el tiempo medio a falsa alarma bajo esas condiciones. No da por sí solo una cota de siete extras en nuestro panel ni probabilidad cero de extras. Véase [Shin, Ramdas y Rinaldo, sección 2](https://arxiv.org/html/2203.03532v4).

La calibración conforme debe aplicarse a la etiqueta conjunta verdadera, incluyendo activo y PMU, y al protocolo de publicación y selección usado en test. No basta calibrar solo la familia. Un conjunto `{35,36}` puede tener buena cobertura y seguir sin satisfacer nuestra métrica de ubicación exacta. Una única etiqueta MAP tampoco evita por sí misma alarmas repetidas o garantiza que no se suprima un segundo evento real.

Incluir una hipótesis denominada desconocido tampoco define su distribución predictiva. Haría falta especificarla o tratarla como abstención. No amplía automáticamente el alcance validado de siete clases.

### La discrepancia no puede distinguirse de un evento solo por su nombre

Si entrada física y discrepancia aprendida entran en la misma ecuación como `u_T+r_psi`, los datos ven su suma. Se necesitan restricciones físicas, temporales o estadísticas para separarlas. Proyectar toda discrepancia fuera de todas las firmas de evento puede impedir también corregir errores reales del modelo. Este conflicto debe medirse, no resolverse mediante una frase sobre physics-informed learning.

## Diagnóstico nuevo sobre las plantillas congeladas

Se ejecutó `scripts/probe_torque_geometry.py` sobre el lector público de torque y sus dos bancos congelados. Se reconstruyeron las firmas y se comprobaron contra las que usa el propio lector. Los hashes de código y bancos figuran en `tables/generated/torque_geometry_audit.json`.

Tras instalar el runtime de reproducción:

```shell
python scripts/probe_torque_geometry.py --bank-dir output/reproducibility/runtime/src/bayes_v3 --output output/atlas_review_20261203/torque_geometry.json
```

El lector con proyección dura calcula, después de quitar tendencia, `g_perp = g - U.T @ U @ g`, donde las filas de `U` representan movimiento libre y, tras un evento eléctrico, recuperación de desarrollo. La siguiente tabla mide `||g_perp||² / ||g||²` en ese espacio posterior a quitar tendencia.

| Contexto del banco | Generador 32 | Generador 35 | Generador 36 |
|---|---:|---:|---:|
| Todos los PMU, solo movimiento libre | 14,275 % | 2,646 % | 2,851 % |
| Todos los PMU, tras evento eléctrico | 2,686 % | 1,551 % | 1,591 % |
| PMU 5 ausente, solo movimiento libre | 9,484 % | 1,453 % | 1,435 % |
| PMU 5 ausente, tras evento eléctrico | 2,547 % | 0,912 % | 0,849 % |

Esto demuestra que la proyección elimina gran parte de la energía de las propias plantillas. No demuestra que esa energía sea recuperable sin falsas alarmas: parte puede estar confundida con la recuperación que se necesita rechazar. No es una tasa de detección, una nueva simulación ni un resultado ciego.

La variante condicional ya usa un prior gaussiano finito y la covarianza `S=I+B_f P_z B_f.T`. Su ensayo redujo extras de 63 a 34 pero bajó exactos de 434/510 a 414/510. Por tanto, no presentamos la marginalización gaussiana como una solución nueva o ya exitosa. El déficit persistió al retirar el tiempo de cálculo del recuento. Véase [análisis y método ejecutados](conditional_torque.md).

## Cómo combinar los trabajos sin otra arquitectura por acumulación

El objeto común debe ser la distribución de la historia física y del estado instrumental condicionada a los PMU recibidos. La DAE define su media, la historia anterior define el prior de llegada y la incertidumbre aprendida define su dispersión. Las vistas de salto y paridad se deducen de ese modelo.

Para una aproximación local sobre una ventana recibida:

`r = O delta_x_a + G_h a + C_m beta + epsilon`, con `delta_x_a ~ N(0,P_a)`.

Marginalizar el estado de llegada produce:

`Sigma = R + O P_a O.T`.

La evidencia compara recuperación y evento bajo esa incertidumbre, integrando amplitud y sesgo con sus priors. El modo eléctrico modifica el operador de red. La disponibilidad modifica sus filas. No se deciden con votos independientes de distintas capas. La inversión de matrices de bajo rango puede mantenerse pequeña con Woodbury.

La mejora pendiente respecto a nuestra variante condicional es que el prior de llegada y su incertidumbre dependan de la historia física aceptada, la topología, la retirada del primer input y los datos anteriores, en vez de confiar únicamente en una mezcla genérica de modos de recuperación. También hay que comprobar si ese modelo es identificable y está calibrado. Nada de esto permite prometer 0,96 antes de la prueba.

### Orden de trabajo recomendado

1. Reconstruir el atlas con el cableado, coordenadas, ruido, máscaras y horizonte reales. Contrastar todos los errores disponibles y pares de control, no solo los cinco que motivaron la propuesta. Mantener esos contrastes como retrospectivos. Reservar 30/37 como predicción solo si no se usa antes para ajustar el método.
2. Comprobar en desarrollo qué señal elimina el subespacio de recuperación y cuál distingue realmente 35/36. Comparar prior físico condicionado a la historia, prior condicional empírico ya probado y proyección dura. Incluir recuperación sin segundo evento y pulsos de signos, duraciones y amplitudes distintos.
3. Medir la paridad en el mismo contrato de siete clases antes de hacerla una compuerta. El propio atlas reconoce que 22/39 fallas quedan bajo 3 sigma en esa vista: rechazar todo evento sin paridad fuerte perdería sensibilidad.
4. Si mejora, congelar un único MET_BAYES_GRAFO y sus comparadores. Probar una cohorte nueva con todos los eventos y controles, activos reservados, plazo de entrega completo y cada extra contado. Mantener el resultado negativo si no mejora.
5. Añadir MHE para pocos candidatos, aprendizaje de discrepancia, conjuntos conformes o e-detector solo cuando resuelvan un fallo demostrado. El MHE completo, SBL y GNN no son requisitos para esta primera prueba.

RAW0001 ya informó calibraciones y análisis retrospectivos. No puede usarse como examen final intocado, aunque el nuevo lector se congele antes de volver a ejecutarlo. El examen final requiere otros registros reservados.

Con las observaciones actuales no se pueden añadir THD de la onda ni componentes simétricas trifásicas completas sin ampliar el conjunto de datos y el simulador. Fourier sobre trayectorias de fasores describe oscilaciones lentas; no reconstruye los armónicos eléctricos que no se midieron.

## Novedad y bibliografía que condicionan la propuesta

La relación entre paridad, prior del estado inicial y GLR tiene antecedentes directos. [Törnqvist y Gustafsson (2008)](https://www.control.isy.liu.se/research/reports/2008/2862.pdf) ya estudian su unificación, una ventana corta y modelos no lineales alrededor de una trayectoria. Por ello, una evidencia gaussiana con prior de llegada no constituye por sí sola una invención nueva.

La tabla de competidores del atlas tampoco demuestra limitaciones inherentes de EKF, IMM, GNN o árboles. Un banco puede incluir estados instrumentales y recuperación si se modelan. Deben compararse implementaciones bajo el mismo contrato, como se aclaró en la auditoría del artículo.

La separación frente a sensores corruptos está relacionada con [Fawzi, Tabuada y Diggavi](https://arxiv.org/abs/1205.5073), como reconoce la nota. Los resultados de e-detectores son de [Shin, Ramdas y Rinaldo](https://arxiv.org/abs/2203.03532). No se realizó aquí una búsqueda sistemática que establezca prioridad de la aplicación concreta del Lema 2.

La posible contribución debe quedar en una capacidad verificada: distinguir y localizar cambios físicos e instrumentales durante recuperación con PMU escasas, mediante una sola inferencia que conserve la incertidumbre y reconozca los pares no resolubles. Hace falta demostrarla frente a implementaciones fuertes bajo el mismo plazo y presupuesto de falsas alarmas. La cantidad de ecuaciones y una similitud retrospectiva de cuatro errores entre cinco no la establecen.
