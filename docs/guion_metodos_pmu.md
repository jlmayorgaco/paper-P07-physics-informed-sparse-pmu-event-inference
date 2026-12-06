# Métodos de diagnóstico con PMU dispersas

## Cómo explicar el observador con la figura 4

1. Antes de recibir reportes, simulamos en ANDES una falla en una barra, una apertura de línea, un pulso de torque en un generador y un cambio de carga. Guardamos qué verían los terminales para cada familia y activo. Los registros en reposo permiten estimar el ruido. Los registros de fallas despejadas muestran qué movimiento puede persistir durante la recuperación.
2. A cada reporte le hacemos dos preguntas. ¿Qué PMU sigue transmitiendo y hay indicios de un salto de magnitud local en una sola PMU? ¿Qué evento de red explica mejor el voltaje y la corriente de los canales disponibles? Conservar la identidad del instrumento permite distinguir su ubicación de la del evento físico.
3. Para entender el ajuste físico, pensemos en un generador. Quitamos de la medición la tendencia y el movimiento de recuperación esperado. Ajustamos la amplitud de la respuesta simulada para ese generador y medimos cuánto reduce la energía residual. Repetimos el ajuste para los generadores candidatos. La reducción indica qué sitio explica mejor la medición en esa ventana.
4. Antes de emitir la alarma, el observador contrasta la propuesta con su pronóstico y los eventos que ya aceptó. En el ejemplo, la PMU 5 deja de transmitir. La respuesta de los terminales disponibles favorece al generador de la barra 32. Al asociar el pulso con la pérdida, el observador emite una alarma mixta que identifica a ambos. Después vuelve la PMU y un nuevo pulso se atribuye a la barra 35. Los puntos del gráfico indican cuándo se declara cada evento en la secuencia de reportes.
5. La resolución depende de lo que llega a los terminales. Si dos generadores producen la misma respuesta después de seleccionar los canales y retirar la recuperación, el ajuste empata. También puede perderse un pulso cuya respuesta coincide con el movimiento que se retira. La amplitud ajustada es óptima para el candidato, la ventana y la pérdida cuadrática especificados. La alarma final también depende de las comprobaciones temporales y físicas.

[Figura 4 en PDF](../figures/generated/observer.pdf)

## Cómo presentar la comparación de la figura 5

| Método | Qué decisión toma | Dónde está el límite |
| --- | --- | --- |
| GNN de Yuan y colaboradores | Recibe una ventana de magnitudes de tensión. Estima qué PMU se relacionan entre sí en esa ventana, combina su información a varias escalas temporales y asigna una clase al evento. | Su salida publicada es una etiqueta de clase. Para identificar la barra de origen o la PMU afectada necesitaría otra salida y una evaluación específica. En este artículo sirve de referencia arquitectónica. |
| ExtraTrees evaluado en el artículo | Resume las magnitudes fasoriales, su variación y la disponibilidad en ventanas consecutivas. Los árboles promedian sus puntuaciones por clase. Después de confirmar la clase, el comparador busca el sitio físico mediante las respuestas de la red o identifica el instrumento con un segundo bosque, según corresponda. | Cinco decisiones favorables consecutivas, separadas por tres reportes, abarcan 0,40 s desde la primera hasta la quinta a 30 reportes/s. Si falla la confirmación de la clase, el localizador no llega a actuar. |
| Observador de red propuesto | Contrasta cada evento físico en un sitio concreto con la continuación de la trayectoria. En paralelo, evalúa la integridad de los canales. Puede devolver clase, instante estimado y ubicación física, instrumental o ambas para el caso mixto estudiado. | La cobertura y la recuperación limitan la distinción entre activos. El error de ajuste y el historial intervienen antes de que se publique una alarma. |
| CNN-F adaptada | La alarma física de ExtraTrees proporciona el inicio estimado. La CNN usa 30 reportes y, si hay historia suficiente, descuenta la recuperación prevista. Clasifica la familia a partir de autovalores modales y valores singulares. El catálogo físico ordena los sitios candidatos. | Depende del disparo de ExtraTrees y de que la ventana llegue a tiempo. La ruta del instrumento se conserva del comparador de árboles. |

[Figura 5 en PDF](../figures/generated/method_comparison.pdf) · [Artículo de Yuan y colaboradores](https://arxiv.org/abs/2010.01616)
