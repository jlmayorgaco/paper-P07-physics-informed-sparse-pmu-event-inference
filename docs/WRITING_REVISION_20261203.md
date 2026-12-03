# Revisión de escritura y argumento científico — 3 de diciembre de 2026

El artículo presenta primero el problema, el método y sus resultados medidos. Las restricciones matemáticas acompañan a las ecuaciones y los límites experimentales se reúnen en la discusión. Esta revisión modifica la exposición; conserva los resultados, los umbrales y las implementaciones congeladas.

## Cambios realizados

| Parte | Cambio | Evidencia o alcance conservado |
|---|---|---|
| Resumen | Problema → formulación → implementación evaluada → comparación pareada → implicación física. | 510 eventos, 30 bloques, 413 diagnósticos exactos, macro-F1 0.794, 100 extras; comparadores con pocos datos. |
| Introducción | Tres contribuciones explícitas y una explicación directa del papel de la recuperación y la condición instrumental. | Siete clases; dos ubicaciones para el evento mixto. |
| Trabajos relacionados | Posicionamiento afirmativo dentro del filtrado multihipótesis. | El aporte se refiere a las hipótesis físicas y la información conservada, sin atribuir novedad al principio general de Bayes. |
| Sección III | Separación entre la solución de estado, la decisión de clase/activo y el plazo de entrega. | El MAP de estado tiene solución exacta en el caso lineal gaussiano; la decisión de etiqueta minimiza pérdida cero-uno para el posterior suministrado. El problema no lineal y la parada no reciben una garantía global. |
| Implementación | Descripción de los canales disponibles, respuestas nativas y comprobaciones de historia. | Todas las métricas de siete clases pertenecen al observador de banco de respuestas; el MHE conjunto sigue como referencia pendiente de integración. |
| Resultados | Ganancia pareada frente al ExtraTrees evaluado y localización de fallas/aperturas al comienzo del análisis. | Diferencia exacta 61.8 puntos porcentuales; intervalo 95% por bloques 57.6–65.7. No se generaliza a todos los modelos aprendidos. |
| Discusión | Interpretación física antes de límites de operación, ruido, transferencia y tamaño de entrenamiento. | Se conservan los resultados adversos de ruido, transferencia y recuperación condicional, junto con los requisitos experimentales pendientes. |
| Conclusión | Resultado medido e implicación concreta: conservar movimiento y su incertidumbre durante el despeje. | Se mantienen los 100 extras y el alcance nominal de la evaluación. |
| README | Tabla primaria y ubicación correcta de las comparaciones históricas. | Los resultados de cohortes diferentes permanecen separados. |

## Comprobaciones

- Las ecuaciones y los valores de configuración permanecen iguales.
- La comparación pareada procede de `reproducibility/andes7/results.json`; no es un nuevo experimento.
- El resumen tiene 222 palabras, dentro del intervalo de 150–250.
- La compilación principal conserva 12 páginas. Se inspeccionan las figuras a su tamaño de publicación y se ejecuta el verificador de las figuras protegidas.
- `reproducibility/verify_results.py` reconstruye las mismas métricas desde las declaraciones publicadas.
- La revisión de escritura no cambia los estados de `reproducibility/review_closure.json`: 3 objeciones cerradas, 8 parciales y 3 abiertas. La comprobación de preparación para envío sigue señalando los experimentos y las metas pendientes.

No se declara una aceptación garantizada ni el cierre del 100% de la revisión. Para cerrar las objeciones restantes hace falta ejecutar y documentar las pruebas señaladas en el registro, además de mejorar el punto de operación del estimador.
