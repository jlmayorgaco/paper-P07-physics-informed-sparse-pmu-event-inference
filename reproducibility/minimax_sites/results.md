# Pronósticos congelados y resultados

Se evaluaron 15 pares en dos contextos. Cada celda corresponde a 16 lecturas, ocho por fuente verdadera. Los registros y perturbaciones se comparten entre comparaciones de un mismo bloque. El margen de 3,2897 se fijó antes de generar la prueba.

| Contexto | Pares con decisión única / 15 | Únicas correctas | Únicas erróneas | Dos barras | Cobertura | Centro físico correcto | Centroide correcto |
|---|---:|---:|---:|---:|---:|---:|---:|
| Falla aislada | 3/15 | 48 | 0 | 192 | 240 | 216 | 240 |
| Carga previa en BUS8 | 0/15 | 0 | 0 | 240 | 240 | 152 | 240 |

Las decisiones de dos barras incluyen ambas fuentes por construcción. La cobertura y el número de ubicaciones únicas responden a preguntas diferentes. Los dos controles están obligados a elegir un sitio.

| Sitios | Distancia aislada | Aislada, pronóstico y aciertos únicos | Distancia tras BUS8 | Tras BUS8, pronóstico y aciertos únicos |
|---|---:|---|---:|---|
| 11-12 | 0–4.015e-06 | Ambas | 0–0.0003349 | Ambas |
| 11-13 | 0–5.339e-06 | Ambas | 0–0.0002608 | Ambas |
| 11-20 | 604.5–604.5 | Una, 16/16 | 0–0.0003153 | Ambas |
| 11-33 | 687.8–687.8 | Una, 16/16 | 0–0.0004725 | Ambas |
| 11-34 | 650.9–650.9 | Una, 16/16 | 0–0.0003851 | Ambas |
| 12-13 | 0–5.344e-06 | Ambas | 0–0.0003347 | Ambas |
| 12-20 | 0–4.138e-06 | Ambas | 0–0.0003346 | Ambas |
| 12-33 | 0–4.039e-06 | Ambas | 0–0.0004717 | Ambas |
| 12-34 | 0–4.065e-06 | Ambas | 0–0.000384 | Ambas |
| 13-20 | 0–5.337e-06 | Ambas | 0–0.0003152 | Ambas |
| 13-33 | 0–5.498e-06 | Ambas | 0–0.0004717 | Ambas |
| 13-34 | 0–5.6e-06 | Ambas | 0–0.000384 | Ambas |
| 20-33 | 0–1.994e-06 | Ambas | 0–0.0004716 | Ambas |
| 20-34 | 0–1.956e-06 | Ambas | 0–0.0003839 | Ambas |
| 33-34 | 0–2.007e-06 | Ambas | 0–0.0004755 | Ambas |

## Radios por barra y contexto

| Barra | Radio aislada | Medias de prueba dentro / 8 | Radio tras BUS8 | Medias de prueba dentro / 8 |
|---|---:|---:|---:|---:|
| 11 | 10.178 | 8 | 155.693 | 5 |
| 12 | 18.771 | 8 | 185.008 | 5 |
| 13 | 18.052 | 8 | 99.930 | 8 |
| 20 | 8.509 | 8 | 131.963 | 8 |
| 33 | 6.577 | 8 | 222.430 | 8 |
| 34 | 6.963 | 8 | 157.867 | 8 |

El mayor ancho numérico del intervalo de distancia fue 0.000475. En las 432 lecturas con ambas barras, el centro físico nominal habría acertado 320 y el centroide 432. Desfase del inicio estimado respecto de la orden ANDES, en reportes (desfase, cantidad): [(1, 96)].

Como diagnóstico posterior, medimos la distancia del centro físico al centroide de calibración en las mismas coordenadas que definen el radio. Según la barra, ese desplazamiento alcanza entre 96.0 % y 98.2 % del radio en falla aislada y entre 99.6 % y 99.9 % tras BUS8. Ampliar un elipsoide centrado en la predicción física para cubrir ese sesgo amplía también el conjunto en direcciones donde el desplazamiento medio apenas lo requiere.

![Separación por par y por historia previa](distances.png)
