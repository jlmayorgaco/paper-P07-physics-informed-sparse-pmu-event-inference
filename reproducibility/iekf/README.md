# Kalman iterado independiente para P07

El lector recibe los parámetros estáticos del IEEE-39 y un arreglo de mediciones. Calcula cada predicción con NumPy y SciPy. ANDES genera los registros etiquetados en un proceso distinto. El ensayo se congeló en el commit `e686f30` antes de generar las trayectorias nuevas. Los archivos de esta carpeta permiten repetir la lectura sin instalar ANDES.

## Entrada y salida

| Entrada a 30 Hz, en el orden de los ocho terminales | Uso |
|---|---|
| \(\log(\lvert V_k\rvert/\lvert V_0\rvert)\), ángulo de \(V_k/V_0\) en radianes | Ajustar la tensión fasorial en las barras 2, 5, 6, 10, 19, 22, 29 y 39. |
| \(\lvert I_k\rvert\) en amperios más el desplazamiento de calibración, ángulo de \(I_k/I_0\) en grados | Ajustar la corriente en el extremo instrumentado de cada rama, con su orientación, ganancia y desfase. El extremo está especificado en `grid.json` y puede diferir de la barra de tensión. |
| Indicador binario de disponibilidad | Seleccionar las filas observadas de la medición y su jacobiano. El apagón común inicial queda fuera del período diagnosticado. |

La lectura de un registro produce `decisions.json` y `tensor.npz`. El primero contiene las ventanas, todas las hipótesis evaluadas, las llamadas y la media y covarianza predictivas para el siguiente reporte. El segundo permite consultar `probability[i-1,j-1,c]` y `log_probability[i-1,j-1,c]`. La clase 0 es ausencia de inicio local. Las clases 1 a 7 son falla en barra, apertura de rama, pulso de par, cambio de carga, pérdida de PMU, pulso de par con pérdida de PMU y sesgo de magnitud. Para una rama se usa \(i<j\). El índice diagonal identifica la barra o la PMU. `mixed_probability` identifica el par generador–PMU y `count_probability[n]` la probabilidad aproximada de \(n\) episodios. Una celda sin representación lleva `NaN`. Para probabilidades muy pequeñas se conserva el logaritmo.

## De Kirchhoff a los fasores

1. Cada rama aporta su matriz de admitancias de dos terminales a \(Y\), incluyendo tap complejo, carga capacitiva y derivaciones. El flujo AC resuelve el balance de potencia activa en las barras distintas de la de referencia y el de reactiva en las PQ. Con la solución \(v_0\), se calcula la corriente de cada generador y su fuerza electromotriz interna \(E^0_g=v_{0g}+z_g I^0_g\).
2. Para una hipótesis \(h\), se aplica su modificación física. Una falla añade \(1/(0.01+j0.10)\) a la admitancia diagonal. Una apertura retira la matriz completa de la rama y anula su corriente si está instrumentada. Un cambio de carga multiplica \(P+jQ\) de esa barra por 1.10. El pulso mecánico suma 0.10 p.u. al balance de potencia de la máquina. La pérdida de PMU se lee de la máscara. El sesgo suma 0.015 al canal logarítmico de tensión y 25 A al de corriente. Las duraciones de las cuatro acciones físicas son 15, 24, 30 y 30 reportes, respectivamente, y la del sesgo es 36.
3. La carga de potencia constante consume \(i_L(v)=\overline{S_L/v}\), con división por componentes. El lector usa su tangente alrededor de \(v_0\). Para \(J\) la matriz barra–generador y \(Z\) la impedancia diagonal de las máquinas, el balance que resuelve es

   \[
   (Y_h+JZ^{-1}J^\top)v
   -\operatorname{diag}\!\left(\overline{S_{L,h}}/\overline v_0^2\right)\overline v
   =JZ^{-1}E-2\overline{S_{L,h}/v_0}.
   \]

   Separar partes reales e imaginarias da un sistema real de 78 ecuaciones. Para cada topología se precalculan sus coeficientes afines \(v=b_h+A_h\Re E+B_h\Im E\). Tanto las tensiones como las corrientes terminales \(I=C_hv\) proceden de ese mismo balance.
4. El estado tiene 40 componentes. Cada máquina tiene ángulo eléctrico \(\delta\), desviación de velocidad \(w\), desviación de potencia del regulador \(p\) y desviación logarítmica de la magnitud interna \(\xi\). Con \(E=|E^0|\exp(\xi+j\delta)\) e \(I_g=Z^{-1}(E-J^\top v)\), las ecuaciones usadas por el lector son

   \[
   \dot\delta=2\pi60w,\quad
   M\dot w=P_e^0+p+u_h-\Re(E\overline I_g)-Dw,\quad
   T_g\dot p=-p-K_Rw,\quad \dot\xi=-\xi/0.8.
   \]

   Las operaciones entre máquinas en estas expresiones son por componente. La reducción conserva inercia y droop referidos a 100 MVA y usa \(T_3\) como constante del regulador. Para representar el primer intervalo de medición, fija la reactancia en la media de \(x'_d+(x''_d-x'_d)\exp(-t/T''_{d0})\) sobre ese intervalo. Las ecuaciones completas del excitador, saturación y controles de la planta quedan fuera del observador. El mapeo de terminales y el punto de operación sí son datos de ingeniería compartidos con la planta.

## Qué minimiza y cómo se actualiza

Con un paso de punto medio explícito de \(1/30\) s se obtiene la predicción \(m^-=f_{\Delta,h}(m)\). Su jacobiano \(F\) se calcula diferenciando ambos estadios. La incertidumbre evoluciona como \(P^-=FPF^\top+Q_k\). Un cambio entre los dos reportes anteriores eleva temporalmente el ruido de proceso para todas las hipótesis. Las escalas de \(R\) se estiman con diferencias robustas en los primeros 32 reportes desde el retorno y pisos por canal. Los ángulos se comparan con diferencias circulares.

Para un reporte \(y\) y una hipótesis \(h\), el costo local es

\[
J(x)=\tfrac12\|x-m^-\|^2_{(P^-)^{-1}}
     +\tfrac12\|y-g_h(x)\|^2_{R^{-1}} .
\]

Al linealizar \(g_h\) en \(x_r\), escribir \(H_r=\partial g_h/\partial x\) y anular el gradiente del problema cuadrático, se obtiene

\[
\begin{split}
S_r&=H_rP^-H_r^\top+R,\qquad K_r=P^-H_r^\top S_r^{-1},\\
x_{r+1}&=m^-+K_r[y-g_h(x_r)+H_r(x_r-m^-)] .
\end{split}
\]

El lector empieza en \(x_0=m^-\), conserva el mismo prior a lo largo de hasta tres iteraciones y usa la forma de Joseph para la covarianza. Los sistemas con \(S_r\) se resuelven por Cholesky. Este paso da el mínimo del subproblema cuadrático con \(P^-,R\) definidos positivos. El problema físico no lineal completo admite mínimos locales. [Bell y Cathey, 1993](https://doi.org/10.1109/9.250476)

La evidencia del reporte se calcula **antes** de ajustarlo, con la innovación \(e=y-g_h(m^-)\). Es \(-[e^\top S_0^{-1}e+\log|S_0|+d\log(2\pi)]/2\) para \(d\) coordenadas observadas. Así una hipótesis que se ajusta después de observar el reporte sigue pagando su error de predicción. El producto de estas verosimilitudes es aproximado porque la predicción física es no lineal y la covarianza de medida se aproxima por una diagonal.

## De la evidencia a la decisión

Se generan firmas con las mismas ecuaciones del lector. Se busca el perfil temporal de cada firma tras eliminar un nivel y una pendiente por canal. El método considera dos ventanas con anclas separadas por más de 100 reportes. Dentro de cinco reportes del ancla elige un inicio por clase y activo. Compara continuación con 39 fallas, 46 aperturas, 10 pulsos de par, 19 cambios de carga y ocho sesgos, siempre que exista soporte medible. Cada alternativa no nula tiene odds previos \(1/(122N)\) frente a continuación, donde \(N\) cuenta reportes desde la primera observación. La misma regla rige BUS8 y las otras barras de carga.

En cada ventana se normaliza la evidencia y se elige su máximo. La trayectoria ganadora proporciona el estado inicial para seguir leyendo. El tensor marginaliza todas las combinaciones de las distribuciones de ventana así obtenidas, incorporando pérdidas observadas y episodios mixtos. La enumeración no descarta masa **dentro de esas listas**. La selección de tiempos y el compromiso con un único estado entre ventanas carecen de una cota global de error. Las probabilidades son condicionales al catálogo, a las ventanas y al modelo. La validación usa archivos de 24 s y evalúa la exactitud forense, sin medir latencia online.

## Resultado del ensayo congelado

Los 40 registros pasaron de generación a lectura y puntuación. Las cuatro condiciones arrojaron los mismos recuentos. Las cuatro observaciones de cada escenario comparten diseño y ruido base.

| Por condición (10 registros) | Detectado y clase correcta | Clase, sitio e inicio correctos |
|---|---:|---:|
| Falla en barra | 4/4 | 3/4 |
| Apertura de línea | 1/1 | 1/1 |
| Pulso de par | 0/1 | 0/1 |
| Aumento de carga | 3/3 | 3/3 |
| Pérdida de PMU | 1/1 | 1/1 |
| Par y pérdida de PMU | 1/1 | 0/1 |
| Sesgo de PMU | 1/1 | 1/1 |
| **Total** | **11/12** | **9/12** |

Hubo cero alarmas extra. Las fallas en BUS14, BUS29 y BUS32 quedaron primeras entre 39 barras. En BUS35 el lector eligió BUS23 en las cuatro condiciones. En el caso nominal ambas candidatas tenían el mismo inicio y la diferencia de log-evidencia fue 14.06 a favor de BUS23. La probabilidad condicional de BUS35 fue aproximadamente \(7.84\times10^{-7}\). El inicio sobrevivió al cribado y la decisión de sitio fue excesivamente segura. En el escenario de par aislado, las dos anclas nominales fueron 420 y 532, lejos del inicio real 178. En el mixto identificó PMU19 y asignó el par a BUS36 en vez de BUS35.

Una auditoría posterior al sellado separó la log-verosimilitud de BUS23 menos la de BUS35. Un valor negativo favorece la barra verdadera. En las cuatro condiciones la recuperación invirtió la decisión. El script `python scripts/iekf_fault_evidence.py` reproduce las ventanas y comprueba que la suma coincide con el registro sellado.

| Condición | Mientras actúa la falla | Tras el despeje | Diferencia final |
|---|---:|---:|---:|
| Nominal | −31.56 | +45.62 | +14.06 |
| Ruido añadido | −29.67 | +44.50 | +14.83 |
| Inercia +20 % | −35.79 | +40.06 | +4.27 |
| Ambas | −33.86 | +38.96 | +5.09 |

Las cargas reales en BUS8 se declararon con un reporte de diferencia en las ocho vistas. En los otros 32 registros hubo cero falsas cargas BUS8, incluidos los 12 controles quietos. La repetición del histórico también quedó sin llamadas. En un entorno con solo NumPy y SciPy, la lectura de `nominal_p01` reprodujo el JSON y el tensor byte por byte.

## Reproducir

Desde la raíz del repositorio, para leer un archivo del paquete publicado con Python, NumPy y SciPy:

```powershell
python -m zipfile -e reproducibility/iekf/observations.zip output/iekf_replay/observations
python -E cli/iekf_read.py reproducibility/iekf/grid.json output/iekf_replay/observations/nominal_p01.npy output/iekf_replay/p01
```

Para inspeccionar la probabilidad de carga en BUS8 y el diagnóstico:

```python
import json
import numpy as np
from pathlib import Path

folder = Path("output/iekf_replay/p01")
print(json.loads((folder / "decisions.json").read_text())["calls"])
with np.load(folder / "tensor.npz") as result:
    print(result["log_probability"][7, 7, 4], result["count_probability"])
```

Para repetir la campaña con el runtime de generación de P07 instalado, usar una carpeta de salida nueva. Cada etapa comprueba el protocolo o los hashes correspondientes.

```powershell
python cli/iekf_trial.py generate --run output/iekf_replica
python cli/iekf_trial.py read --run output/iekf_replica
python cli/iekf_trial.py score --run output/iekf_replica
```

El archivo `observations.zip` contiene los 40 registros nuevos y su auditoría nativa. `predictions.zip` contiene el diagnóstico, la covarianza, el tensor y el sello de cada lectura, incluida la repetición histórica. `scores.json` conserva los emparejamientos, errores y llamadas extra. El protocolo, la procedencia de los datos y las versiones numéricas están en `freeze.json`.
