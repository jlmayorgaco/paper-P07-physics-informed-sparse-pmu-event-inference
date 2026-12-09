# Contraste forense P07 de siete clases bajo ruido e inercia

El [protocolo publicado antes de generar los registros](../reproducibility/forensic_stress/freeze_20261209.json)
fija el código, los catálogos, la poda de 0.01, el calendario, las semillas,
la generación y la puntuación. Compara el lector forense de estado móvil
con el de trayectoria nativa fija. Los dos procesan el registro completo y
comparten los candidatos, las amplitudes estáticas y la covarianza ajustada
con datos tranquilos de entrenamiento. Este contraste corresponde al reloj
del registro. La prueba primaria de 1.5 s usa otro protocolo.

## Diseño pareado

Cinco padres ANDES nuevos de 24 s suministran las siete clases y un control
sin eventos posteriores a la prehistoria. Cada padre tiene cuatro brazos.

| Brazo | Inercia de la planta | Error añadido |
|---|---:|---:|
| Nominal | 1.00 veces nominal | 0 |
| Ruido | 1.00 veces nominal | 0.1% de tensión |
| Inercia | 1.20 veces nominal | 0 |
| Conjunto | 1.20 veces nominal | 0.1% de tensión |

Los diez parámetros de inercia se multiplican antes del flujo de potencia y
la integración dinámica. Las dos plantas comparten la semilla de ruido
nativo y el calendario de cada padre. En los brazos con ruido, la secuencia
compleja relativa tiene partes gaussianas estacionarias con AR(1) de 0.65.
La corriente recibe el mismo error a mitad de amplitud en sus coordenadas
físicas antes de devolver el centro de calibración. La misma realización
añadida se usa en los dos brazos con ruido. El transformador de observación
se aplica antes de superponer pérdidas y corrupciones. El lector conserva
el modelo nominal en los cuatro brazos. La unidad física pareada sigue
siendo cada uno de los cinco padres.

| Padre | Eventos puntuados |
|---|---|
| Eléctrico | Falla de barra y apertura de línea |
| Mecánico y demanda | Pulso de torque y cambio de demanda |
| Instrumental | Pérdida de PMU y sesgo de magnitud |
| Mixto | Pulso de torque y pérdida de PMU en el mismo episodio |
| Control | Ningún evento nuevo |

Los primeros 45 reportes se ocultan para que la prehistoria mecánica entre
como incertidumbre de estado. Un borde en la máscara a partir del primer
reporte disponible indica la identidad de la PMU ausente. El caso mixto
exige que las propuestas de torque y pérdida empiecen a lo sumo con ocho
reportes de diferencia y consume una sola pérdida. El sesgo de magnitud
compite con los candidatos físicos y modifica voltaje y corriente en el
mismo instrumento. La trayectoria nativa depende solo de las hipótesis
físicas. El ajuste de amplitud usa las mismas covarianzas en ambos lectores.

## Puntuación y auditoría

Se empareja por inicio con una tolerancia fija de ocho reportes. Detección
cuenta coincidencias de inicio, familia cuenta coincidencias de clase y un
diagnóstico exacto requiere la clase y todos los activos. Una declaración
extra queda sin emparejar. En particular, el caso mixto requiere coincidencia
de generador y PMU. Se sellan registros y predicciones antes de puntuar.

El lector móvil conserva dos direcciones dinámicas de la prehistoria. El
lector fijo suprime esas dos direcciones y conserva la amplitud estática.
El recuento exhaustivo verifica la evidencia del catálogo móvil y su cota
de poda. La cota posterior se refiere a las historias propuestas. La
reconstrucción nativa de cada calendario se comparte entre brazos si el
calendario nominal es idéntico. El caché guarda simulaciones de hipótesis
del lector con planta nominal.

## Reproducción

Con el runtime del [lector forense anterior](forensic_andes.md#ejecutar-y-verificar)
ya materializado, ejecutar desde la raíz del repositorio.

```powershell
$f = 'reproducibility/forensic_stress/freeze_20261209.json'
$i = 'output/forensic_stress_inputs'
$o = 'output/forensic_stress_result'
python cli/forensic_stress.py generate --freeze $f --inputs $i --workers 8
python cli/forensic_stress.py reconstruct --freeze $f --inputs $i --output $o --workers 8
python cli/forensic_stress.py score --freeze $f --output $o
python scripts/render_forensic_stress.py $o tables/generated/forensic_stress_result.tex --check
```

## Resultado congelado

| Condición | Detectados móvil/fijo | Clase correcta móvil/fijo | Exactos móvil/fijo | Extras móvil/fijo | Registros fallidos |
|---|---:|---:|---:|---:|---:|
| Nominal | 5/6 | 5/6 | 5/5 | 2/4 | 0 |
| Ruido | 5/6 | 5/6 | 5/5 | 2/3 | 0 |
| Inercia | 5/6 | 5/6 | 5/5 | 2/3 | 1 |
| Conjunto | 5/6 | 5/6 | 5/5 | 3/4 | 0 |

El estado móvil pasó de 14 a 9 extras frente al fijo al sumar los cuatro brazos pareados. Ambos ubicaron exactamente cinco eventos por brazo. El fijo detectó una falla adicional en cada brazo y la asignó a BUS29, cuando ocurrió en BUS32. El móvil omitió esa falla. Ambos acertaron apertura, torque, pérdida de PMU, sesgo y episodio mixto en los cuatro brazos. El cambio de demanda quedó entre 51 y 57 reportes tarde, fuera del emparejamiento. En el caso mixto se verificaron los dos activos.

El brazo de inercia conserva 1 fallo de ejecución del registro quieto. El diagnóstico sobre la copia sellada reprodujo el argmax de una ventana vacía. Una firma larga ya excedía su último inicio evaluable dentro del vecindario de una firma corta. Ambos lectores comparten ese cribado y ese registro queda como fallo, con cero declaraciones emitidas en la tabla.

La cota máxima de poda fue 1.01e-04 en los 19 registros completados. Todos los ganadores coincidieron con el recuento exhaustivo. Se calcularon 242 trayectorias nominales del banco en 550.7 s de pared con ocho trabajadores y caché compartido. La reconstrucción es forense.

[Observaciones, predicciones selladas y auditoría](../reproducibility/forensic_stress/campaign_20261209/). La tabla del manuscrito se regenera desde el archivo de puntuación del mismo directorio.
