# Torque en BUS35 o BUS36 con ocho PMU

## Diseño prospectivo

Se ensayó una pregunta forense concreta. Dado que hubo un pulso de torque entre los reportes 300 y 405 y que las fuentes rivales son BUS35 y BUS36, ¿qué ubicación respaldan las ocho PMU durante el pulso y su recuperación? En paralelo, el lector anterior V2 recibió el registro completo y buscó sus clases y fuentes habituales. La integración con V2 modifica la fuente sólo cuando V2 ya declaró un torque dentro de esa ventana y en una de las dos barras. Así se pueden medir por separado el localizador condicionado y el efecto sobre las declaraciones de un lector de catálogo completo.

Se registraron **47 pares** antes del análisis. Doce bloques de desarrollo contienen cuatro repeticiones de cada duración. Los 19 de calibración y 16 de prueba se sortearon independientemente de la misma distribución. Cada par contiene un torque en BUS35 y otro en BUS36. Ambos comparten el instante de mando, intensidad entre 0,075 y 0,125 pu, duración de 24, 30 o 36 reportes, condiciones previas, escala de inercia entre 0,95 y 1,22, semillas y nivel de ruido. Se sorteó la apertura y reconexión previa de LINE16-17 en parte de los bloques. Se añadió ruido fasorial complejo con correlación temporal a las mediciones nativas de ANDES. Los 94 registros duraron 24 s, a 30 reportes/s, con magnitud y ángulo de corriente y tensión en los ocho flujos PMU del proyecto. Los datos de ambos miembros del par sólo se reúnen para calibrar la regla por bloques o para diagnosticar los resultados. Cada predicción recibe un único registro.

El diseño se publicó en el commit `74ba213`. Se congelaron código, transformaciones, banco de trayectorias, covarianzas, umbrales y comparadores en `dbb83b9`, antes de generar el primer reporte de prueba. ANDES generó los registros. La inferencia empleó el caso estático y las ecuaciones de P07 con una barrera de importación del simulador. [Diseño](design.json) · [Protocolo](protocol.json) · [Ajuste y calibración](fit.json)

## Cómo entra la firma en la historia

Una hipótesis $h=(b,t,d,a)$ especifica barra, inicio, duración e intensidad. Por barra compiten 36 relojes, tres duraciones y tres intensidades. En total se conservan 648 historias. La física predice 32 coordenadas por reporte a partir de los sellos de $Y_{\rm bus}$, el balance nodal, el mapa de terminales y las ecuaciones de las máquinas del modelo de P07. Para el brazo híbrido, sobre la trayectoria nominal $\mu^{\rm fis}_{bd}(a)$ se aprende una corrección dependiente de barra y duración. Si $y_i$ es una referencia de desarrollo con amplitud $a_i$, la media utilizada es

$$
\mu^{\rm hib}_{bd}(a)=\mu^{\rm fis}_{bd}(a)
+\frac{a}{a_0}\frac{1}{n_{bd}+1}
\sum_{i\in(b,d)}\frac{a_0}{a_i}
\big[y_i-\mu^{\rm fis}_{bd}(a_i)\big],\qquad a_0=0,10.
$$

La observación equivalente de discrepancia cero fija la intensidad de la regularización antes de probar. El control empírico usa la media de las referencias reescaladas. El control físico usa la trayectoria reducida sin esa corrección. Todos comparten ventanas, canales, restricciones de severidad, priors y covarianzas.

Se divide una ventana fija de 192 reportes en ocho paquetes consecutivos de 24. Cada paquete se resume en cuatro medias consecutivas de seis reportes por canal. La primera coordenada Haar representa el nivel medio y las otras tres son diferencias **con signo** a dos escalas. A cada predicción de la red se le aplica exactamente la misma transformación que al reporte observado. La covarianza $\Sigma_s$ de cada banda se estima en desarrollo, con contracción y un piso de varianza. El control grueso conserva sólo la primera coordenada. En todos los casos los pesos de inicio y duración son uniformes, las dos barras tienen el mismo prior y las tres dosis tienen pesos $(1/4,1/2,1/4)$.

Si $z_{ks}$ es la observación del paquete $k$ en la banda $s$, la reconstrucción iterativa en el modelo de trabajo es

$$
H_{h,0}=\log\pi_h,\qquad
H_{h,k}=H_{h,k-1}
-\tfrac12\sum_{s}\left\|\Sigma_s^{-1/2}(z_{ks}-\mu_{h,ks})\right\|^2 .
$$

Se omiten términos comunes a las historias. $H$ es la log-masa acumulada de una explicación. Su incremento discreto es el análogo útil a «$dH$». La historia MAP maximiza $H_{h,k}$. El tensor de ubicación, en cambio, suma la masa de **todas** las historias de la misma barra. Se guarda para cada paquete

$$
\Lambda_k=\operatorname{logsumexp}_{h:b=35}H_{h,k}
          -\operatorname{logsumexp}_{h:b=36}H_{h,k}.
$$

El signo de $\Lambda_k$ determina la fuente favorecida. El incremento $\Lambda_k-\Lambda_{k-1}$ identifica cuándo un nuevo paquete invierte o refuerza esa preferencia. El acumulador es exacto para este banco discreto y su modelo gaussiano de paquetes. Las correlaciones temporales residuales, la reducción a medias y la discrepancia de planta limitan la interpretación de los pesos como probabilidades físicas. El ensayo es forense y cada incremento requiere que el paquete correspondiente esté completo.

Una base ortonormal satisface $\|Wr\|^2=\|r\|^2$. Con todas las coordenadas y la covarianza transformada de forma consistente, el cambio de base conserva las razones de verosimilitud. Aquí hay una compresión anterior, un modelo estimado del ruido y una ablación que descarta los detalles. Por eso su beneficio debe medirse en la prueba. Hilbert–Huang primero estima modos intrínsecos de forma adaptativa y luego los analiza en amplitud y frecuencia instantáneas. Su uso requeriría alinear modos entre datos y trayectorias candidatas y aprender su distribución. Este ensayo evalúa Haar. [Mallat, descomposición multirresolución](https://www.di.ens.fr/~mallat/papiers/MallatTheory89.pdf) · [Huang y colaboradores, descomposición en modos empíricos](https://doi.org/10.1098/rspa.1998.0193)

## Cuándo publicar una barra

Para el candidato BUS35, el déficit es $-\Lambda_8$. Para BUS36 es $+\Lambda_8$. En cada uno de los 19 pares de calibración se toma el mayor déficit de sus dos fuentes verdaderas. El umbral es el valor en la posición 18 en orden ascendente. En la prueba se publica cada barra cuyo déficit cae por debajo o en el umbral. Si ambas quedan fuera, se devuelven ambas. Con bloques completos intercambiables entre calibración y prueba, la construcción de rango tiene cobertura marginal de al menos 90 % para **el par completo** bajo el diseño. La frecuencia de error entre los casos en que se emite una sola barra necesita su propia evaluación. La regla híbrida ajustada emite BUS35 si $\Lambda_8>11,762$ y BUS36 si $\Lambda_8<-11,762$ (valores redondeados). En el intervalo intermedio entrega ambas. Son unidades del score de trabajo.

## Qué mide la separación por fase

Después de sellar las predicciones se revelan los tiempos verdaderos para comparar ventanas de igual duración durante el torque y desde su fin. Cada fase produce cuatro medias por canal. Se blanquean los 128 valores con una métrica común estimada en desarrollo. Para cada brazo, $u$ es la diferencia entre sus medias BUS35 y BUS36 a 0,10 pu. $A$ reúne sensibilidades separadas a intensidad y duración de ambas fuentes, más dos direcciones compartidas de variación de llegada estimadas con pares de desarrollo. Las distancias son

$$
\Delta_\perp=\min_v\|u-Av\|,\qquad
\Delta_{\rm acotada}=\min_{v\in\mathcal B}\|u-Av\|.
$$

La segunda restringe intensidades y duraciones al rango registrado y mantiene libres las dos perturbaciones compartidas. La primera puede resultar cero cuando una familia de firmas es proporcional a la intensidad, pues las dos rectas de amplitud libre pasan por el origen. Eso identifica una limitación de esa prueba de tangentes. El diagnóstico individual por fase también puntúa cada registro entre las dos barras marginalizando las tres intensidades admitidas. El cálculo sobre el contraste medido de un par es diagnóstico, porque un evento real sólo aportaría uno de los dos registros. Las dos fases se puntúan aquí por separado. La reconstrucción temporal acumulada usa los paquetes de la ventana completa.

## Relectura de los 9/12 históricos

Se aplicó el híbrido congelado a la cronología que V2 había inferido en los doce registros del ensayo anterior. Para los candidatos BUS35/BUS36 se trasladó la ventana de consulta de modo que el instante de torque estimado por V2 cayera en el centro del intervalo de búsqueda. Para los otros generadores se mantuvo la fuente de V2. Se conservaron los nueve aciertos anteriores y se corrigieron dos primeras barras. **El ranking pasó de 9/12 a 11/12.** En el caso de línea seguida de torque, el score BUS35/BUS36 fue $+0,207$. En el torque seguido de carga fue $+3,161$. En ambos casos el conjunto publicado fue {BUS35, BUS36}. El tercer caso, mixto, tenía una pérdida de PMU dentro de la ventana. Se conservó el ranking de V2 y se devolvió el par ante la falta de firma completa. Las tres ubicaciones inciertas quedaron cubiertas, sin una nueva decisión única. Esta relectura retrospectiva de errores conocidos usa una ventana desplazada y un dominio diferente del de calibración. [Resultados históricos por registro](historical.json) · [Código de transferencia](historical.py)

## Resultados en los 16 pares de prueba

Los 32 archivos se generaron y puntuaron. Las predicciones se sellaron en `1b7bdd4` antes de consultar los tiempos y sitios verdaderos para el diagnóstico. [Predicciones](predictions.json) · [Resultados y diagnósticos por par](results.json)

| Localizador condicionado, misma ventana | Primera barra correcta | BUS35 / BUS36 correctas (de 16 cada una) | Una barra | Únicas erróneas | Verdad incluida | Pares con ambas verdades cubiertas |
|---|---:|---:|---:|---:|---:|---:|
| Física, todos los detalles | 17/32 | 4 / 13 | 2 | 1 | 31/32 | 15/16 |
| Referencias empíricas | 22/32 | 8 / 14 | 13 | 3 | 29/32 | 13/16 |
| Híbrido físico y aprendido | 19/32 | 6 / 13 | 5 | 2 | 30/32 | 14/16 |
| Híbrido, sólo coeficiente grueso | 14/32 | 9 / 5 | 4 | 1 | 31/32 | 15/16 |

Los detalles temporales recuperaron cinco primeros lugares frente al control grueso del mismo híbrido. La referencia puramente empírica logró el mejor ranking de estas cuatro rutas. En el lector de catálogo completo V2 se emparejaron 28/32 torques a una distancia máxima de ocho reportes. Catorce coincidieron también en barra. La mezcla anterior de diez generadores y tres dosis alcanzó 16/32, y la sustitución protegida por el híbrido Haar alcanzó 16/32. Estas últimas cifras incluyen los cuatro casos sin un torque emparejado.

| Firma, fasores alineados a la verdad sólo en el diagnóstico | $\Delta_\perp$ pulso / recuperación | $\Delta_{\rm acotada}$ pulso / recuperación | Aciertos en el pulso | Aciertos en recuperación |
|---|---:|---:|---:|---:|
| Física | 0,044 / 0,061 | 2,289 / 3,180 | 18/32 | 17/32 |
| Empírica | < $10^{-12}$ / < $10^{-12}$ | 1,461 / 1,116 | **28/32** | 21/32 |
| Híbrida | 0,048 / 0,061 | 1,290 / 1,283 | **27/32** | 21/32 |

Las distancias son medianas entre los 16 bloques, en unidades de la métrica blanqueada. Una distancia predicha grande tampoco asegura que la firma apunte en la dirección observada. La física predijo más separación acotada en recuperación que en el pulso y acertó 17/32 en recuperación. Sobre exactamente los mismos datos y tiempos, el pulso distingue mejor las fuentes cuando la firma se aprende. Este contraste aporta evidencia de error de representación en la física reducida dentro de este régimen. La caída en la recuperación y el menor ranking cuando se desconoce el instante dejan abiertas la incertidumbre de reloj y la pérdida de separación de la señal.

En el primer par programado se ve cómo cambia una historia. Con BUS35 verdadera, Haar híbrido pasó de log-razón +1,35 a −12,29 en los últimos paquetes y terminó publicando BUS36. Con BUS36 verdadera en el gemelo, terminó en +1,22 y publicó ambas. Son dos archivos procesados de forma independiente. El eje horizontal de la figura usa el tiempo verdadero exclusivamente para la lectura retrospectiva.

![Log-razón entre BUS35 y BUS36 después de cada paquete en el primer par completo](historia_par.png)

Para auditar desde la raíz, ejecutar `python reproducibility/torque_pairs_20261211/audit.py`. Se verifican las huellas de los archivos, la inversión de la calibración y los odds por paquete contra un cálculo independiente por lote. Los comandos de generación y lectura están en [generador de pares](../../cli/paired_torque_plant.py) y [lector congelado](../../cli/paired_torque_reader.py). El siguiente ensayo usa una firma espectral y otros pares independientes. [Confirmación espectral](../torque_spectrum_20261211/README.md)
