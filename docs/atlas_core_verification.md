# Verificación del core algebraico del atlas

`models/atlas_core.py` contiene identidades matemáticas pequeñas. No ejecuta un
observador, no consume archivos de PMU y no produce resultados de detección.
Las pruebas se limitan a álgebra numérica y cuadratura escalar.

## Interfaz y alcance

- `electrical_power(E, K, delta)` calcula
  `Re{V * conj(K @ V)}`, con `V = E exp(j delta)`, magnitudes `E` reales y
  acoplamiento complejo `K`.
- `secant_stiffness(E, K, delta0, delta1)` usa la identidad de diferencias de
  seno/coseno expresada con la fase media y `sinc`. Comprueba la igualdad exacta
  entre los dos extremos entregados, incluidos cambios angulares grandes. El
  término propio `K[i,i] |E[i]|²` no depende del ángulo y no aparece en la
  secante. Esta igualdad no estima ni conoce la trayectoria entre extremos.
- `parity_project(A, y, R, mask)` toma el complemento ortogonal, en coordenadas
  blanqueadas por la covarianza, de la imagen del operador restringido a las
  mediciones disponibles. Devuelve residuo y proyector en coordenadas
  blanqueadas. Admite operadores y datos reales o complejos, y covarianza
  Hermitiana definida positiva. La máscara representa coordenadas disponibles;
  no presupone fase de corriente completa ni una máscara PMU particular.
- `marginalize_arrival` implementa `N(O μ, R + O P Oᴴ)` para el modelo lineal
  gaussiano de estado de llegada. `gaussian_logpdf` devuelve densidad
  normalizada real o gaussiana compleja circular propia. La evidencia de
  amplitud integra una amplitud escalar gaussiana real mediante la covarianza
  `R + σ² h hᵀ`, incluyendo la normalización. No resuelve un MHE no lineal ni
  estima priors a partir de una historia.

## Comprobaciones

Las pruebas contrastan la secante con `Pe` evaluado directamente en ambos
extremos y con el límite de Jacobiano; usan acoplamientos complejos para fijar
signos. Para paridad, dos operadores de distinta parametrización con la misma
imagen producen el mismo proyector y residuo, aunque las columnas individuales
cambian. También se contrasta la máscara con el problema reducido explícito y
se verifica residuo nulo cuando `A` tiene rango fila completo.

La marginalización de llegada y la evidencia de amplitud se cotejan con
integrales numéricas normalizadas en casos escalares; la densidad de amplitud
también se compara con una evaluación independiente de la normal multivariada.
Estas verificaciones algebraicas no son una simulación IEEE-39, no reproducen
el atlas completo y no muestran mejora de sensibilidad, falsas alarmas,
identificabilidad o tiempo de ejecución. La secante requiere dos extremos, y la
paridad solo elimina contribuciones dentro de la imagen del operador recibido.

Una revisión adicional contrasta la densidad compleja propia con su
representación real de dimensión doble, incluyendo observaciones de tipo real
y media compleja. También se rechazan covarianzas no hermitianas. El conjunto
actual de pruebas del core y del horizonte móvil suma 13 casos.

Ejecutar desde la raíz del repositorio:

```powershell
python -m pytest tests/test_atlas_core.py
```

## Referencia lineal de horizonte móvil

`models/linear_mhe.py` añade `solve_linear_mhe`, un suavizador Kalman + RTS
para `x[t+1] = F[t] x[t] + B[t] a + w[t]` y
`y[t] = H[t] x[t] + D[t] a + v[t]`. Admite matrices fijas o variables en el
tiempo, prior gaussiano finito de llegada, covarianzas de proceso y observación
definidas positivas, máscara por reporte y una amplitud gaussiana constante
opcional. La dimensión de estado físico está limitada a 30 y el horizonte a 45.
Las filas ausentes no entran en la actualización ni en la evidencia; sus valores
pueden ser `NaN`. El ruido de proceso aumentado para una amplitud estática es
singular a propósito, aunque `Q` para el estado físico debe ser definida
positiva.

Devuelve la media MAP suavizada y bloques de covarianza de cada estado, el
posterior filtrado del estado final, el posterior de amplitud cuando existe y
la log-evidencia normalizada de las observaciones efectivamente disponibles.
Pruebas comparan esas cantidades con una construcción batch independiente de
la gaussiana conjunta. También verifican la no influencia de NaN enmascarados,
la propagación del prior de llegada sin observaciones y una intervención
constante solo en observación.

Esto es un óptimo de referencia para el modelo lineal gaussiano especificado.
Una DAE no lineal requeriría iteración sobre la trayectoria y no tendría aquí
garantía global. El solver no está integrado en el reader de siete clases y no
es evidencia de rendimiento, sensibilidad o falsas alarmas de ese sistema.

```powershell
python -m pytest tests/test_linear_mhe.py
```
