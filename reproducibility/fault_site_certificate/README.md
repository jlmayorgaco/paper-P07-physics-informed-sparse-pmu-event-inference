# Localización de una falla en BUS35 o BUS23 con ocho PMU

El ensayo distingue tres preguntas. ¿Qué masa puede perder el tensor al podar historias? ¿Las mediciones contienen información para distinguir estas barras? ¿Cuándo justifica esa información publicar una sola ubicación? Los fasores proceden de ANDES en IEEE-39. La inferencia usa el modelo reducido de P07 y los canales de tensión y corriente de las PMU de las barras 2, 5, 6, 10, 19, 22, 29 y 39. Los lectores físicos procesan un registro anónimo sin importar el simulador.

## Cota para cualquier diagnóstico del tensor

La historia $h$ tiene masa $w_h=\pi_h\prod_k p_h(y_k\mid y_{<k})$. En el IEKF, cada factor es la densidad gaussiana predictiva evaluada **antes** de la corrección iterada. Para los canales presentes, $S_{h,k}=H_{h,k}P^-_{h,k}H_{h,k}^{\top}+R_k\succeq R_k\succ0$. La energía del residuo es no negativa y el determinante es monótono en ese orden. Si se observan $m_k$ coordenadas,

$$
\log p_h(y_k\mid y_{<k})
\le c_k=-\tfrac12\{m_k\log(2\pi)+\log\det R_k\}.
$$

Un reporte vacío tiene $c_k=0$. El código resta $c_k$ a cada incremento de todas las historias. En estas coordenadas cada incremento es no positivo. Así, el peso parcial de cualquier historia, incluido su prior, es una cota superior de su peso final. Esta propiedad vale para los puntajes predictivos del IEKF congelado y sus escalas por registro.

Sean $Z_R$ la suma de pesos completos retenidos, $Z_D$ la masa no normalizada omitida y $U_D$ la suma de las cotas superiores de los omitidos. Entonces

$$
\delta=\frac{Z_D}{Z_R+Z_D}\ \le
\bar\delta=\frac{U_D}{Z_R+U_D}.
$$

El posterior del catálogo completo se descompone como $P=(1-\delta)P_R+\delta P_D$. Las historias de $P_R$ y $P_D$ tienen soportes disjuntos, por lo que $\lVert P-P_R\rVert_{\rm TV}=\delta$. Para cualquier celda o conjunto $A$ del tensor cuyo peso retenido es $q=P_R(A)$,

$$
(1-\bar\delta)q\le P(A)\le q+\bar\delta(1-q).
$$

Para un sitio individual con una única historia retenida, el extremo superior se reduce a $q$. Una región alcanza 90 % de masa de modelo certificada si $(1-\bar\delta)P_R(A)\ge0.90$. El 1 % de tolerancia controla el error numérico por poda. La dinámica aproximada puede asignar alta probabilidad a una barra equivocada aunque $\delta=0$.

**Aplicación a las 39 barras.** Condicional a una falla en barra y su inicio estimado, hay 39 historias equiprobables. Evaluamos la fase activa para todas y completamos siempre las dos rivales de interés. Para cada otra barra se comprueba, cada 16 reportes de recuperación, si su masa superior es inferior a la mejor masa completa multiplicada por $0.01/(0.99\times39)$. Sumando esta condición sobre todas las podas resulta $\bar\delta\le0.01$. El lector ordena los pesos retenidos hasta reunir la masa certificada deseada.

**Aplicación al banco anterior.** La hipótesis nula, los 122 eventos individuales por inicio y los pares cronológicos disjuntos forman otro universo. Si el primer evento comienza en $t$ y dura $d$, quedan $122\max(0,N-t-d)$ segundas intervenciones. Se agrupan las historias omitidas por instante inicial y conteo. Antes del inicio comparten el puntaje exacto de continuidad. Después, el techo gaussiano proporciona una cota por grupo. Se descuentan del grupo las historias ya retenidas y se incluye el prior $(122N)^{-n_h}$. En el [registro anterior nominal_f01](historical_f01_global.json), cada variante retuvo 13 historias y dejó 3 165 618 900 fuera. La cota global redondea a 1. Ese resultado impide certificar una ubicación global en ese registro. El cálculo tampoco establece que la masa omitida real se acerque a 1.

## Prueba de separabilidad y calibración

El ensayo inicial se congeló en `128ace7`. Se reservaron tres pares de referencia, nueve de calibración y ocho de prueba. Cada par comparte reloj, perturbaciones previas, inercia y ruido, con una realización de falla en BUS23 y otra en BUS35. Un archivo dura 24 s. La planta incluye inercia nominal o aumentada un 20 % y ruido instrumental nativo con o sin ruido complejo adicional. El reloj de falla se estima a partir de la mayor caída conjunta de las ocho magnitudes de tensión entre dos reportes completos adyacentes.

- **Control de información de las ocho PMU.** Tres pares de referencia forman centroides independientes para ambas fuentes. Se resta el nivel previo, se respetan los períodos angulares y se escalan los 32 canales. Tres promedios de cinco reportes describen la falla y seis promedios de diez describen los primeros dos segundos de recuperación. La distancia al centroide más cercano da una decisión por fase. Este lector recibe las mismas PMU, con etiquetas disponibles únicamente en las referencias. El IEKF usa la recuperación hasta el final del archivo.
- **Conjunto calibrado de 39 sitios.** Para el sitio $b$, calculamos el menor de dos déficit de log-evidencia frente al ganador de fase, uno durante la falla y otro sobre todo el registro. Para un sitio podado usamos su cota superior al calcular el segundo déficit. En cada barra de calibración tomamos el estadístico de orden $\lceil(9+1)0.90\rceil=9$ del déficit de la barra verdadera y usamos el mayor de ambos umbrales. El conjunto publicado reúne los sitios que pasan este criterio y la región de masa certificada del modelo. Bajo intercambiabilidad de los padres de calibración y prueba dentro de cada fuente ensayada, el argumento del rango da al menos 90 % de cobertura marginal para esa fuente. La garantía promedia sobre calibración y observación nueva. Las otras 37 fuentes carecen aquí de calibración etiquetada.
- **Sellado.** El umbral obtenido fue cero. Los centroides y el umbral se publicaron en `95f5acd` antes de generar las 16 observaciones reservadas. El [protocolo](freeze.json) y la [calibración](calibration.json) fijan las reglas, fuentes de código y versiones.

En las fallas aisladas, el conjunto de 39 sitios entregó la barra verdadera como única opción en 16/16 registros. En los 16, el inicio estimado quedó un reporte después de la orden al simulador. La lectura podó 590 de 624 trayectorias **antes de terminar su recuperación**. Se completaron todas por separado para auditoría. El mayor límite certificado fue $3.39\times10^{-6}$. La mayor masa efectivamente omitida fue $3.57\times10^{-67}$. El control de centroides distinguió ambas fuentes en 8/8 pares para cada barra tanto en la fase activa como en la recuperación. [Decisiones y evidencia exhaustiva](test_scores.json) · [Resultados por padre y fuente](test_results.json)

## Qué cambia con una carga anterior en BUS8

El control `8ced51e` se congeló antes de puntuar la prueba reservada. Se añadió una carga previa del 10 % en BUS8 a los mismos 16 registros, manteniendo los demás factores y regenerando la trayectoria ANDES. Al comparar las dos historias físicas se les proporcionó la misma carga con inicio conocido. El reloj de la falla se estimó con las ocho PMU. Se midió por separado la contribución de los reportes activos y la contribución posterior al despeje. [Diseño pareado](context_freeze.json)

| Condición | BUS23 real, elección física final | BUS35 real, elección física final | Aciertos del lector de centroides, activa / recuperación |
|---|---|---|---|
| Falla aislada | BUS23 en 8/8 | BUS35 en 8/8 | 16/16 y 16/16 |
| Carga BUS8 seguida de falla | BUS23 en 8/8 | BUS23 en 8/8 | 16/16 y 16/16 |

Con BUS35 real tras la carga, la fase activa favoreció a BUS35 en tres padres y a BUS23 en cinco. La recuperación favoreció a BUS23 en los ocho. La mediana de su contribución a las log-odds de la barra verdadera fue −115.01 con covarianza fija y −51.14 con incertidumbre física al despeje. La segunda variante redujo el error de evidencia y conservó el diagnóstico final equivocado en los ocho. Esto sitúa parte del fallo durante la intervención y otra parte en la recuperación de la historia compuesta. El diseño permite demostrar información discriminante en las ocho PMU bajo estas condiciones. No identifica por separado el error en la media dinámica, los parámetros eléctricos o la covarianza. [Resultados del control](context_results.json)

## Regla de publicación entre BUS23 y BUS35

Para una falla cuya clase y dos fuentes rivales se han establecido, se evalúan las dos historias completas, con masa omitida cero dentro del par. Sea $D_A=\ell_{35,A}-\ell_{23,A}$ la diferencia activa y $D_F=\ell_{35,F}-\ell_{23,F}$ la de todo el registro. Bajo priors iguales, superar 90 % requiere un margen de $\log 9$. Se entrega una sola barra si ambos márgenes, orientados a favor de esa barra, alcanzan $\log 9$ y los dos centroides de las PMU también la eligen. En los demás casos se entrega $\{23,35\}$. Con una ventana de fases incompleta el lector conserva ambas opciones. La región de dos barras expresa incertidumbre de ubicación para una sola falla.

Esta regla se diseñó después del control con BUS8 y se publicó en `0d3e9e1` antes de generar otra prueba. Para ocho pares físicos nuevos se cruzaron ambas fuentes y la presencia de la carga previa, dando 32 registros nuevos con ruido e inercia balanceados. La ubicación y el primer reporte de la carga previa son entradas conocidas del contraste cuando la carga existe. [Protocolo de confirmación](pair_freeze.json)

En la confirmación, las 16 fallas aisladas recibieron una barra correcta. Tras una carga previa, las ocho fallas en BUS23 recibieron BUS23 y las ocho en BUS35 recibieron el conjunto {BUS23, BUS35}. La barra verdadera quedó incluida en 32/32. Hubo 24 ubicaciones únicas correctas, ocho conjuntos de dos y cero ubicaciones únicas equivocadas. Son ocho grupos emparejados y 32 registros con dos fuentes posibles. La regla de desacuerdo todavía requiere validación para otras fuentes o una carga anterior de identidad desconocida. [Resultados de confirmación por registro](pair_results.json)

![Evidencia por fase para BUS35 y conjuntos emitidos en la confirmación](paired_evidence.png)

## Reproducir un diagnóstico

Desde la raíz del repositorio, con NumPy y SciPy, se puede extraer la prueba y leer un archivo:

```powershell
python -m zipfile -e reproducibility/fault_site_certificate/test_pmu.zip output/site_demo
python cli/fault_site_read.py output/site_demo/80cf1d358278852b.npy output/site_demo_result --audit
python cli/fault_pair_read.py output/site_demo/80cf1d358278852b.npy output/site_demo_pair.json
python -m zipfile -e reproducibility/fault_site_certificate/pair_pmu.zip output/site_pair_demo
python cli/fault_site_read.py output/site_pair_demo/a528bd473517199e.npy output/site_pair_result --pair --bus8-start 177
python scripts/verify_fault_site_certificate.py
```

En el catálogo de 39 barras, `tensor.npz` contiene los límites inferior y superior de forma $39\times39\times8$ y el conjunto de sitios. Solo se rellenan los marginales compatibles con el catálogo condicional. En el modo `--pair`, el archivo guarda la probabilidad física condicional y el conjunto final por separado. Un desacuerdo con las firmas medidas puede ampliar el conjunto incluso con probabilidad física próxima a uno. Para el lector del par se puede suministrar `--bus8-start N`, donde $N$ es el primer reporte afectado por una carga anterior conocida. Para certificar el libro de historias del lector previo se usa `cli/fault_site_read.py <pmu.npy> <carpeta_nueva> --ledger <decisions.json>` con el archivo de ese mismo registro. Los ZIP guardan mediciones y auditoría nativa. Los JSON de decisiones, resultados y protocolos permanecen separados.
