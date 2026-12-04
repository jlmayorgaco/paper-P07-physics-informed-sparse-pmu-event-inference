# Revisión editorial del manuscrito activo — 4 diciembre 2026

Seguimiento del autor: las recomendaciones 1 y 2 ya se aplicaron al caption
y al abstract. La definición del filtro y el análisis de su fila (punto 3)
ya figuran en `sections/revision_validation.tex`; no se duplica ese pasaje.
El caption canónico del protocolo se ajustará cuando termine el guard de
fuentes. Se conserva la distinción breve de alcance en el resumen y la
introducción porque evita atribuir las métricas al MHE; el detalle queda
en el método y la tabla de correspondencia.

Revisé la secuencia incluida por `main.tex` y los captions asociados. No encontré texto visible de bitácora como WIP, R02 o “The user”, ni nombres internos de corridas en el manuscrito activo. `\PSevenDraftFooter` está desactivado; los comentarios de protección en el fuente no se imprimen.

## Correcciones concretas recomendadas

1. **Distinguir la etiqueta antigua de Figura 2 de la clase 6 del artículo.** En `sections/narrative_problem.tex`, el caption de `fig:reference-event-types` habla de “Class 6” al describir la máscara ilustrativa. En el texto contiguo, la clase 6 del artículo significa torque más pérdida de PMU. Añadir “panel 6 del esquema de SGSMA” (o equivalente) al caption para evitar una colisión de etiquetas. Conservar intacta la imagen protegida.

2. **Ajustar la descripción corta de la perturbación en el abstract.** El abstract la llama “software voltage-phasor RMS error”. `sections/revision_validation.tex` especifica que se añade error complejo relativo de voltaje y que el readout de corriente recibe el mismo draw a media amplitud. Describirlo como perturbación del readout fasorial parametrizada por RMS relativo de voltaje; así el resumen no sugiere que solo se perturban voltajes.

3. **Definir y comentar la fila “Causal filter”.** La tabla `tables/generated/measurement_revision_comparison.tex` incluye una comparación de filtro, pero `sections/revision_validation.tex` solo describe la ley de ruido AR y comenta el resultado con $\rho=0.001$. Añadir una explicación breve del filtro que realmente se usó y una frase de lectura de su fila (exactitud 0.760, macro-F1 0.838, 27 extras); mantener claro que es un replay de reloj de medición. No deducir causalidad de la comparación.

4. **Humanizar el caption del protocolo.** El caption actual de `tables/generated/seven_class_protocol.tex` está escrito como nota de renderer (“F/C/T…; … T only”). La nota inferior define F/C/T, así que el caption puede decirlo en una oración natural: pools realizados de ajuste, calibración y prueba; las leyes y rangos observados corresponden solo a prueba, y ajuste/calibración pueden usar diseños distintos. La corrección del renderer ya está prevista; aplicar después de levantar el guard.

5. **Reducir una repetición leve sobre el estimador de referencia.** El límite MHE/MAP frente al observer aparece en el abstract, la introducción, la tabla de correspondencia y la conclusión. Es una distinción importante; puede declararse con detalle en método y resumirse una vez en conclusión, sin repetir la negación de optimalidad en varias frases.

## Lo que está claro

El contrato del cronómetro, la población de 30 bloques y las dependencias dentro de bloque están definidos en `sections/primary_results.tex`; los captions de comparación explican denominadores, extras y requisitos de sitios. La discusión conserva los resultados negativos y limita explícitamente las conclusiones sobre generalización, exposición, filtros y mismatch. No recomiendo recortar esos límites ni alterar figuras o datos.
