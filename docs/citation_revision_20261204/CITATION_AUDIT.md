# Auditoría de citas activas — 2026-12-04

**Alcance.** 24 claves citadas por `main.tex` y sus `\input` alcanzables (30 archivos activos incluyendo `main.tex`). Solo se auditaron entradas usadas. La lista activa sale del fuente LaTeX, no del `main.bbl` anterior; incluye `tornqvist2008parity`.

**Revisor.** La skill nombra `gpt-5.4` mediante Codex MCP, pero no había una capacidad de revisor Codex MCP configurada. El agente raíz lanzó este revisor independiente con `model=gpt-6-luna` y `reasoning_effort=high`; la identidad del backend no se verificó de forma independiente. Se hicieron búsquedas web reales en arXiv, IEEE, editoriales, PDFs de autores y repositorios institucionales. No se atribuyen autodescripciones ni trazas a otro modelo.

## Resultado

| Veredicto | Cantidad |
|---|---:|
| KEEP | 23 |
| FIX | 1 |
| REPLACE | 0 |
| REMOVE | 0 |

Se corrigió una inicial de autor en `references.bib`: M. Razanousky → M. P. Razanousky, verificada en fuente institucional. Dos usos conservan una nota de alcance/contexto (Pandey et al. y Boers–Driessen), sin recomendar reemplazo o eliminación. Warner et al. es un preprint TechRxiv de 2023 y su PDF declara que es preliminar y no revisado por pares.

## Hallazgos por clave activa

- `tate2008outage` — **KEEP; alta certeza.** Metadatos IEEE correctos. El resumen describe detección de salidas de línea con ángulos PMU.
- `rovatsos2017outage` — **KEEP; certeza alta.** Autores, título, IEEE TSP 65(11), 2787–2797, año 2017 y DOI coinciden. Modela la respuesta transitoria posterior a una salida.
- `yang2021particle` — **KEEP; certeza alta.** arXiv:2107.06754; autores, título y año correctos. Considera dinámica de generadores y estados parcialmente observados con filtro de partículas.
- `warner2023highfidelity` — **KEEP; alta para el registro, preprint.** Título, cuatro autores, año y DOI TechRxiv coinciden. Sustenta detección de fallas de línea con modelos transitorios de alta fidelidad. No describirlo como publicación revisada por pares.
- `azizi2021log` — **KEEP; certeza alta.** White Rose confirma autores, IEEE TPWRD 36(4), 2397–2407 (2021), título y DOI. Usa matriz de impedancia de bus para ubicar y dimensionar pérdidas de generación.
- `kim2018widearea` — **KEEP; certeza alta.** El registro institucional confirma título, autores, IEEE TPWS 33(6), 5875–5883 (2018) y DOI. La localización estima zona eléctrica y luego sección con PMUs escasas.
- `wang2015pmulowrank` — **FIX; certeza media.** El PDF del autor confirma título, HICSS 2015, pp. 2637–2644 y los usos descritos: recuperación de faltantes, detección de sustitución y disparo/localización de perturbaciones. Corregí a M. P. Razanousky, confirmado por fuente institucional/CV.
- `liu2023imperfectpmu` — **KEEP; certeza alta.** arXiv:2110.10128 y registro DBLP de la versión IEEE confirman autores, título, IoT Journal 10(9), 7429–7438 (2023) y DOI. Trata clasificación sobre PMU reales imperfectas, con datos defectuosos/faltantes.
- `pandey2020realtime` — **KEEP; certeza alta; nota de contexto.** El registro IEEE confirma título, autores, TPWS 35(6), 4421–4431 y año. Respalda detección, clasificación y localización. La mención de calidad de datos se acota a la etapa de detección de anomalías descrita por el trabajo.
- `som2022dpmu` — **KEEP; certeza alta.** Elsevier confirma autores, Applied Energy 308 (2022), artículo 118269 y DOI. El trabajo predice cambios de voltaje desde las otras DPMUs para distinguir anomalías de eventos.
- `lopes2025multilabel` — **KEEP; certeza alta.** Elsevier confirma autores, IJEPES 172 (2025), artículo 111036 y DOI; reporta 11,205 eventos reales y seis meses de validación en línea.
- `willsky1976glr` — **KEEP; certeza alta.** PDF del autor confirma Willsky y Jones, título y IEEE TAC 21(1), 108–112 (1976). Trata detección/estimación GLR de saltos en sistemas lineales.
- `boers2005m3h` — **KEEP; certeza alta; nota de contexto.** Elsevier confirma Boers y Driessen, Automatica 41(4), 709–716 (2005), DOI y el filtro M³H. Es antecedente de filtrado multi-modelo e hipótesis para sistemas conmutantes, no específicamente diagnóstico sucesivo en redes eléctricas; el manuscrito lo presenta como linaje metodológico.
- `tornqvist2008parity` — **KEEP; certeza alta.** El informe oficial de Linköping confirma autores, fecha, título y LiTH-ISY-R-2862. Explicita relación paridad–GLR, información previa del estado inicial y linealización alrededor de trayectoria nominal. Ambas citas activas están respaldadas.
- `liwang2019successive` — **KEEP; certeza media.** PDF de autor confirma autores, contenido y aplicación a eventos sucesivos. El registro recuperado no expuso metadatos completos de publicación/DOI, por eso se marca certeza media. El manuscrito delimita que adapta ideas y no reproduce el experimento entero.
- `chevalier2018forced` — **KEEP; certeza alta.** arXiv:1807.02449 confirma el preprint de 2018; MIT confirma la versión publicada en IEEE TPWS 34(2), 1641–1649 (2019), DOI. La entrada cita el preprint y sustenta ubicación de oscilaciones forzadas con parámetros inciertos.
- `le2026sparseoperator` — **KEEP; certeza alta.** arXiv:2611.10468 confirma cinco autores, título y 7-nov-2026. Estima trayectorias de rotor con PMUs intermitentes. El manuscrito no le atribuye la etiqueta de siete clases ni las localizaciones requeridas.
- `nguyen2021unknown` — **KEEP; certeza alta.** Elsevier confirma seis autores, título, EPSR 201, artículo 107510 (2021) y DOI. Trata estimación dinámica conjunta de entradas y estados desconocidos en microredes y distribución activa.
- `chauhan2021spoofing` — **KEEP; certeza media.** El registro indexado IEEE confirma título, resumen, TSG 12(4), 3415–3424 (2021) y DOI. El autorado no apareció completo en el contenido recuperado. El resumen describe detección/corrección residual de spoofing GPS.
- `kim2025spoofing` — **KEEP; certeza alta.** KAIST confirma los cuatro autores, ACM TOPS 28(2), artículo 26 (2025), DOI y hallazgos experimentales sobre holdover, sincronización y manipulación de fase.
- `sgsma2026data` — **KEEP; alta para la página oficial.** El organizador documenta la competencia SGSMA 2026 y enlaza dataset/guías; es fuente apropiada de procedencia para el registro de competencia.
- `rao2003constrained` — **KEEP; certeza media.** La página IEEE no se recuperó directamente. La entrada de DOI más las citas bibliográficas indexadas confirman Rao, Rawlings y Mayne, TAC 48(2), 246–258 (2003); se conserva certeza media. Es una referencia pertinente para estimación restringida/moving horizon. El manuscrito separa el problema MAP de referencia de los módulos ejecutados.
- `cui2021hybrid` — **KEEP; certeza alta.** Copia del artículo IEEE alojada por el centro de investigación confirma título, autores, TPWS 36(2), 1373–1384 (2021) y DOI; pertinente al contexto ANDES.
- `morris2019simulation` — **KEEP; certeza alta.** UCL confirma autores, título, Statistics in Medicine 38(11), 2074–2102 (2019) y DOI. Es guía de diseño y análisis de simulación; el remuestreo por bloques se documenta en el manuscrito.

## Fuentes y límites

La URL primaria/institucional y el grado de certeza por entrada están en `CITATION_AUDIT.json`; `contexts.txt` conserva el párrafo activo, archivo y línea de cada uso. Los hashes del JSON se preservan como snapshot al cierre de la auditoría; ediciones posteriores del texto fuente pueden hacerlos obsoletos. Las aperturas web fallidas y las fuentes alternativas constan en `WEB_VERIFICATION_NOTES.md`. No se compiló ni revisó PDF/figuras ni se ejecutaron readiness o verificaciones científicas; tampoco se inspeccionaron entradas no citadas. No se modificó código, datos ni figuras.
