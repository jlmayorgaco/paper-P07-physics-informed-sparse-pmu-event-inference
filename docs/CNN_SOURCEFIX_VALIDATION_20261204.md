# Validación de CNN-F con localizador de fuente

## Resultado

Las dos corridas son comparables en la cohorte CAL de 120 filas: mismo diseño (`3f25d022ae5569cb8db2108dea6791c6459946df59862c080b562d62f6cda3a5`), PMU (`e841607f06e6341150c1f8d47d6483d84208b292f5f43d702722c60b8a51c41b`), filas 0–119, 720 reportes, reloj de medición y entrega coalesced. Ambas son `blind=false`, `development_only=true`, no elegibles para afirmaciones ciegas y con cero fallos.

La comprobación de alarmas confirma códigos, PMU, detección y publicación idénticos en las 120 salidas. En las 24 alarmas de clase 3, la corrección cambió `source` de vacío a un sitio; no cambió alarmas de otras clases. **La estimación `onset_est` también cambió en 10 de esas 24 alarmas**, así que no es estrictamente cierto que se hayan modificado solo los sitios. Los cambios son compatibles con la ruta del código: al encontrar fuente, el adaptador toma el `onset_rank` que devuelve el localizador de torque.

| Clase verdadera | Exactos previos | Exactos sourcefix | Cambio |
|---|---:|---:|---:|
| 1 | 20 | 20 | 0 |
| 2 | 10 | 10 | 0 |
| 3 | 0 | 13 | +13 |
| 4 | 12 | 12 | 0 |
| 5 | 13 | 13 | 0 |
| 6 | 11 | 11 | 0 |
| 7 | 13 | 13 | 0 |
| **Total** | **79** | **92** | **+13** |

En ambas corridas quedan iguales 112 detecciones, 97 clasificaciones de familia correctas, 6 extras, 0 extras quietos y macro-F1 0.8318115. La exactitud conjunta pasa de 79/121 (0.6529) a 92/121 (0.7603); el aumento corresponde a 13 eventos c3 que ya se detectaban y clasificaban como c3, pero carecían de sitio. Las 3 alarmas extra c3 continúan extra.

Los diez cambios de `onset_est` por fila son: 0: 168→173; 1: 269→263; 2: 215→220; 4: 421→420; 15: 146→133; 19: 90→78; 49: 293→298; 59: 474→475; 64: 529→534; 76: 234→218. `detected`, `published`, `actual_published_report_equivalent` y `publish_call_end_seconds` son iguales en todas las parejas de alarmas. En el evaluador sellado, el emparejamiento temporal usa `detected` y tiempo de publicación; el exacto además compara clase y sitio. Por eso el cambio de `onset_est` no explica el aumento del score, mientras que la localización c3 sí.

## Sellos, pesos y fuentes

Se verificaron los 120 hashes de archivos de predicción en cada `prediction_seal.json`, el vínculo hash de `label_seal.json` al sello de predicción y los SHA reales de ambos `source_snapshot.zip` contra manifiesto y sellos. Los nueve hashes de controles/pesos coinciden con los archivos actuales en las dos corridas; `control_weights_drift=false`, `assets_drift=false` y `source_drift={}`. En particular, `adapted_cnn/cnnf.pt` tiene SHA-256 `55ff4ed292f2ac0d690fc84d385d91a3d8a9bf2e29f6a48dea613d2fb340d330` en ambas.

El SHA-256 del snapshot cambia de `8aa130f6b415a9497e9d6d9a863a2731d2cdb5c747cf9f3f2cef6674eed8e0f6` a `946a2e2e0ec664a5bb6a38815d6618e52076c36b6230b886cd714a8a32686418`; el cambio directo en `models/andes_controls.py` enruta familia 3 a `_best_torque_source`. El archivo también corrige el retorno vacío de `_torque_source` a una pareja `("", -inf)`, necesaria para que el caller desempaque el resultado. Los snapshots difieren en siete miembros en total (`models/andes_controls.py`, `models/autonomous_native_reader.py`, `models/native_topology_end.py`, `scripts/render_closure_assets.py`, `scripts/render_seven_class_protocol.py`, `scripts/summarize_review_validation.py` y `snapshot/HASHES.json`). Por tanto, no los describo como snapshots de un único archivo; pese a ello, al comparar las 120 listas de alarmas, todos los objetos no c3 son idénticos y las únicas claves distintas en alarmas c3 son `source` y `onset_est`.

## Revisión de `nominal_summary.json`

Contrasté sus cuatro entradas —`bank`, `trees`, `cnnf` apuntando a `cnnf_sourcefix`, y `bank-no-parallel`— contra las respectivas corridas. Coinciden las métricas, tablas por clase, conteo de rutas emitidas, 120 registros, 121 eventos, cero fallos, hashes de `scores.json`, entradas de diseño/PMU/filas, cantidad de mediciones temporales, cantidad de RSS por registro y máximos de memoria de proceso. Los flags globales dicen `development_only=true`, `new_independent_test=false` y `no_test_seed_issued=true`, en concordancia con la naturaleza de estas corridas. No encontré errores en el resumen. La corrida activa `noprojection` no aparece en esta lista y no consulté sus etiquetas ni scores.

## Hashes de auditoría

| Artefacto | CNN-F anterior | CNN-F sourcefix |
|---|---|---|
| `prediction_seal.json` | `0a9858638007fccc59df62c143883a50d1416fc0fd142798fd0a62e3310516bb` | `87e28743b8d309686528a341705fc4bc0a2d726d9c6a68d3d65c721513257597` |
| `scores.json` | `bf481f0337078fd37a0bc7b8fe514da3e3abbc242be40abcd94c48402d2969e7` | `c17182c6d2c224c60580bd433b7470baa5505476e8d371797999759c7662a6ca` |
| `source_snapshot.zip` | `8aa130f6b415a9497e9d6d9a863a2731d2cdb5c747cf9f3f2cef6674eed8e0f6` | `946a2e2e0ec664a5bb6a38815d6618e52076c36b6230b886cd714a8a32686418` |
| `manifest.json` | `7bb8305aefd6a7bdcc6a8d70d23e4797004cf0ce7385ca89ef0d5fe41db9b1c4` | `9f84601bf7b7eb29d873f114bb85c921f092d930bd746e7b73235aa211349e74` |

No ejecuté replays ni modifiqué código, TeX, pesos o datos.

- `nominal_summary.json`: `4d2a732f8d60fd26df42d04afb50d72ef54fad791e4608bf803a9f0525b12b06`.
