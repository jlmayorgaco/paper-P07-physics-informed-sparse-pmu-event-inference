# Trazabilidad final de revisión — 4 diciembre 2026

Nota de integración posterior: el informe original se conserva abajo.
El filtro causal y las tres comparaciones CAL con reloj real ya están
completos y auditados; sus resultados y límites están en el registro
canónico `REVISION_20261204_RESPONSE.md`. El ensayo de software al 1 %
seguía activo en esta actualización. Estos avances no cierran la
validación independiente ni convierten el MHE de referencia en el
observador evaluado.

Revisión de lectura y estado editorial; no se inspeccionaron corridas activas ni se modificaron fuentes del artículo.

## Hallazgos y acciones

1. **Cronómetro — artículo resuelto; memo de lectura desactualizado.** `sections/primary_results.tex` define el origen como llegada del informe cero, exige entrega dentro de 1.5 s y usa el retorno medido de la llamada que publica la alarma, con límites inclusivos. `sections/primary_latency.tex` precisa qué cuantiles se condicionan a los emparejamientos y que no se imputa latencia a las omisiones. Esto resuelve la pregunta que queda abierta al final de `docs/REVISION_20261204_FINAL_READING.md`; actualizar ese dictamen para que no presente la ambigüedad como vigente. Las marcas de informe aún se usan para exposición de recuperación, una métrica distinta y así descrita en `sections/primary_results.tex`.

2. **Controles ampliados — evidencia de desarrollo, no comparación en igualdad de alarmas ni de tiempo.** `sections/revision_validation.tex` identifica 359 vistas/259 padres de ajuste y 120/81 de calibración; el replay completo usa las marcas de informe y excluye cómputo y cola. Incluye bosque ampliado, CNN-F y ablaciones, con sus fallos y coste de extras. `sections/primary_results.tex` deja claro que el control forestal original usó un presupuesto de calibración de una alarma por 70 y que no se conserva una selección equivalente para el observador. Mantener explícitos ambos límites: los resultados no prueban superioridad intrínseca ni emparejan presupuesto de alarma. `M6` parcial y `E1` en `docs/REVISION_20261204_RESPONSE.md` reflejan correctamente lo pendiente; no presentarlos como cerrados.

3. **Perturbaciones — alcance descrito correctamente; evidencia aún parcial.** `sections/revision_validation.tex` describe el error complejo relativo AR(1), añadido sobre el ruido existente y compartido por vistas del mismo padre. El texto informa el resultado de 0.1% en reloj de medición y advierte que no es robustez de campo. La tabla generada vigente incluye nominal y 0.1%; no acredita por sí misma el ensayo al 1% ni una respuesta de filtro causal. `M3` sigue abierto en `reproducibility/review_closure.json`; conservar ese estado hasta consolidar esos resultados y documentar el modelo/filtro. Los sweeps de desajuste de máquina/carga siguen pendientes según `closing_discussion.tex` y `M2`.

4. **Matemática propuesta frente a lector ejecutado — separación suficiente.** `sections/atlas_method.tex` llama al MHE/MAP un problema de referencia y limita el solver lineal a verificar la especialización Gaussiana; distingue de forma expresa los scores y gates ejecutados. `sections/executed_observer.tex` especifica el estado y las rutas del observador medido. La integridad de cierre también declara que las pruebas algebraicas no son ensayos de eventos y que el MHE no es un lector integrado. Mantener estos límites en resumen y conclusión; no atribuir al lector primario las prestaciones del estimador de referencia.

## Consolidación

`docs/REVISION_20261204_RESPONSE.md` y `reproducibility/review_closure.json` mantienen las distinciones esenciales: nuevas corridas son TRAIN/CAL, no evaluación independiente; los objetivos 0.96 y siete extras son contrato del estudio, no umbral universal de IEEE. La acción editorial inmediata es sincronizar el memo de lectura sobre el reloj. No cambiar los estados de cierre hasta que la corrida de perturbación pendiente y su resumen estén consolidados.
