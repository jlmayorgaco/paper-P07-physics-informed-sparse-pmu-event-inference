# Prueba nueva de las siete clases: resultado sellado

Comparación pareada del lector original, la integración V1 y el sucesor V2. Parámetros y datos de prueba fijados en `protocol.json` antes de generar observaciones. Los tres lectores reciben los mismos ocho streams y máscaras de disponibilidad.

Se programaron 28 registros y 44 episodios. ANDES falló en 1 de esos registros; sus episodios permanecen en los denominadores. Los archivos se agrupan en cuatro bloques de semillas. Los episodios dentro de un bloque comparten condiciones y no se tratan como 44 réplicas independientes.

| Métrica | Original | V1 | V2 |
|---|---:|---:|---:|
| Detección temporal | 35/44 | 40/44 | 42/44 |
| Clase correcta | 33/44 | 39/44 | 42/44 |
| Tiempo, clase y activos correctos | 29/44 | 36/44 | 39/44 |
| Conteo correcto | 20/28 | 25/28 | 27/28 |
| Declaraciones extra | 0 | 0 | 0 |
| Controles tranquilos con alarma | 0/4 | 0/4 | 0/4 |
| Falsas cargas en BUS8 | 0 | 0 | 0 |
| Archivos con fallo de generación o lector | 1 | 1 | 1 |

Historias alternativas rechazadas numéricamente: V1=0, V2=22. Permanecen en el ledger de rechazos. Esas exclusiones son otra razón para no interpretar los pesos normalizados como posterior global certificado.

El diagnóstico completo requiere coincidencia temporal dentro de ocho reportes, clase y todos los activos. El mixto necesita tanto generador como PMU. La detección temporal por sí sola no equivale a acertar clase o ubicación.

| Clase | Episodios | Original completo | V1 completo | V2 detección | V2 clase | V2 completo |
|---|---:|---:|---:|---:|---:|---:|
| Falla shunt | 8 | 5 | 7 | 7 | 7 | 7 |
| Línea temporal | 8 | 7 | 7 | 7 | 7 | 7 |
| Torque | 8 | 0 | 3 | 8 | 8 | 6 |
| Carga | 8 | 8 | 8 | 8 | 8 | 8 |
| Pérdida PMU | 4 | 4 | 4 | 4 | 4 | 4 |
| Torque + pérdida PMU | 4 | 1 | 3 | 4 | 4 | 3 |
| Sesgo PMU | 4 | 4 | 4 | 4 | 4 | 4 |

| Bloque de semillas | Original completo | V1 completo | V2 completo | Episodios |
|---|---:|---:|---:|---:|
| 0 | 6 | 9 | 8 | 11 |
| 1 | 6 | 6 | 9 | 11 |
| 2 | 9 | 10 | 11 | 11 |
| 3 | 8 | 11 | 11 | 11 |

Conjuntos de ubicación de falla de V2: 7/7 contienen la barra real entre los episodios con falla detectada y clasificada; 7 conjuntos son unitarios, de los cuales 7 son correctos. Se programaron 8 episodios de falla. La calibración de conjuntos de shunt es heredada de un experimento anterior; no se atribuye cobertura nominal a las otras clases ni al tensor global.

## Errores restantes de V2

- `dda01655093ba68f00594cb5` (line_torque, bloque 0): real clase 3 en (35,35); clase 3 en (36,36); recomendación de firma calibrada [36, 36].
- `84c8f1a0a65e0525cbc6afdf` (mixed, bloque 0): real clase 6 en (35,35); clase 6 en (36,36); PMU real PMU2, PMU predicha 2; recomendación de firma calibrada [35, 35].
- `600c6b23d800c93f4083f044` (torque_load, bloque 0): real clase 3 en (35,35); clase 3 en (36,36); recomendación de firma calibrada [36, 36].
- `a7c8d0bb6ebd6199d3600889` (fault_line, bloque 1): real clase 1 en (32,32); sin matching temporal; fallo generation.
- `a7c8d0bb6ebd6199d3600889` (fault_line, bloque 1): real clase 2 en (21,22); sin matching temporal; fallo generation.

## Límites de interpretación

V2 es un paquete de cuatro correcciones preregistradas: covarianza consistente con torque, ventanas completas, propuestas/retención por generador y conservación de la fuente dinámica de torque. Esta comparación conjunta no identifica por sí sola el efecto causal separado de cada cambio. V1 y V2 usan la misma calibración nativa; el lector original usa otro contrato de modelado.

Los activos de esta prueba no se excluyeron de las referencias de calibración. Las duraciones son las del catálogo, hay hasta dos pulsos separados y cuatro controles tranquilos de 24 segundos. La prueba no acredita generalización a fuentes desconocidas, eventos arbitrarios superpuestos, alarmas por hora, canales abc/frecuencia medidos, desempeño online ni datos de campo.

El marginal de amplitudes es exacto en la aproximación gaussiana fija. El estimador completo no tiene garantía de óptimo global: usa cribado sin cota certificada, IEKF local, amplitud nominal en el replay final y proyección de fuente condicional. El tensor contiene pesos condicionados a las historias retenidas, sin calibración global de probabilidad.

La puntuación inicial se creó con `python cli/seven_successor_trial.py grade` (creación única de `results.json`, sin sobrescribir). Para verificar los artefactos preservados: `python scripts/verify_seven_successor.py`. Para regenerar este informe: `python scripts/report_seven_successor.py`. Las observaciones y predicciones se conservan; no se regeneran para reemplazar fallos o seleccionar otra muestra.
