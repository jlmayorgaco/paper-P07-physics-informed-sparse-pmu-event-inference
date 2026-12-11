# Firma espectral espacial del torque y confirmación independiente

El ensayo de paquetes Haar compara la evolución temporal de los fasores. Durante el desarrollo, al variar el reloj, la duración y las condiciones de recuperación, aun las firmas híbridas produjeron errores BUS35/BUS36. Se registró una segunda pregunta. ¿Puede la **distribución espacial de la potencia oscilatoria por banda** distinguir las fuentes en un solo archivo PMU, aunque el instante del pulso sea incierto?

## Firma y estimador

Se usa la misma ventana de 192 reportes a 30 Hz que en el primer ensayo. Se retira la línea de tendencia y se aplica una ventana Tukey de parámetro 0,25. Sea $z_f\in\mathbb C^{32}$ el vector de Fourier a frecuencia positiva de los 32 canales de las ocho PMU, después de centrar los fasores, ajustar los saltos de ángulo y escalar las unidades como en P07. Es proporcional a los coeficientes de la señal analítica de cada canal. Para una banda $B$ se calcula

$$
C_B=\frac{1}{|B|}\sum_{f\in B}z_fz_f^*,\qquad
F_B=\frac{C_B}{1+\operatorname{tr} C_B}.
$$

En el caso ideal de un desplazamiento temporal global, el factor $e^{-i2\pi f\tau}$ aparece en todos los canales y se cancela en $z_fz_f^*$. Esto motiva el uso de relaciones espaciales cuando el reloj es incierto. Las fronteras, la eliminación de la tendencia y el taper limitan esa invariancia en un registro real. Las cuatro bandas usan los índices positivos 1–3, 4–8, 9–15 y 16–24, separados por $30/192$ Hz. El término 1 regulariza las bandas con poca energía.

El desarrollo disponía de los 31 pares de aprendizaje y calibración del primer ensayo. Se exploraron matrices cruzadas y sus partes diagonales, sustracción de la media o la mediana espacial y combinaciones. La selección registrada entre cuatro representaciones y tres regularizaciones usó validación dejando fuera un par completo cada vez. Resultaron empatadas en 55/62 la potencia relativa y la combinación de potencia y términos cruzados espaciales. El orden de desempate fijó como primaria la primera. Su característica es $f=[\log(10^{-4}+\operatorname{diag} F_B)]_B$, de dimensión 128. El ganador conserva magnitudes relativas por frecuencia y terminal. El control con matrices complejas conserva además relaciones de fase. El procedimiento espectral usa bandas fijas. Una descomposición Hilbert–Huang completa requeriría extraer modos intrínsecos y comparar su variabilidad entre trayectorias. [Selección con los datos de desarrollo](training.json) · [Implementación de las firmas](../../models/paired_torque_spectrum.py) · [Método Hilbert–Huang original](https://doi.org/10.1098/rspa.1998.0193)

Para cada fuente se calculó también la firma de P07 a partir de sus ecuaciones de red y máquinas con torque nominal, tres duraciones y tres tiempos. Esa referencia física aporta una observación equivalente a la media de clase

$$
m_b=\frac{n_b\bar f_b+f^{\rm fis}_b}{n_b+1}.
$$

Con $S$ igual a la covarianza residual agrupada dentro de las dos fuentes y $\lambda>0$ fijada con desarrollo, la solución del sistema lineal y la log-razón de trabajo son

$$
(S+\lambda I)w=m_{35}-m_{36},\qquad
\Lambda=w^\top\left(f-\frac{m_{35}+m_{36}}{2}\right).
$$

La escala de la regularización depende de la traza de la matriz de Gram de desarrollo. El código resuelve el sistema en el espacio de muestras mediante la identidad de Woodbury. Para observaciones gaussianas de covarianza común conocida y priors iguales, el discriminante correspondiente es la decisión de Bayes de mínimo error. En este experimento las medias y covarianzas son estimadas y la gaussianidad en estas coordenadas es un supuesto de trabajo. Se procesa la ventana completa. El primer ensayo produce una trayectoria de evidencia por paquete y este segundo obtiene un score espectral por registro.

## Protocolo de confirmación

El generador usa la misma distribución de torque, inercia, ruido, duración y apertura previa del ensayo Haar, con nuevas semillas y un archivo por fuente en cada par. Se reutilizaron exclusivamente los datos de desarrollo anteriores para entrenar el candidato espectral. Otros 19 pares se utilizaron para fijar una regla de publicación por cobertura a nivel de par. Se congeló el umbral antes de generar los 16 pares finales. El comparador Haar conservó su modelo y su umbral originales. Las dos rutas recibieron el mismo archivo, la misma ventana y la misma información previa sobre el tipo de evento y las dos ubicaciones candidatas. La ruta espectral se benefició de 31 pares etiquetados para ajustar la firma frente a 12 para el híbrido Haar. La comparación mide los métodos tal como se entrenaron. Aislar el efecto de la representación exigiría igualar también ese presupuesto. [Diseño y reglas congelados](protocol.json) · [Ensayo original por fases](../torque_pairs_20261211/README.md)

Para cada barra candidata se invierte el déficit de su score frente a la rival. Se calibra con el mayor déficit de las dos fuentes verdaderas de cada par. Con 19 pares, la posición 18 da una cobertura marginal objetivo del 90 % para un nuevo par intercambiable. Un conjunto vacío se amplía a ambas barras. Esta propiedad aplica al dominio registrado y a cada método preespecificado. La tasa de error condicionada a publicar una sola barra se mide aparte. [Calibración conformal por rangos](https://arxiv.org/abs/2107.07511)

## Resultados de confirmación

Los 32 registros de prueba y los 38 de calibración se generaron con ANDES. La firma primaria se registró en `6b1aec9`, los umbrales en `42d76c0` antes de generar prueba, y las predicciones ciegas en `b9e520b` antes de puntuar. [Umbrales](fit.json) · [Predicciones](test_predictions.json) · [Resultados por brazo y bloque](results.json)

| Firma | Primera barra correcta | BUS35 / BUS36 correctas (de 16 cada una) | Una barra | Únicas erróneas | Verdad incluida | Pares cubiertos completos |
|---|---:|---:|---:|---:|---:|---:|
| Potencia relativa, primaria | **28/32** | 12 / 16 | 31 | 4 | 28/32 | 12/16 |
| Términos cruzados con sustracción espacial | 27/32 | 14 / 13 | 21 | 2 | 30/32 | 14/16 |
| Combinación, secundaria | 30/32 | 14 / 16 | 32 | 2 | 30/32 | 14/16 |
| Términos cruzados directos | 28/32 | 12 / 16 | 14 | 1 | 31/32 | 15/16 |
| Híbrido Haar anterior, mismo registro | 21/32 | 8 / 13 | 4 | 2 | 30/32 | 14/16 |

La primaria sumó siete aciertos frente a Haar. En cuatro pares acertó más fuentes, en doce empató y en ninguno acertó menos. El contraste de signos bilateral por bloques da $p=0,125$. El ensayo muestra una mejora observada y todavía tiene poca potencia para estimar su magnitud fuera del panel. El brazo secundario de 30/32 quedó como comparación. La regla primaria quedó fijada en potencia relativa antes de prueba.

Con umbral $\Lambda= \pm 0,250535$, la primaria devolvió una barra en 31/32 ocasiones, de las cuales cuatro fueron incorrectas. La cobertura empírica por bloque, 12/16, quedó por debajo del objetivo marginal de diseño. En 18 registros aislados acertó 18. En los 14 con una apertura y reconexión de LINE16-17 previa acertó 10. Los cuatro errores fueron BUS35 como BUS36 y recibieron una decisión única. Estos datos identificaron una condición para el ensayo posterior del detector de maniobra previa. [Validación de la regla de publicación](../torque_context_20261211/README.md)

### Cuánto aportó el ajuste con datos

Una ablación diagnóstica posterior mantuvo la característica ganadora y su regularización, y resolvió en 128 dimensiones las ecuaciones del discriminante. Con la covarianza estimada en los 31 pares de desarrollo, los centroides puramente físicos acertaron 16/32, los puramente empíricos 28/32 y los empíricos con la referencia física 28/32. Con sólo los doce primeros pares para ajustar el discriminante fueron 16, 26 y 27 respectivamente. La selección de representación y regularización usó los 31 pares en ambos cálculos. Así, la firma contiene información aprendible de las PMU, mientras que este panel no muestra un incremento de top-1 por el ancla física sobre la media empírica de 31 pares. La física suministra la referencia y un contraste auditable de su discrepancia.

### Transferencia al lector V2

Se aplicó sin ajuste la firma espectral al primer panel, como análisis secundario. Localizó correctamente 27/32 al conocer la clase y las dos fuentes candidatas. Al reemplazar una fuente únicamente cuando V2 ya detectó torque en tiempo y la colocó en BUS35/BUS36, los diagnósticos correctos en tiempo, clase y barra pasaron de **14/32 a 25/32**. V2 emparejó 28 torques. En esas 28 declaraciones, la integración espectral emitió 25 ubicaciones únicas, con tres erróneas. No modifica el reloj ni rescata una detección ausente. En los doce registros históricos la primera barra pasó de 9/12 a 11/12, con nueve decisiones de V2 conservadas por quedar fuera de este par. La nueva regla publicó BUS35 en el torque seguido de carga, y ambas barras en el caso tras apertura de línea y en el mixto con datos insuficientes. Se trata de transferencia retrospectiva con la ventana centrada en el inicio inferido por V2. [Transferencia por registro](transfer.json) · [Procedimiento](transfer.py)

La auditoría `python reproducibility/torque_spectrum_20261211/audit.py` reconstruye la característica primaria a partir de potencias de Fourier, verifica los scores, umbrales y conjuntos y reproduce los controles de centroides y el contraste por bloques. Los sellos permiten recorrer las etapas con [el controlador del experimento](../../cli/spectral_torque_trial.py).
