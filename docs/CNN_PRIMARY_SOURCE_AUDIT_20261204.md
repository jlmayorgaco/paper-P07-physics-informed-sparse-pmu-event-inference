# Auditoría de CNN-F en el ledger primario

## Dictamen acotado

La ruta defectuosa sí estaba presente en el adaptador congelado del ensayo primario: cuando la CNN clasifica una activación como familia 3, el adaptador llama al localizador eléctrico `_best_native_source(..., family)` en vez de `_best_torque_source`. Sin embargo, el ledger CNN-F primario no contiene ninguna alarma final de familia 3 ni ninguna alarma con sitio vacío. Por ello no encuentro una clasificación primaria de familia 3 con localización vacía que haya sido contada como error de sitio o exactitud. El `97/510` publicado se reconstruye sin aportes de familia 3 y no requiere ajuste por filas de ese tipo.

La conclusión se limita a las salidas finales guardadas y usadas por el score. El archivo no conserva logits/clasificaciones intermedias de cada disparo antes de la localización; por tanto, no permite medir un resultado contrafactual de la CNN con el adaptador corregido. No uso CAL ni otra corrida para inferir impacto en el primario.

## Evidencia primaria y conteos

`reproducibility/andes7/clocked-alarms.zip` contiene el ledger `cnnf.jsonl`, su sello y `design.json`. El manifiesto del ZIP valida el SHA interno de `cnnf.jsonl` y `cnnf-seal.json`; el sello identifica el mismo cierre, datos, draw y panel que `reproducibility/andes7/results.json`. El diseño contiene 120 eventos de clase 3 (510 eventos totales). En los 555 registros CNN-F se guardan 109 alarmas: 99 de clase 1 y 10 de clase 4. Conteo de las alarmas finales:

| Comprobación del ledger CNN-F | Conteo |
|---|---:|
| Alarmas finales con `code=3` | 0 |
| Alarmas `code=3` con `source` vacío | 0 |
| Alarmas finales con cualquier `source` vacío | 0 |
| Eventos verdaderos de clase 3 | 120 |
| Eventos clase 3 detectados / familia correcta / exactos en score | 0 / 0 / 0 |

El resultado archivado da 93 exactos de clase 1 y 4 de clase 4; `93 + 4 = 97` exactos de 510. No hay contribución c3 a esa cifra. El score CNN-F además informa 99 detecciones, 97 familia correcta, 97 exactos y 10 extras; el ledger concuerda en 109 alarmas emitidas (99 asignadas a eventos y 10 extras). La matriz de confusión asigna los 120 eventos c3 a la columna de omisión.

## Confirmación de la ruta congelada

En `reproducibility/andes7/andes_controls_frozen.py.txt`, líneas 348–352, el `family` devuelto por el modelo se guarda como `code`, pero se obtiene `source` llamando siempre a `_best_native_source(x,publish,family)`. La función `_native_source` consulta el catálogo eléctrico. El mismo archivo define por separado `_best_torque_source` (líneas 398–404), que no se selecciona para `family==3`. El SHA-256 del archivo congelado (`57a71396…a332268b3c4`) coincide con el SHA de `models/andes_controls.py` registrado en el `freeze.json` del ZIP. El código actual del repositorio tiene otro hash; esta auditoría usa el snapshot primario congelado.

La ruta defectuosa podía dejar `source` vacío después de clasificar una activación como clase 3, pero ese caso habría quedado visible en la salida del adaptador como una alarma con `code=3` y fuente vacía. No aparece en el ledger sellado. Por eso el defecto no altera el conteo reproducido `97/510` en esas salidas. Esta comprobación no afirma qué habría ocurrido al volver a ejecutar los logits con el localizador alternativo.

## Identificadores y hashes

- ZIP primario `clocked-alarms.zip`: `1efdf5638c8452e8ad695f4eed615d21c47e9ae3de6c3e91d77089a1d7b5add8`.
- Miembro `cnnf.jsonl`: `9da1760b2f00d5ebf5956ef46a2a20327e3e3c0336fa2872739f1c55313e8563`.
- Miembro `cnnf-seal.json`: `2550e83f2ec8c4a547ad251989207b31982ccaec9b2f3588eaa4a12c982aa37b`.
- `results.json`: `92c47dc20c59525aba38cd3a7eb997c2c03de63807caecbfc3383cea80a389f6`.
- `freeze.json`: `119271ef3bf51e90bf6b987cdc404a73de282b2b85c103beff5767e4cd3acf2e`.
- Cierre / datos / draw / panel del sello: `e127a422…c29fe26` / `f5776893…9f04f627` / `33679742…ab6355` / `e7093a25…7aa65`.
