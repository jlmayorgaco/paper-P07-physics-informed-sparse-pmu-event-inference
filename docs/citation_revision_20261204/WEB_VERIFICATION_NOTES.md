# Notas de verificación web — auditoría de citas

La skill solicita uso de la web; se hicieron búsquedas y aperturas reales con resultados registrados en la sesión del agente independiente. No hay transcripciones de `mcp__codex__codex`: esa capacidad no estaba configurada. El agente raíz sí lanzó un agente nuevo mediante `collaboration.spawn_agent` con `model=gpt-6-luna` y `reasoning_effort=high`. La identidad de backend no se verificó independientemente.

## Aperturas de URL que devolvieron error

La herramienta `web.open` devolvió `Internal Error / URL is not accessible` para estos URL de DOI. Eso no se trató como prueba por sí sola:

| URL intentada | Estado de evidencia alternativa |
|---|---|
| `https://doi.org/10.1109/TPWRD.2020.3047228` (Azizi) | La copia aceptada en White Rose (Universidad de Leeds) se recuperó con autores, título, revista, volumen, número, páginas, año y DOI. Metadatos revisados desde esa fuente alternativa. |
| `https://doi.org/10.1109/TPWS.2018.2824851` (Kim) | La URL del intento omitió una R en `TPWRS`; el registro institucional de Yonsei sí se recuperó y muestra el DOI correcto, autores y metadatos de publicación. |
| `https://doi.org/10.1109/TPWS.2015.2015318` (Wang) | URL mal formada: la entrada activa usa DOI HICSS, no `TPWS`. El PDF de autor y el CV institucional confirman autoría/obra/venue/páginas; el DOI de la entrada no se resolvió aparte. Certeza reducida a media. |
| `https://doi.org/10.1109/TAC.1976.1101146` (Willsky) | El PDF alojado por el autor se recuperó y confirma el artículo/contexto. El enlace DOI no abrió. |
| `https://doi.org/10.1109/JIOT.2022.3177686` (Liu) | arXiv confirma el trabajo y DBLP muestra los metadatos de la versión IEEE, incluidos autores/DOI/año. El DOI no abrió. |
| `https://doi.org/10.1109/TPWRS.2019.2914774` (Li–Wang) | El PDF alojado por el autor y el sitio de publicaciones del autor confirman obra/autoría; el DOI no abrió en la herramienta. La certeza de metadatos de publicación se marca media. |

La URL universitaria de Törnqvist y Gustafsson (PDF oficial de Linköping) sí se abrió directamente y expone autores, título, fecha y número del informe. La búsqueda IEEE de `tate2008outage`, los registros de editor/IEEE que devolvió búsqueda para otros artículos y las páginas de arXiv, autores e instituciones se describen por clave en el informe y JSON.

## Certeza rebajada

El JSON no asigna `HIGH` de forma uniforme. `wang2015pmulowrank`, `liwang2019successive`, `rao2003constrained`, `chauhan2021spoofing` y `sgsma2026data` llevan `MEDIUM`: ya sea porque el DOI IEEE/HICSS no se resolvió, algunos metadatos de autor no aparecieron en el fragmento recuperado o la referencia es una página web de competencia, no un artículo bibliográfico. La página DOI del MHE de referencia Rao et al. no se recuperó directamente; no se presenta su URL como evidencia suficiente de verificación completa.

## Preservación de hashes

Los SHA-256 de `CITATION_AUDIT.json` son los valores del snapshot de auditoría. Se mantienen intactos a petición del agente raíz; no deben recalcularse después de que cambien los párrafos activos. Un validador posterior puede señalar los archivos editados como obsoletos, lo que describe ese cambio posterior y no altera el snapshot de esta auditoría.
