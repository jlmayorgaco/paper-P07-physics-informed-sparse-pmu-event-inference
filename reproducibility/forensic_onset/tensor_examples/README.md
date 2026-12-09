# Probabilidad por barra, rama y clase

Los cuatro archivos se obtuvieron al marginalizar las historias del lector móvil del ensayo congelado. Cada archivo usa los 720 reportes y la ventana de inicios `[0,720)`. La evidencia procede del registro completo, incluso cuando se solicita una ventana de inicios más corta. Estos archivos permiten inspeccionar las decisiones publicadas. La calibración y la capacidad de detectar eventos corresponden al lector original.

| Archivo | Consulta de ejemplo |
|---|---|
| [nominal_load_fault.npz](nominal_load_fault.npz) | Demanda en BUS21 y falla en BUS35 |
| [nominal_electrical.npz](nominal_electrical.npz) | Falla en BUS29 y apertura de la línea 1–39 |
| [nominal_mixed.npz](nominal_mixed.npz) | Torque en BUS35 con pérdida de PMU19 en el mismo episodio |
| [noise_quiet.npz](noise_quiet.npz) | Control quieto con una declaración espuria de carga en BUS8 |

`probability[i-1,j-1,c]` contiene la probabilidad de que **al menos un episodio de clase c** con ese activo principal haya comenzado en la ventana solicitada. La diagonal identifica una barra. Las líneas se guardan una sola vez con i < j. Las clases 1–7 siguen la taxonomía de P07. La clase 0 indica ausencia de cualquier inicio asignado a esa celda como activo principal. La probabilidad global de cero inicios se lee en `count_probability[0]`. Dos eventos de una misma clase y sitio cuentan como dos para el conteo y como una sola presencia para su celda.

`mixed_probability[i-1,m]` conserva la probabilidad conjunta de un torque en la barra i y pérdida de la PMU identificada por `pmu_ids[m]` en un mismo episodio. La clase 6 del tensor principal se asigna al generador. El canal 5 cuenta pérdidas clasificadas como episodios independientes. El estado bruto observado de cualquier PMU está en la máscara del registro.

Un `NaN` indica que ninguna historia del catálogo representa esa combinación en esa ventana. Esto incluye tanto combinaciones estructuralmente imposibles como combinaciones físicamente admisibles ausentes del cribado. El [protocolo](../freeze_20261209.json) documenta el inventario del ensayo. Las probabilidades son condicionales al conjunto de historias evaluadas y al modelo de ruido. Se usan todos los pesos archivados, incluidos los del recuento exhaustivo. Se conservan también los logaritmos para inspeccionar valores demasiado pequeños para la exponencial en coma flotante.

~~~python
import numpy as np

with np.load("reproducibility/forensic_onset/tensor_examples/nominal_electrical.npz") as data:
    print(data["probability"][0, 38, 2])  # apertura entre barras 1 y 39
    print(data["count_probability"])      # índice n = número de episodios
~~~

Se comprobó la normalización del conteo de ambos lectores en los 24 registros. Al comparar los pesos por lotes de este exportador con los intervalos publicados a partir de los pesos recursivos retenidos, la mayor distancia de un punto al intervalo archivado fue de 1.24e-10 en probabilidad absoluta.

Desde la raíz del repositorio se puede consultar otra ventana o usar el lector fijo.

~~~powershell
python cli/forensic_tensor.py nominal_load_fault output/BUS21_window.npz --start 166 --stop 183 --method moving
~~~
