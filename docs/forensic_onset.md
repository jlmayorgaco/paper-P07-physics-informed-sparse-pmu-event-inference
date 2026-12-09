# P07. Reconstruir qué cambió en la red a partir de ocho PMU

La salida que interesa al operador es una lista de episodios con intervalo de inicio, clase, activo o conjunto de activos compatibles y evidencia frente a la continuación de la operación previa. Una apertura seguida de recuperación es una sola historia física. Un nuevo pulso durante esa recuperación compite contra la continuación del primer evento. El reloj de una reconstrucción de archivo mide el inicio estimado. El reloj de una alarma en línea mide además cuándo estuvo disponible el diagnóstico.

Tres resultados anteriores orientan el diseño. El lector causal principal ubicó 413 de 510 eventos dentro de 1.5 s, con 100 declaraciones extra. El estudio de decisión de sitio mostró que exigir persistencia puede reducir las falsas alarmas y perder eventos verdaderos. En la prueba de despeje, darle prioridad a una explicación de recuperación preservó las detecciones pero redujo los sitios correctos de 52 a 45 en 72 eventos. Por eso cada nuevo evento compite con una continuación física que también puede explicar los fasores. Y por eso conviene medir por separado detección, sitio, tiempo y falsas alarmas. [Ensayo primario](andes7_study.md) · [Decisión de sitio](asset_commitment.md) · [Despeje y recuperación](recovery_return.md)

## 1. Del circuito a la medición

Sea \(h=\{(\tau_i,d_i,c_i,j_i,a_i)\}_{i=1}^{N}\) una historia con inicio, duración, clase, activo y magnitud. \(h=\varnothing\) incluye la evolución normal con incertidumbre inicial. Un modo \(q\) especifica el estado de ramas, fallas y dispositivos. La red cumple

$$
M\dot x=f_q(x,V,u_h,\theta),\quad
0=g_q(x,V,u_h,\theta),\quad
Y_qV=I_{\rm iny}(x,V,u_h,\theta).
$$

La última igualdad explicita el balance nodal incluido en \(g_q\). Cada rama conectada estampa su admitancia de dos puertos en \(Y_q\), incluidos taps y shunts. La falla añade una admitancia en la barra. Una apertura retira la contribución de la rama y el recierre la restituye. Una carga PQ cambia la corriente que exige su potencia compleja. Un pulso modifica el torque en la ecuación del generador. El flujo de potencia inicializa \(x,V\). En cada conmutación ANDES integra la dinámica y resuelve las restricciones algebraicas del nuevo modo. Así la propagación hasta una PMU depende de todas las rutas eléctricas y de la respuesta de las máquinas. [Modelo y simulador ANDES](https://arxiv.org/abs/2002.09455)

El operador \(H_q\) extrae voltaje de barra y corriente del terminal asignado, en las coordenadas de magnitud y ángulo del registro. Si \(O_k\) selecciona canales disponibles y \(b_h\) es un sesgo instrumental,

$$
y_k=O_k[H_q(x_k,V_k)+b_{h,k}]+\epsilon_k .
$$

También se observa la máscara. En el ensayo, sus bordes determinan las pérdidas de PMU. Un torque y una pérdida próximos se componen una sola vez y conservan las dos identidades. Las ocho PMU están en 2, 5, 6, 10, 19, 22, 29 y 39. El ensayo hereda la asignación de terminales del simulador, incluidas dos corrientes remotas. En datos de campo esa asignación afecta directamente a la localización.

## 2. En qué reporte empieza un evento

El primer ajuste propone una hora y un activo al coste de una correlación. Para cada ventana elegible y canal \(j\), escribimos la innovación escalada \(r_j=B\beta_j+a s_j+e_j\), con \(B=[\mathbf 1,t]\). Las constantes y pendientes son propias de cada canal. \(s_j\) incluye muestras antes y después del inicio físico simulado. Al minimizar la suma de cuadrados local, \(\partial J/\partial\beta_j=0\) da \(\hat\beta_j=(B^\top B)^{-1}B^\top(r_j-a s_j)\). Con \(P=I-B(B^\top B)^{-1}B^\top\) y magnitud positiva, queda

$$
u=\sum_j s_j^\top P r_j,\quad v=\sum_j s_j^\top P s_j,\quad
\hat a=[u]_+/v,\qquad J(0)-J(\hat a)=[u]_+^2/(2v).
$$

Se exige \(v>10^{-12}\). La suma comprende los canales observados durante toda esa ventana, incluido el reporte anterior usado para formar la innovación AR. Se usan 12 reportes previos y 75 posteriores, o 180 posteriores para torque, a 30 Hz. Todos los inicios caen en el índice original del reporte. La hora del máximo de la respuesta de la red puede diferir de la hora del cambio de entrada. El ajuste alinea la firma entera con ese cambio.

Se toma el máximo elegible, se retienen dos alternativas en un radio de 8 reportes, se simula la continuación del líder y se repite sobre su residuo fuera de un radio de 95 reportes. Cada firma tiene su propio conjunto de índices válidos. Un vecindario sin soporte para una firma sigue permitiendo los otros activos. Si no hay propuesta, subsiste la hipótesis vacía. Las ventanas que cruzan el principio o el fin del registro pueden dejar eventos físicos fuera de la búsqueda. La separación de 95 reportes limita pares físicos cercanos. La regla específica del caso mixto usa directamente las pérdidas observadas.

## 3. Una historia, una verosimilitud, una recursión

Para cada combinación de cero, una o dos propuestas se vuelve a resolver la trayectoria ANDES completa. La respuesta conjunta de dos eventos incluye el efecto del primero sobre el segundo. Al centro \(\mu_h\) se añaden columnas nativas de sensibilidad para dos perturbaciones de prehistoria y, cuando procede, para la amplitud de carga, torque o sesgo. Se escalan las columnas según sus desviaciones previas. Las mediciones tranquilas independientes ajustan un AR(1) por coordenada y una covarianza espacial regularizada. El cribado usa su diagonal. El ajuste final usa la submatriz de covarianza de todos los canales disponibles y una factorización de Cholesky compartida por las historias.

En coordenadas de innovación blanqueadas, \(r_{h,k}=D_{h,k}c+e_k,\; c\sim\mathcal N(0,I)\). Las interrupciones reinician el término AR en los canales que retornan según el modelo congelado. Para \(h\) fijo, la derivada del costo da la solución explícita

$$
J_h(c)=\tfrac12c^\top c+\tfrac12\sum_k\|r_{h,k}-D_{h,k}c\|^2,\quad
\nabla J_h=Q_hc-u_h=0,\qquad
\hat c_h=Q_h^{-1}u_h .
$$

Se inicia \(Q=I,u=0,E=0\). Cada reporte suma \(D_k^\top D_k,\ D_k^\top r_k,\ r_k^\top r_k\), respectivamente. Integrando \(c\) y omitiendo solo constantes comunes a todas las historias del mismo registro,

$$
\ell_h=\log\pi_h-\tfrac12\{E_h-u_h^\top Q_h^{-1}u_h+\log\det Q_h\}.
$$

El término \(\log\det Q_h\) procede de la integral gaussiana. Los estados adicionales se evalúan con su incertidumbre previa incluso si reducen el error ajustado. La recursión conserva la solución por lotes dentro del modelo de secantes. En un archivo, los incrementos de información de un prefijo y un sufijo se pueden combinar en cualquier frontera, contando el prior una sola vez.

En este ensayo el aprendizaje a partir de datos entra por el ruido de innovación de registros tranquilos. Para aprovechar registros históricos etiquetados se puede aprender la discrepancia entre la respuesta física prevista y la observada, condicionada al modo y la máscara, o aprender a proponer sitios candidatos y medir cuántos verdaderos conserva. Una puntuación de un árbol o red neuronal que utilizó los mismos fasores no puede multiplicarse como verosimilitud independiente. Para incorporarla a la decisión haría falta ajustar y validar un modelo conjunto en padres físicos separados.

Para expresar la misma actualización en coordenadas físicas móviles, se factoriza \(B_k=U_kT_k\) por QR, donde \(B_k\) contiene las dos diferencias nativas de estado. Las amplitudes estáticas llevan un bloque identidad. Con \(z_k=T_kc,\ F_k=T_kT_{k-1}^{-1},\ C_k=D_kT_k^{-1}\), la predicción y el ajuste son

$$
m^-=F_k m,\qquad P^-=F_kPF_k^\top,\qquad
S_k=I+C_kP^-C_k^\top,\qquad K_k=P^-C_k^\top S_k^{-1},
$$
$$
e_k=r_k-C_km^-,\qquad m=m^-+K_ke_k,\qquad
P=P^--K_kS_kK_k^\top .
$$

La actualización de \(\ell_h\) añade \(-[e_k^\top S_k^{-1}e_k+\log\det S_k]/2\). El código usa precisiones y sistemas lineales. Conserva para la inferencia la historia discreta, la carta anterior, la media, la precisión, el logpeso y el antecedente para las innovaciones AR. La simulación sigue necesitando sus estados DAE. El código forense almacena además las trayectorias para auditar y reutilizar resultados. El fijo conserva las mismas trayectorias centrales y amplitudes de evento y elimina las dos direcciones de prehistoria.

Para este modelo local, \(Q,u,E\) son suficientes para el ajuste y la comparación, dados diseños, máscaras y prior. Para un diseño fijo sin cambios \(Q\) es determinista. Un estado sin efecto en ninguna observación futura puede eliminarse al proyectar sobre el subespacio observable. Con múltiples modos hay que considerar las transiciones admisibles y las máscaras futuras. La minimalidad global y la validez de dos direcciones para cualquier prehistoria siguen abiertas. [Formulación recursiva de Kalman](https://doi.org/10.1115/1.3662552)

## 4. Decidir cuántos, de qué clase y dónde

El lector implementado elige la historia con mayor \(\ell_h\) y compone sus eventos con las pérdidas. Esa elección es la regla MAP bajo pérdida cero-uno sobre la historia nativa entera y dentro del banco construido. Si interesa una sola pregunta, corresponde marginalizar. Con \(w_h=\exp(\ell_h)/\sum_g\exp(\ell_g)\) y \(\mathcal E(h)\) la lista compuesta,

$$
p(N=n\mid y,\mathcal H)=\sum_{h:\,|\mathcal E(h)|=n}w_h,\qquad
p(A\mid y,\mathcal H)=\sum_{h:\,\mathcal E(h)\in A}w_h .
$$

\(A\) puede ser «hubo una falla», «la carga cambió en BUS21» o «el segundo episodio afectó a este generador y esta PMU». El archivo de predicción guarda intervalos de masa para el conteo y, por cada declaración móvil, para clase con hora y para clase con hora y todos los activos. Si \(\epsilon\) es la cota de poda y \(p_R\) la proporción de peso retenido favorable a una afirmación, su masa completa pertenece a \([(1-\epsilon)p_R,\ p_R+\epsilon(1-p_R)]\). Para una decisión binaria con costes \(C_{\rm FA},C_{\rm miss}\), se declara un evento si \(p(N>0)>C_{\rm FA}/(C_{\rm FA}+C_{\rm miss})\). Este umbral y una salida de abstención requieren costes y calibración de operación. El banco es seleccionado con los mismos datos. Sus pesos describen compatibilidad condicional al catálogo y al modelo de ruido.

Para dos sitios candidatos, una medida de separabilidad con la misma covarianza es \(d^2=(\mu_i-\mu_j)^\top\Sigma^{-1}(\mu_i-\mu_j)\) en las mediciones disponibles, incluyendo incertidumbre de recuperación en \(\Sigma\). Con firmas indistinguibles el cociente de verosimilitudes vale uno. Para amplitudes inciertas se deben comparar las distribuciones marginales con su propia covarianza y determinante. Una salida operativa puede informar el menor conjunto de activos que acumula, por ejemplo, 95% del peso condicional, junto con la masa de catálogo omitida y la cobertura empírica medida en registros reservados. Esto evita convertir un empate físico en precisión de una barra.

Para podar, la evidencia del prefijo multiplicada por el supremo de la verosimilitud del sufijo da una cota \(U_h\) al peso de cada historia. Si \(W\) suma el peso ya calculado y \(U\) las cotas restantes, la masa posterior omitida es como máximo \(U/(W+U)\). La parada exige un máximo de 1% y que el mejor peso calculado supere cada cota pendiente. Un recuento exhaustivo verifica ambas condiciones. La cota empieza **después** del cribado. Los sitios, clases e inicios que nunca llegaron al catálogo requieren una medición separada de cobertura. Todos los calendarios del catálogo ya han pasado por ANDES cuando se evalúa esta cota.

## 5. Del ensayo acotado al observador general

La versión forense ejecutada examina 24 s, con tres sitios de falla, dos líneas, tres generadores, las 19 barras de carga y ocho PMU. Estima inicios y usa duraciones nominales fijas. Una historia admite como máximo dos propuestas, además de las pérdidas observadas. La hipótesis de planta del lector es nominal incluso cuando la inercia de la planta generadora de los datos cambia. Las dos coordenadas de prehistoria tienen ruido de proceso cero. Los horarios y las clases reales solo entran en la generación y la puntuación.

| Necesidad del observador general | Método específico para extender el lector | Comprobación pendiente |
|---|---|---|
| Una anomalía fuera de las siete clases | Medir el error predictivo absoluto del mejor modelo, condicionado a modo y máscara. Calibrar en archivos independientes un umbral por registro y emitir «anomalía sin atribuir» cuando ningún modelo explica los datos. | Falsas alarmas por hora y rechazo de eventos de clases ausentes del entrenamiento. Los pesos relativos por sí solos siempre eligen un ganador. |
| Más eventos, inicios cercanos y duraciones desconocidas | Mantener ramas de continuación, nacimiento y terminación por reporte, con prior de duración y tasa de eventos. Conservar los estados físicos en la frontera entre bloques. Sumar mensajes de prefijo y sufijo en los mismos estados de frontera para el archivo completo. | Incluir historias cercanas y superpuestas, medir cobertura del cribado, memoria, coste y errores en límites de bloque durante horas de registro. |
| Plantas inciertas y fondos cambiantes | Introducir un índice de planta \(\theta\) con prior de entrenamiento y computar \(\ell_h=\operatorname{logsumexp}_\theta[\log p(\theta)+\ell_{h\mid\theta}]\). Ampliar las secantes con direcciones observables y comprobar el error de linealización con reproducciones independientes. | Variar cargas, impedancias, controles y modos. Verificar cobertura de intervalos, estabilidad de rangos y penalización por estados adicionales. |
| Detección en línea | Actualizar cada rama con cada reporte disponible, considerar nacimientos solo hasta ese instante y declarar con costes explícitos de espera, omisión y falsa alarma. | Entrega real en 1.5 s, latencia de cola y alarmas por hora. El instante reconstruido hacia atrás no mide latencia de alarma. |
| Inferencia distribuida | Condicionar el bloque de medición de cada PMU en los bloques anteriores mediante el complemento de Schur de la covarianza. Sumar incrementos de información de estas innovaciones condicionales para reproducir el cálculo central. | Comparar logpesos y diagnósticos contra el lector central con pérdidas, matrices espaciales no diagonales y latencia de comunicación. |

La pregunta de diseño es qué historias puede distinguir la geometría eléctrica de estas ocho mediciones, sobre qué intervalo y con qué error verificable. La recursión resuelve el ajuste continuo condicionado a una historia. La observabilidad, la cobertura del catálogo y la validación de los errores de decisión determinan hasta dónde se puede atribuir una falla real.

### Cómo derivar la memoria física que hace falta

Al linealizar la DAE sobre una rama, las restricciones algebraicas con jacobiano local \(g_V\) invertible dan \(\delta V=-g_V^{-1}g_x\delta x\) para una perturbación de estado a entrada fija. Al discretizar se obtienen una transición \(A_{r\gets q}\) y una matriz de observación efectiva \(C_{q,O}\) que ya incorpora ese efecto algebraico y la máscara. Para un horizonte de un reporte basta \(\mathcal U_q^{(0)}=\operatorname{span}_O\operatorname{im} C_{q,O}^\top\). Para el siguiente,

$$
\mathcal U_q^{(l+1)}
=\mathcal U_q^{(l)}+\sum_{r\ {\rm admisible}} A_{r\gets q}^{\top}\mathcal U_r^{(l)} .
$$

La suma denota la suma de subespacios. Se concatenan las bases, se obtiene el rango por SVD y se itera hasta alcanzar el horizonte o la invariancia. Dos perturbaciones que difieren en el complemento ortogonal de ese espacio producen idénticas mediciones futuras de estado en todas las continuaciones consideradas. Para este sistema lineal determinista, el rango da la dimensión mínima de una representación lineal que preserve esas predicciones para cualquier perturbación inicial. La incertidumbre gaussiana se proyecta a esa base. Los estados del ruido temporal, parámetros de planta e inputs persistentes deben incluirse antes de reducir si afectan a futuras innovaciones. La prueba con dos secantes comprueba la recursión sobre dos perturbaciones concretas. Calcular el rango efectivo de toda la red con ruido exige especificar horizonte, modos, máscaras y tolerancia física de aproximación.

### Cómo distinguir falta de observabilidad de un fallo del lector

Para dos candidatos gaussianos simples de igual covarianza y prior equiprobable, la regla óptima proyecta en la dirección \(\Sigma^{-1}(\mu_i-\mu_j)\). Su error medio mínimo es \(\Phi(-d/2)\). Si \(d=0\), vale \(1/2\) aun disponiendo de tiempo de cálculo ilimitado. La prueba práctica debe distinguir tres casos en el registro reservado. Primero, ¿entró una hipótesis con sitio correcto e inicio dentro de tolerancia? Segundo, si entró, ¿qué peso recibió frente al rival y frente a operación normal? Tercero, ¿coincidió el ganador de la poda con el catálogo exhaustivo? Estos resultados identifican, respectivamente, una pérdida en la búsqueda, una dificultad del modelo de observación o decisión y un error de aproximación computacional.

Cuando los costes de equivocarse de tipo y de equivocarse de barra sean diferentes, puede cambiarse solo la decisión final. Para cada lista de salida candidata se emparejan sus eventos con los de cada historia mediante asignación de coste mínimo, con costes separados por omisión, falsa alarma, error de hora y activo. Se multiplica ese coste por el peso de la historia y se suma sobre el catálogo. Se publica la lista con el menor total. La poda con masa \(\epsilon\) acota en \(\epsilon L_{\max}\) el error de riesgo de cada acción para una pérdida acotada en \([0,L_{\max}]\). Escoger la mejor acción del catálogo renormalizado cuesta a lo sumo \(2\epsilon L_{\max}\) en riesgo frente a la mejor del catálogo completo. Esta extensión requiere que el operador valore los errores. El ensayo congelado usa MAP.

### Recorrer un archivo largo con un número de eventos desconocido

Una implementación futura puede empezar con una rama de operación normal con logpeso cero. En cada reporte y para cada rama superviviente se enumeran las acciones físicamente admisibles de continuación, comienzo y fin de evento. Se asigna a cada acción \(b\) su probabilidad \(p(b\mid h)\) según la tasa de aparición y la duración ya transcurrida. Se transporta la distribución de estado a la topología hija, se predice la observación y se calcula la innovación. Cada hija acumula

$$
\ell_{k+1}(h\oplus b)=\ell_k(h)+\log p(b\mid h)
-\tfrac12 [e^\top S^{-1}e+\log\det S+m\log(2\pi)] ,
$$

donde \(m\) es el número de coordenadas observadas. Se incrementa el contador en cada nacimiento y se guardan los enlaces de predecesor. El archivo se puede dividir guardando la mezcla de estados de frontera y sus logpesos, incluida la edad de los eventos activos. En la última muestra se normalizan los pesos de los caminos completos. Sumarlos por sus antecesores en orden inverso recupera las probabilidades suavizadas de clase, sitio e inicio en cada frontera del árbol conservado. Si se desea suavizar también \(x\), cada rama lineal-gaussiana admite el suavizado de estado condicionado a su camino. Dos prefijos con el mismo contador y el mismo modo pueden llevar medias y covarianzas distintas.

Podar una rama por su probabilidad al final de un bloque solo controla el error hasta ese bloque. Para certificar el resultado de todo el día se requiere acotar la evidencia futura de sus descendientes, o conservar las ramas hasta disponer de esa evidencia. Ese aspecto, el crecimiento del árbol y el rendimiento con anormalidades fuera del catálogo son las pruebas que separan el lector de 24 s del método general propuesto.

### Qué tendría que transmitir una PMU para un cálculo distribuido

Dentro de una hipótesis y un reporte, se ordenan las PMU disponibles y se usa la covarianza espacial \(R\) de la innovación antes del blanqueo. Para el bloque \(i\), sea \(p\) el conjunto de bloques anteriores. Con \(L_i=R_{ip}R_{pp}^{-1}\) se forman \(\bar r_i=r_i-L_i r_p,\ \bar D_i=D_i-L_iD_p,\ S_i=R_{ii}-L_iR_{pi}\). El primer bloque usa \(R_{ii}\). Después de intercambiar los valores necesarios para ese condicionamiento, cada bloque puede contribuir

$$
\Delta Q_i=\bar D_i^\top S_i^{-1}\bar D_i,\qquad
\Delta u_i=\bar D_i^\top S_i^{-1}\bar r_i,\qquad
\Delta E_i=\bar r_i^\top S_i^{-1}\bar r_i .
$$

Sumar los tres mensajes de todas las PMU equivale al ajuste conjunto del reporte. Si el modelo de ruido varía entre hipótesis, hay que conservar también el logdeterminante específico de cada bloque. El cálculo centralizado de P07 proporciona una referencia numérica para ensayar ese protocolo distribuido.

## Diagnóstico de desarrollo

En el ensayo anterior, el lector móvil ubicó exactamente cinco de siete eventos por brazo. El fijo ubicó los mismos cinco, detectó una falla en una barra equivocada y emitió más extras. Para identificar la causa se reabrieron dos registros nominales de ese ensayo y su control con inercia aumentada. [Resultado anterior](forensic_stress.md)

| Registro conocido | Qué se verificó en el dato sellado | Resultado del sucesor móvil y fijo |
|---|---|---|
| Falla BUS32 y apertura 16–17 | El máximo para la falla estaba en 151. La rejilla de tres reportes lo convirtió en 150. Manteniendo línea, barra y amplitudes iguales, cambiar solo el inicio de 150 a 151 elevó el logpeso móvil de la historia conjunta de \(-1.5834\times10^9\) a \(-10664.85\). | Ambos recuperaron BUS32 en 151 y la línea en 389. |
| Torque BUS35 y demanda BUS27 | El simulador registró el aumento P/Q en 13.1 s y la restitución en 14.1 s. La correlación anterior eligió el vecindario 445. El ajuste con fondo afín eligió el 393. | Ambos recuperaron el torque en 184 y la demanda en 393. BUS27 compitió con otras 18 barras PQ. |
| Control quieto con inercia aumentada | El lector original intentó buscar un máximo en una intersección vacía. La prueba de regresión construye un inicio tardío válido solo para la firma corta. | Ambos terminaron. El móvil declaró cero eventos. El fijo emitió una carga espuria en BUS12. |

Los dos cambios de hora de la falla corresponden al mismo registro nominal. El valor absoluto del logpeso depende del blanqueo y de las fuertes diferencias cerca del cambio de estado. Esa razón entre pesos no estima la probabilidad de acierto en otro registro. [Reproducción y contrafactuales](../reproducibility/forensic_onset/development_20261209.json)

Para aislar el efecto del fondo en la carga, se mantuvieron iguales BUS27, los canales, la escala, las ventanas 12/75 y todos los inicios posibles. Sin ajustar el fondo, el máximo quedó en 446 en el registro nominal y en 453 en el registro con ruido e inercia. Ajustar solo el nivel llevó ambos máximos a 393. Añadir la pendiente mantuvo ese mismo inicio. En estos dos casos el nivel local bastó para explicar la diferencia observada. [Comparación controlada de los tres ajustes](../reproducibility/forensic_onset/load_background_20261209.json)

## Protocolo del ensayo nuevo

Se fijan seis nuevos calendarios con nuevas semillas. Los tres calendarios con dos eventos físicos contienen una falla seguida de apertura, torque seguido de carga y carga seguida de falla. Los otros tres cubren instrumentos, el episodio mixto y el control normal. Los cuatro brazos pareados repiten nominal, ruido adicional, inercia aumentada y ambos cambios. Se reservan las etiquetas para puntuar las predicciones selladas. El criterio principal pregunta si ambos lectores recuperan correctamente las dos fallas y las dos cargas de cada brazo, con tolerancia de ocho reportes. Se cuentan también las siete clases, declaraciones extra y fallos de ejecución. [Configuración, hipótesis, tiempos, semillas y hashes](../reproducibility/forensic_onset/freeze_20261209.json)

Con el [runtime nativo materializado](forensic_andes.md#ejecutar-y-verificar), estos comandos reproducen el ensayo en carpetas de salida nuevas.

~~~powershell
$f = "reproducibility/forensic_onset/freeze_20261209.json"
$i = "output/forensic_onset_new_inputs"
$o = "output/forensic_onset_new_results"
python cli/forensic_onset.py generate --freeze $f --inputs $i --workers 8
python cli/forensic_onset.py reconstruct --freeze $f --inputs $i --output $o --workers 8
python cli/forensic_onset.py score --freeze $f --output $o
~~~

## Resultados reservados

| Condición | Fallas exactas de ambos | Cargas exactas de ambos | Diagnósticos exactos de ambos | Extras móvil | Extras fijo |
|---|---:|---:|---:|---:|---:|
| Nominal | 2/2 | 2/2 | 9/9 | 0 | 3 |
| Ruido añadido | 2/2 | 2/2 | 9/9 | 2 | 2 |
| Inercia +20% | 2/2 | 2/2 | 9/9 | 2 | 3 |
| Ruido e inercia | 2/2 | 2/2 | 9/9 | 3 | 3 |

Se cumplió el objetivo preespecificado. En todos los brazos ambos lectores ubicaron BUS29 en 172 y BUS35 en 418 para las fallas, y BUS27 en 409 y BUS21 en 174 para la carga. El error de inicio fue cero reportes para esos cuatro episodios. La carga en BUS21 precedió a una falla, y la de BUS27 siguió a un torque. Las seis secuencias compartidas generan doce trayectorias de observación nativas en las dos inercias y 24 vistas al añadir los brazos de ruido. Los siete tipos de evento están representados. Cada brazo usa los mismos nueve episodios de referencia.

Con estado móvil hubo siete extras al sumar las vistas. Cinco fueron cargas espurias y dos fueron pulsos espurios de torque. El control quieto nominal quedó en silencio. Cada control quieto perturbado tuvo una falsa carga. El fijo emitió once extras, incluida una falsa carga en cada vista quieta. El próximo objetivo que señalan estos datos es mejorar la comparación con operación normal bajo desajuste y medir falsas alarmas en intervalos largos. Habría que estimar la discrepancia de planta y ruido en un conjunto de entrenamiento independiente y reservar nuevos controles para la decisión.

Las 24 reconstrucciones completaron la auditoría exhaustiva del ganador móvil. Con el presupuesto de poda fijado al 1%, la mayor cota observada fue 0.2283% del peso del catálogo. La reconstrucción usó 345 calendarios nominales y 693.8 s de pared con ocho procesos. La prueba es de estimación retrospectiva. Los cuatro inicios distintos de falla y carga y el número de controles limitan la inferencia poblacional.

[Congelación anterior a la generación](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/896999de1844d9cfbd69d5716b2131769bef5ee3) · [Puntuación por clase, cobertura del cribado e inicios](../reproducibility/forensic_onset/campaign_20261209/summary.json) · [Observaciones y predicciones selladas](../reproducibility/forensic_onset/campaign_20261209/)
