# Cierre de la revisión — 2026-12-04

Registro generado desde `reproducibility/review_closure.json`. No convierte correcciones editoriales ni pruebas algebraicas en experimentos ejecutados.

El lector principal es MET_BAYES_GRAFO con respuestas nativas ANDES, evaluado en `reproducibility/andes7/results.json`: 413/510 diagnósticos exactos y 100 extras. El conjunto de siete clases permanece como objetivo. Los lectores y cohortes anteriores se conservan en `validation_details.tex`.

La nueva derivación secante, paridad y horizonte móvil está implementada y comprobada en módulos de referencia. El MHE no lineal combinado no está integrado ni evaluado como lector de siete clases.

## Respuesta por objeción

| ID | Estado | Corrección realizada | Evidencia todavía necesaria |
|---|---|---|---|
| M1 | partial | One principal native-response reader, one primary cohort, historical readers moved to validation_details.tex. The local profile-score derivation is distinguished from the complete executed proposal/adjudication pipeline and from the reference Bayesian smoother. An autonomous native state/input reader, TRAIN-calibrated uncertainty and immutable source/prediction sealing are implemented. The complete 120-record CAL and three paired recovery-development executions are archived, including failures. The reference/runtime correspondence, seven-label route map and complete score/gate/publication algorithm are now in the main article. Arrival/history uncertainty, masked observations and the limited meanings of LS, MAP and label-optimal decisions are explicit. | The autonomous reader failed full CAL and elapsed recovery diagnostics. Complete seven-class accuracy and the alarm budget remain unmet; no new held-out success is claimed. |
| M2 | open | Nominal-model and plant-transfer scopes are explicit. A paired parameter-stress generator and audit/checkpoint CLI are implemented and tested; no complete mismatch campaign is claimed. | Controlled inertia/governor/exciter/load-law mismatch sweeps on a frozen reader. |
| M3 | partial | Known-onset measurement-error failures are prominent in the main evaluation. Causal additional-complex-noise and filter transformations are implemented with tests; added error is distinguished from total TVE and certification. Complete paired CAL checks on 120 records/121 events show 80 exact and 126 extras with 0.1% added error, and 92 exact/27 extras with a causal one-pole filter, versus 100/20 nominally. These are report-clock software perturbations, not plant simulations or certification. The full 1% added-error CAL replay is complete: 58/121 exact, macro-F1 0.334, 525 extras including 59 on the ten quiet records, with zero failed records. All 90 completed uncached reference alarm histories match the cached replay exactly. | Justify an instrument/noise model and evaluate measurement robustness under an independent primary elapsed-delivery contract. Completed software perturbations fail the requested accuracy and alarm targets. |
| M4 | closed | The selected reader uses native responses to the complex fault impedance; real-shunt transfer is a historical control and is not recommended. |  |
| M5 | partial | Finite torque pulse distinguished from a generation trip; RAW0001 acknowledged as previously examined. | Generation step/trip scope and a clearly retrospective RAW0001 case study, or a justified narrower event claim. |
| M6 | partial | Learned readers labeled minimal-data controls; no general learned-method or SOTA-superiority claim. Expanded ExtraTrees and adapted CNN-F controls fitted on new disjoint development parents; the CNN has 248 physical fitting windows rather than 40. Development CAL labels were corrected in an immutable successor. Complete expanded-CAL report-clock replays: ExtraTrees macro-F1 0.903/one extra, response bank 0.820/20, source-corrected CNN-F 0.832/six. The CNN source-routing correction preserves weights, classification and publication but changes source and some onset estimates; original ledgers and adapter are retained. Complete common-lane FIFO elapsed CAL passes give observer 99/121 exact, macro-F1 0.814, 21 extras; ExtraTrees 94/121, 0.903, one; corrected CNN-F 91/121, 0.826, seven. All 120 records per method are retained with no failures. | Elapsed held-out comparison of the stronger matched-development controls; independent direct-competitor reproduction before any broad SOTA claim. |
| M7 | partial | Recovery exposure and unmatched declarations/hour reconstructed from released ledgers, with late and repeated correct calls separated. | Longer quiet and recovery exposure and a method that satisfies the alarm budget. |
| S1 | partial | 40-setting register with role, code location and recoverable selection provenance; principal settings shown in the article. | Origin gaps and a frozen +/-20% sensitivity experiment. |
| S2 | open | Repeated development and previously examined records are identified. | Reserved external-generator or controlled-mismatch final evaluation. RAW0001 is not untouched. |
| S3 | closed | One primary comparison on common streams/clock, a main cohort map, complete cohort register, now also including the expanded six-block CAL and its paired replay variants and separate supplementary validation. Original 15 project source hashes are byte-identical to commit ee10027; source archives and compact sealed ledgers separate primary and expanded-development evidence. |  |
| S4 | partial | Weighted parity, exact secant and trajectory-identifiability limits derived; frozen-template signal loss quantified. | Dynamic atlas checked against all confusions/control pairs and its predictive association with block-level uncertainty. |
| S5 | partial | Three-decimal primary macro-F1, exploratory comparison scope and an additional paired-block BCa audit for extra counts. | Appropriate accuracy-interval sensitivity where required. BCa is not a universal coverage guarantee. |
| S6 | closed | Nomenclature table and distinct symbols for shunt, projection, covariance, droop and hypothesis in the central derivation. Real versus complex parity, polar-coordinate linearization, generator-bus shunt blindness, Norton Schur dimensions, free bias coordinates and the pre-switch-voltage/tagged-current reporting boundary have independent mathematical review and numerical checks. |  |
| S7 | partial | Governor-base assumption, prior interpretation and limitations of physical screens are explicit. | Prior sensitivity and feasible-versus-relaxed-state acceptance audit for the historical screening route. |

## Evidencia y controles

- `tables/review_parameters.csv`: 40 configuraciones, función, valor ejecutado, archivo/línea y procedencia recuperable. Los orígenes no documentados permanecen señalados.
- `tables/review_cohorts.csv`: 17 cohortes separadas, incluyendo los bloques pareados de 15, paneles de 30 y 12 tripletes secundarios. Eventos y reportes no se tratan como réplicas independientes.
- `docs/recovery_exposure.md` y `tables/generated/recovery_exposure_audit.json`: exposición, tasas y descomposición de extras, con análisis BCa exploratorio de diferencias de conteo.
- `docs/atlas_core_verification.md`: identidades y referencia lineal, con 13 pruebas numéricas. No son eventos de evaluación.
- El fallo de transferencia, la pérdida de sensibilidad de la variante condicional y los controles aprendidos con pocos datos siguen visibles y no se han convertido en afirmaciones de superioridad general.
- RAW0001 ya se usó retrospectivamente. Volver a ejecutarlo no crea un ciego final. Un límite TVE tampoco especifica por sí solo una distribución de ruido.

## Criterio de cierre

Estado automático actual: **not ready**. Requisitos sin cerrar: M1, M2, M3, M5, M6, M7, S1, S2, S4, S5, S7.

Comando: `python scripts/check_submission_readiness.py`. Un código de salida distinto de cero indica que los requisitos o las métricas solicitadas siguen sin cumplirse.

La fotografía provisional autorizada y los datos biográficos no verificados requieren confirmación de los autores antes de enviar a la revista. No se inventaron títulos, años ni cableado para cerrar esas observaciones.
