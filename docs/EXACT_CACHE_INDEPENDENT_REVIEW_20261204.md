# Revisión técnica independiente de caché — 4 diciembre 2026

Revisión estática de `models/exact_load_cache.py`, su instalación en `models/bank_review_variants.py`, la telemetría de `cli/native_development.py` y el `LoadReplay.initialize` archivado en `output/reproducibility/runtime/src/postfault_load_replay.py`. No ejecuté modelos ni usé resultados de corrida para inferir equivalencia o aceleración.

## Dictamen

**Sin bloqueo de corrección visible para el uso acotado actual.** La variante real se llama `bank-cached`: instala el wrapper en `self.previous.incumbent.postfault.load_replay.initialize`. Es memoización opcional de una inicialización de trayectoria; no cambia el estimador, los scores, las reglas de decisión ni convierte la evaluación en un MHE nuevo.

## Revisión de clave y efectos

- **Entradas efectivas cubiertas — PASS en el modelo fijado.** El original consulta `y` hasta `start-1`, `first`, `start`, `anchor_at_clearance` y el diccionario `shared`. La clave conserva el prefijo numérico (dtype, forma y bytes), serializa `first` y todo `shared`, y distingue inicio, anclaje y generación. El contrato coincide con el original: no usa muestras futuras al inicializar.
- **Parámetros SwingNull cubiertos — PASS en el runtime archivado.** La firma serializa `p`, `f`, `fields`, `normal`, `start` y `zeros`. Eso incluye las matrices de red/maquina y entradas consumidas por `estimates`, `shortlist`, `fit`, `trajectory` y `run` (`postfault_null_test.py`). No encontré un array del `SwingNull` actual leído por esas rutas y omitido de la firma.
- **Efectos y copias — WARN de alcance futuro, no fallo observado.** En miss, se copian el retorno y el `shared` resultante; en hit, se reemplaza el contenido de `shared` con una copia y se retorna otra copia. Para los retornos actuales —`None` o tuplas/diccionarios de arrays y escalares— se evita compartir arrays mutables con la caché. Como todo memoizador, un hit omite efectos laterales del método original distintos del estado `shared`; la implementación actual no depende de otro efecto. La identidad/alias entre objetos de `shared` y el retorno no se preserva. Si el original incorpora contadores, callbacks o exige identidad de arrays, hay que revisar esa equivalencia antes de reutilizar el wrapper.
- **Invalidación — adecuada bajo fuente estable.** Un cambio en la firma del modelo invalida entradas y avanza la generación; firmas mayores que el límite limpian la caché y ejecutan el método original. `shared=None` evita memoización. El límite no detecta cambios de código, funciones monkey-patched o globals como `integrate` mientras la instancia vive. El replay CLI fija/verifica fuentes antes de cada registro y crea modelos nuevos, por lo que ese caso no aparece en el uso actual.
- **Límite de memoria — acotación contable, no RSS estricto.** Se imponen `max_entries=1024` y `max_bytes=128 MiB`. El campo `bytes` refleja payload serializado y firma; excluye allocator/estructura Python. Además, se forman bytes del prefijo, serializaciones y snapshots antes de saber si una entrada cabe. Por ello la cuota limita lo retenido según contabilidad del helper, no los picos de memoria o buffers temporales. El propio docstring lo declara.

## Ciclo de vida y telemetría

`_prediction_task` crea un modelo por registro; el modelo se cierra tras guardar `exact_load_cache.snapshot()`. Aunque el pool por lane atiende lotes de cuatro registros, la caché no cruza registros. Su posible reutilización queda dentro del replay de un registro, entre inicializaciones repetidas con prefijo idéntico. Los contadores quedan en el JSON por registro antes de `close`; el resumen devuelto a stdout por `_lane` no los copia, así que la auditoría agregada debe leer esos JSON. No hay reset explícito; descartar la instancia reinicia entradas y contadores, de forma segura.

## Recomendación

Describir cualquier contraste como **ablación de memoización exacta de `LoadReplay.initialize`**. Interpretar `hits`, tiempo y `bytes` desde los JSON por registro, incluyendo el coste de calcular firmas/claves y el límite de memoria descrito arriba. La caché por sí sola no acredita menor RSS, mayor throughput, equivalencia en ejecuciones ajenas al runtime fijado ni una mejora de exactitud.
