# Splits de desarrollo del panel primario ANDES

## Integridad antes de lectura

Antes de parsear los diseños, comparé sus SHA-256 con `reproducibility/andes7/freeze.json`, `material.development_sha256`. Ambos coinciden: train `8bb8c3900f4d78debec90fc8e054b1ddcf4318830a285670d3c3f318a87c3691`; cal `1cdc10f89ab0528b7c06592cc0c4917c4f3c7a1921c87f65c7b80a2623e667e2`. El receipt JSON adjunto conserva la ruta, los hashes esperados y observados, y todos los conteos derivados.

## Tamaño de los splits y unidad padre

| Partición | Filas/vistas | Padres únicos | Padres con evento en alguna vista | Padres base quietos | Solapamiento de IDs de padre train/cal |
|---|---:|---:|---:|---:|---|
| train | 62 | 22 | 22 | 1 | 0 |
| cal | 70 | 22 | 22 | 1 | 0 |

Hay 22 identificadores de padre distintos en cada partición y ningún ID compartido. Las 62 filas train y 70 filas cal incluyen vistas derivadas repetidas del mismo padre. En consecuencia, cada vista no es un padre independiente. No derivé ni inferí el número de padres del conjunto test: no leí el diseño ni labels de test.

## Pools de activos realizados por clase

Los pools deduplican `truth.source` y, cuando corresponde, la entidad física PMU/branch indicada por `truth`. En clase 6 separo el bus de torque y el PMU de dropout para no confundir el sitio físico con el sensor. Las cantidades de eventos/vistas no son cantidades de activos ni de padres.

| Clase | Train: vistas/eventos | Train: padres únicos | Train: pool de activos realizados | Cal: vistas/eventos | Cal: padres únicos | Cal: pool de activos realizados | Intersección de activos misma clase |
|---:|---:|---:|---|---:|---:|---|---|
| 1 — Falla en bus | 26 | 10 | bus: BUS10, BUS12, BUS25, BUS28, BUS3, BUS4, BUS5, BUS7 | 26 | 10 | bus: BUS10, BUS15, BUS18, BUS22, BUS23, BUS28, BUS29, BUS7, BUS8 | bus: BUS10, BUS28, BUS7 |
| 2 — Apertura de línea | 3 | 3 | rama: Line_12 (LINE6-11), Line_20 (LINE15-16), Line_39 (LINE12-13) | 11 | 3 | rama: Line_17 (LINE10-13), Line_28 (LINE22-23), Line_37 (LINE10-32) | branch: ninguna |
| 3 — Torque de generador | 3 | 3 | bus: BUS30, BUS36, BUS37 | 4 | 4 | bus: BUS30, BUS31, BUS37, BUS39 | bus: BUS30, BUS37 |
| 4 — Cambio de carga | 8 | 8 | bus: BUS15, BUS18, BUS3, BUS31, BUS39, BUS4, BUS7, BUS8 | 8 | 8 | bus: BUS20, BUS23, BUS25, BUS28, BUS29, BUS39, BUS7 | bus: BUS39, BUS7 |
| 5 — Pérdida PMU | 8 | 1 | PMU: PMU10, PMU19, PMU2, PMU22, PMU29, PMU39, PMU5, PMU6 | 8 | 1 | PMU: PMU10, PMU19, PMU2, PMU22, PMU29, PMU39, PMU5, PMU6 | pmu: PMU10, PMU19, PMU2, PMU22, PMU29, PMU39, PMU5, PMU6 |
| 6 — Torque + pérdida PMU | 24 | 3 | bus: BUS30, BUS36, BUS37<br>PMU: PMU10, PMU19, PMU2, PMU22, PMU29, PMU39, PMU5, PMU6 | 32 | 4 | bus: BUS30, BUS31, BUS37, BUS39<br>PMU: PMU10, PMU19, PMU2, PMU22, PMU29, PMU39, PMU5, PMU6 | pmu: PMU10, PMU19, PMU2, PMU22, PMU29, PMU39, PMU5, PMU6; bus: BUS30, BUS37 |
| 7 — Bias PMU | 8 | 1 | PMU: PMU10, PMU19, PMU2, PMU22, PMU29, PMU39, PMU5, PMU6 | 8 | 1 | PMU: PMU10, PMU19, PMU2, PMU22, PMU29, PMU39, PMU5, PMU6 | pmu: PMU10, PMU19, PMU2, PMU22, PMU29, PMU39, PMU5, PMU6 |

El solapamiento dentro de una misma clase es real: c1 comparte BUS10, BUS28 y BUS7; c3 comparte BUS30 y BUS37; c4 comparte BUS39 y BUS7. Las líneas c2 son disjuntas. Las clases de sensor c5 y c7 usan los mismos ocho PMU en ambas particiones; c6 también recorre esos ocho PMU en ambas particiones, además de compartir los buses BUS30 y BUS37. Contando todos los códigos juntos por tipo de activo, también hay solapamiento: buses `{BUS7, BUS8, BUS10, BUS15, BUS18, BUS25, BUS28, BUS30, BUS31, BUS37, BUS39}`; ramas, ninguno; PMUs, los ocho. Así, un asset puede aparecer en train y cal incluso cuando el parent no se comparte.

## Asignación por padre y vistas

Cada fila base es `as recorded`. Los overlays conservan el mismo `parent` y agregan vistas instrumentales. `Todos 8 PMU` significa `{PMU2, PMU5, PMU6, PMU10, PMU19, PMU22, PMU29, PMU39}`. En un padre de torque, se registra una vista c6 por cada PMU. En el padre quieto se registra una vista c5 y una c7 por PMU.

### Train

| Padre | Base física / clases en verdad | Vistas añadidas del mismo padre |
|---|---|---|
| `quiet-0` | quieto | 16 vistas instrumentales: c5 y c7 una vez por cada PMU |
| `sequence-0` | c1 bus=BUS28 | — |
| `sequence-1` | c2 line=Line_20(LINE15-16) | — |
| `sequence-2` | c2 line=Line_12(LINE6-11) | — |
| `sequence-3` | c2 line=Line_39(LINE12-13) | — |
| `sequence-4` | c3 bus=BUS37 | 8 vistas c6 en bus BUS37, PMUs: todos 8 (se conservan eventos de base) |
| `sequence-5` | c4 bus=BUS39 | — |
| `sequence-6` | c1 bus=BUS5; c3 bus=BUS36 | 8 vistas c6 en bus BUS36, PMUs: todos 8 (se conservan eventos de base) |
| `sequence-7` | c1 bus=BUS25; c3 bus=BUS30 | 8 vistas c6 en bus BUS30, PMUs: todos 8 (se conservan eventos de base) |
| `sequence-8` | c1 bus=BUS10; c4 bus=BUS31 | — |
| `shunt-0` | c1 bus=BUS3 | — |
| `shunt-1` | c4 bus=BUS3 | — |
| `shunt-10` | c1 bus=BUS12 | — |
| `shunt-11` | c4 bus=BUS18 | — |
| `shunt-2` | c1 bus=BUS4 | — |
| `shunt-3` | c4 bus=BUS4 | — |
| `shunt-4` | c1 bus=BUS5 | — |
| `shunt-5` | c4 bus=BUS7 | — |
| `shunt-6` | c1 bus=BUS7 | — |
| `shunt-7` | c4 bus=BUS8 | — |
| `shunt-8` | c1 bus=BUS10 | — |
| `shunt-9` | c4 bus=BUS15 | — |

### Cal

| Padre | Base física / clases en verdad | Vistas añadidas del mismo padre |
|---|---|---|
| `quiet-1` | quieto | 16 vistas instrumentales: c5 y c7 una vez por cada PMU |
| `sequence-10` | c2 line=Line_37(LINE10-32) | — |
| `sequence-11` | c2 line=Line_17(LINE10-13) | — |
| `sequence-12` | c3 bus=BUS39 | 8 vistas c6 en bus BUS39, PMUs: todos 8 (se conservan eventos de base) |
| `sequence-13` | c4 bus=BUS7 | — |
| `sequence-14` | c1 bus=BUS10; c3 bus=BUS37 | 8 vistas c6 en bus BUS37, PMUs: todos 8 (se conservan eventos de base) |
| `sequence-15` | c1 bus=BUS15; c3 bus=BUS30 | 8 vistas c6 en bus BUS30, PMUs: todos 8 (se conservan eventos de base) |
| `sequence-16` | c2 line=Line_28(LINE22-23); c3 bus=BUS31 | 8 vistas c6 en bus BUS31, PMUs: todos 8 (se conservan eventos de base) |
| `sequence-17` | c1 bus=BUS7; c4 bus=BUS23 | — |
| `sequence-9` | c1 bus=BUS8 | — |
| `shunt-12` | c1 bus=BUS15 | — |
| `shunt-13` | c4 bus=BUS20 | — |
| `shunt-14` | c1 bus=BUS18 | — |
| `shunt-15` | c4 bus=BUS23 | — |
| `shunt-16` | c1 bus=BUS22 | — |
| `shunt-17` | c4 bus=BUS25 | — |
| `shunt-18` | c1 bus=BUS23 | — |
| `shunt-19` | c4 bus=BUS28 | — |
| `shunt-20` | c1 bus=BUS28 | — |
| `shunt-21` | c4 bus=BUS29 | — |
| `shunt-22` | c1 bus=BUS29 | — |
| `shunt-23` | c4 bus=BUS39 | — |

## Lectura del split

La separación de padres sí está limpia: train y cal contienen conjuntos disjuntos de IDs parent. La separación de activos no es completa. En particular, se repiten activos dentro de la misma clase para clases 1, 3 y 4; se repiten todos los PMU en clases instrumentales 5 y 7 y en el componente PMU de clase 6; y los buses BUS30/BUS37 se repiten entre los dos pools de clase 3/6. Esto describe lo realizado en los diseños autenticados y no presupone que los activos vistos en desarrollo hayan sido excluidos del catálogo o de cualquier conjunto posterior.

Receipt reproducible: `docs/PRIMARY_DEVELOPMENT_SPLITS_20261204.receipt.json`. Se derivó únicamente de los dos `design.json` verificados y `reproducibility/andes7/freeze.json`; no se ejecutaron modelos ni se abrieron datos de test.
