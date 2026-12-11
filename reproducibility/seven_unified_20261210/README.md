# Integración forense de las siete clases con ocho flujos PMU

## Alcance publicado

El código, los coeficientes, las referencias y el protocolo se publicaron en `53d89a6` antes de generar la prueba nueva. El lector utiliza exclusivamente las cuatro variables de fasor por flujo y la disponibilidad que contienen los registros actuales de P07. Los sitios de tensión son {2,5,6,10,19,22,29,39}. Se conserva el operador de corrientes de terminal auditado, con dos terminales remotos respecto de su tensión asociada. Este ensayo no añade canales abc, frecuencia o ROCOF medidos.

Las clases registradas son

| Código | Evento | Activo que debe informar |
|---|---|---|
| 1 | Falla en derivación | Barra |
| 2 | Apertura y reposición de línea | Dos barras de la rama |
| 3 | Pulso de torque | Generador |
| 4 | Pulso de carga | Barra de carga |
| 5 | Pérdida de PMU | PMU |
| 6 | Torque con pérdida cercana de PMU | Generador y PMU |
| 7 | Sesgo instrumental | PMU |

Las cuatro primeras intervenciones se generan con la planta ANDES. La pérdida y el sesgo de PMU se aplican como perturbaciones instrumentales de los reportes. La clase mixta combina torque físico con pérdida instrumental. La prueba es offline, con registros de 24 segundos a 30 Hz. Se estudian hasta dos pulsos modelados separados por al menos 100 reportes, más las pérdidas observadas. El torque y su pérdida asociada pueden estar a menos de ocho reportes y formar un único episodio mixto.

## Qué quedó integrado

1. **Barrido de todo el registro por familia.** El barrido gaussiano considera todos los inicios y todos los activos de cada familia. Conserva tres líderes temporales por familia, alternativas de fuente y barridos condicionales de un segundo evento. Las pérdidas medidas también proponen torques cercanos en todos los generadores. El cribado de historias sigue siendo una aproximación.
2. **Firmas calibradas y continuación.** Se reutilizan las 39 referencias de falla y los bancos nominales existentes. Se generaron además 75 referencias aisladas de pulso completo para 46 líneas, diez generadores y diecinueve cargas. Setenta y una completaron ANDES. Fallaron las aperturas 16–19, 19–20, 22–35 y 29–38. Sus candidatos conservan un respaldo de escalón o físico, explícito en `fit.json`. Las cuatro líneas programadas en la prueba son 16–17, 6–7, 21–22 y 28–29.
3. **Estado de recuperación.** La media de cada respuesta calibrada se conserva durante 54 reportes. Su continuación se ajusta a treinta reportes adicionales de calibración mediante el operador de observabilidad del modelo físico y se transfiere al estado. Se evita así imponer un corte artificial de firma a los 54 reportes.
4. **Amplitudes marginalizadas para proponer historias.** Una historia de cero, uno o dos pulsos tiene un prior positivo N(1,.5²). La evidencia se integra en el sustituto gaussiano, con integración de cuadrante bivariante y una vía estable para colas negativas. El prior temporal y de fuente penaliza cada pulso por log(T K).
5. **Reevaluación dinámica.** Las historias retenidas por diversidad de clase se evalúan en todo el registro mediante un IEKF con cambios explícitos de modo. El estado tiene cuarenta variables físicas y cuatro coordenadas OU de torque sobre modos del grafo. Tau=.6 s y desviación estacionaria .005 p.u. son elecciones fijadas antes de la prueba. Se integran las covarianzas de llegada y despeje. Las historias que fallan numéricamente se registran y se excluyen de la normalización condicionada.
6. **Localización condicional.** Las fallas usan el lector de amplitudes independientes de fase de 39 barras y su umbral previamente calibrado. Línea, torque y carga usan las nuevas firmas nativas de cada clase. Se estima la deriva angular común con 48 reportes anteriores y se elimina de tensión y corriente, conservando las magnitudes. Se permite registro temporal +/-4 reportes. Las PMU que faltan en la ventana se excluyen de ambas firmas y observaciones, con un mínimo de tres flujos completos. Las listas de estas tres clases son rankings, sin garantía de cobertura calibrada.
7. **Salida conjunta.** Las pérdidas se extraen de las máscaras y se combinan con torque cercano. Se guardan llamadas, clase, activos, conjunto o ranking de ubicación, tensor de presencia por celda, tensor generador–PMU para mixtos y distribución del conteo. Las probabilidades son normalizaciones de las historias retenidas y de la regla condicional de fuente. Su calibración respecto de la planta no está demostrada.

## Ecuaciones ejecutadas

El sustituto afín genera innovaciones e y firmas v_e para cada activo/inicio. Se calculan u_e=v_e' S^-1 e y G_ef=v_e' S^-1 v_f. Para una historia de n pulsos, con amplitudes positivas y precisión lambda=4,

    H = G + lambda I,
    m = solve(H, u + lambda 1),
    C = H^-1.

La evidencia relativa integrada es

    log BF = -.5 n lambda + .5 (u+lambda 1)' m
             + .5 n log(lambda) - .5 logdet(H)
             + log P[N(m,C)>=0] - n log Phi(sqrt(lambda)).

El modelo no lineal reevaluado usa los sellos eléctricos de cada modo y la dinámica de máquinas. La recuperación estocástica añade eta de dimensión cuatro, con eta_(k+1)=exp(-dt/tau) eta_k+nu_k y covarianza sigma²[1-exp(-2dt/tau)] I. Eta modifica el torque mediante los cuatro modos eléctricos. El integrador conserva esa dependencia en su jacobiano. El IEKF corrige el estado con un máximo de tres pasos de Gauss–Newton por reporte y prior fijo.

La decisión final de clase e historia usa la verosimilitud predictiva de la reevaluación no lineal y el prior de conteo/tiempo. La evidencia de amplitudes del sustituto se utiliza en el cribado. La localización calibrada condicionada a la clase se aplica después y no vuelve a multiplicar la evidencia de los mismos reportes.

## ¿Es óptimo?

La eliminación de amplitudes por fase tiene mínimo global explícito en su modelo de firma. La marginalización de amplitudes es exacta en el sustituto gaussiano, salvo integración numérica del cuadrante. Las recursiones gaussianas conservan la evidencia de ese modelo condicionado a sus covarianzas y coeficientes.

El problema completo usa dinámica no lineal, covarianzas y priors estimados, un catálogo finito, selección de tiempos e historias, reevaluación IEKF y una localización condicional. No se ha demostrado un óptimo global para ese conjunto de operaciones. La masa omitida por el cribado y la exclusión de hipótesis numéricamente fallidas no tienen una cota certificada en esta integración. La validación de siete clases es la evidencia que puede sostenerse para esta versión.

## Diseño prospectivo

Hay cuatro bloques independientes de semillas, con siete registros emparejados por bloque. Las familias son carga–falla, línea–torque, pérdida–sesgo, mixto, falla–línea, torque–carga y operación tranquila. Hay 28 archivos programados y 44 episodios, con ocho episodios de cada clase 1–4 y cuatro de cada clase 5–7. Se varían sitios, instrumentos, dosis, tiempos, inercia y ruido. La planta se mantiene en el mismo IEEE-39 y el mismo operador sintético. Los lectores reciben sólo ID opaco y reportes.

El comparador es `Reader(CorotatingGrid)` sin cambios. Ambos lectores usan los mismos archivos. El matching es uno a uno por tiempo, con tolerancia de ocho reportes, antes de evaluar clase y activo. La clase mixta exige ambos activos. Un fallo conserva todos sus episodios en el denominador y no puede ganar conteo correcto. Se informan extras, falsas cargas en BUS8 y alarmas en los controles.

## Reproducción y pruebas

`cli/seven_unified_trial.py` admite reference-plan, reference-generate, fit, freeze, generate, predict y grade. La generación de referencias y prueba usa ANDES. La inferencia bloquea sus importaciones y usa sólo el caso estático y los bancos archivados. Todos los archivos se enlazan por hashes.

`python -m pytest tests/test_seven_integrated.py tests/test_forensic_sweep.py tests/test_phase_signature.py -q` pasó diez pruebas. Incluyen evidencia frente a integración directa, colas extremas, composición mixta, sensibilidad del integrador OU y regresiones del barrido y de las amplitudes.

Los archivos development*.json corresponden a registros ya evaluados que se usaron para diagnosticar el método. No se combinan con los resultados nuevos. La prueba de desarrollo final corrigió la detección y la fuente del caso línea–torque que antes se perdía. Los resultados prospectivos se incorporan después de sellar las predicciones.

## Resultado de la primera prueba sellada

Los datos nuevos y las predicciones ciegas se publicaron en `f806787`, antes de puntuar. ANDES completó 27 de los 28 archivos. Falló el registro falla–línea del bloque 1, con dos episodios. Ambos permanecen en el denominador de 44. Las fallas de ambos lectores incluyen ese mismo archivo de generación.

| Métrica | Lector anterior | Integración |
|---|---:|---:|
| Detección por matching temporal | 37/44 | 40/44 |
| Clase correcta | 35/44 | 39/44 |
| Tiempo, clase y activos correctos | 35/44 | 38/44 |
| Conteo correcto | 22/28 | 25/28 |
| Declaraciones extra | 0 | 0 |
| Controles tranquilos con alarma | 0/4 | 0/4 |
| Falsas cargas en BUS8 | 0 | 0 |

| Clase | Episodios | Detección integrada | Clase correcta | Diagnóstico completo |
|---|---:|---:|---:|---:|
| Falla | 8 | 7 | 7 | 7 |
| Línea | 8 | 7 | 7 | 7 |
| Torque | 8 | 6 | 6 | 5 |
| Carga | 8 | 8 | 8 | 8 |
| Pérdida de PMU | 4 | 4 | 4 | 4 |
| Mixto | 4 | 4 | 3 | 3 |
| Sesgo de PMU | 4 | 4 | 4 | 4 |

Se evaluaron las siete clases y se mejoró el diagnóstico conjunto, pero el objetivo de alta exactitud sigue abierto. Dos pulsos de torque de BUS39 se perdieron. El mixto de BUS39 con pérdida de PMU29 se interpretó como pérdida sola. En otro registro, el modo dinámico identificó correctamente BUS32 y la localización condicional lo cambió a BUS30. Es una regresión de la regla de fuente y queda registrada.

La auditoría reprodujo los datos, las 71 referencias válidas de pulso, los scores y tensores condicionados, el conteo, los activos mixtos, el matching conjunto y una reevaluación OU. Hubo cuatro historias alternativas rechazadas numéricamente. Esas exclusiones están en las predicciones y limitan la interpretación probabilística. Diez pruebas de regresión pasaron.

Una hipótesis inicial de diferencia de base de torque medio fue descartada al inspeccionar ANDES. Los parámetros se convierten a base del sistema y el incremento aplicado a la ecuación de tm es compatible con el predictor. La investigación sucesora examina el ruido de velocidad uniforme: implica distintos niveles de torque incierto según la inercia y puede ocultar eventos en máquinas de alta inercia. Los resultados de esta primera prueba se conservan sin cambios.
