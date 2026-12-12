"""Compare the frozen source/time surfaces on the original two BUS35 errors."""
import io
from pathlib import Path
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from cli import relative_line_trial as study
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.special import logsumexp
from threadpoolctl import threadpool_limits


def surface(reader,report):
    m=study.base.method
    y,mask=m.coordinates(report)
    bg,_=m.backgrounds(reader.model,y,mask)
    curve=m.centered(y,mask,slice(m.START-18,m.START))[m.START-1:m.STOP]-bg[1]
    obs=curve[1:]-m.AR*curve[:-1]
    live=mask[m.START:m.STOP]&mask[m.START-1:m.STOP-1]
    by_time=[]
    for t in m.CLOCKS:
        sl=slice(t-m.START,t-m.START+m.LENGTH)
        u,v=np.zeros(18),np.zeros(18)
        for active in np.unique(live[sl],axis=0):
            inds=(live[sl]==active).all(axis=1)
            dual,energy=reader.terms(1,active)
            u+=np.einsum("tc,btc->b",obs[sl][inds][:,active],dual[:,inds])
            v+=energy[:,inds].sum(axis=1)
        likelihood=u[:,None]*m.DOSES-.5*v[:,None]*m.DOSES**2
        by_time.append(logsumexp(likelihood.reshape(2,-1),axis=1))
    arr=np.asarray(by_time)
    prediction=reader.read(report)["arms"]["hybrid"]
    sums=logsumexp(arr,axis=0)
    np.testing.assert_allclose(sums[0]-sums[1],prediction["score"],atol=1e-7)
    return arr-arr.max(),prediction


def plot():
    study.base.block_plant()
    reader=study.check()
    absolute=study.base.method.Reader(reader.model)
    rows=study.plant.read(study.DEST/"audit.json")["historical_errors"]
    folder=ROOT/"reproducibility/seven_reclosure_20261211"
    figure,axes=plt.subplots(2,2,figsize=(10,6.7),sharex=True,layout="constrained")
    with zipfile.ZipFile(folder/"observations.zip") as z:
        for i,row in enumerate(rows):
            report=np.load(io.BytesIO(z.read(row["id"]+".npy")),allow_pickle=False)
            for j,model in enumerate((absolute,reader)):
                ax=axes[i,j]
                values,pred=surface(model,report)
                for k,color in enumerate(("#007b83","#b35416")):
                    ax.plot(study.base.method.CLOCKS,values[:,k],color=color,label=f"BUS{35+k}")
                ax.axvline(row["true_onset"],color="0.25",ls="--",lw=1.2,label="Inicio real")
                missing=np.flatnonzero(report[300:501,6,4]==0)+300
                if missing.size:
                    ax.axvspan(missing.min(),missing.max()+1,color="0.5",alpha=.12,label="PMU29 ausente")
                case=("Tras LINE6–7" if row["family"]=="other_line" else "Torque con pérdida de PMU29")
                ax.set_title(case+" · "+("ángulos absolutos" if j==0 else "ángulos relativos"),fontsize=10)
                ax.text(.02,.04,f'Primera: BUS{pred["bus"]} · inicio: {pred["onset"]}',transform=ax.transAxes,
                        fontsize=9,bbox=dict(facecolor="white",alpha=.9,edgecolor="none"))
                ax.grid(alpha=.15)
                if i==1:
                    ax.set_xlabel("Reporte candidato a 30 Hz")
                if j==0:
                    ax.set_ylabel("Log-evidencia relativa al máximo")
    axes[1,1].legend(loc="lower right",bbox_to_anchor=(1.,.14),fontsize=8)
    figure.suptitle("Dos eventos históricos con torque verdadero en BUS35")
    figure.savefig(study.DEST/"reloj_bus35.png",dpi=150)
    plt.close(figure)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        plot()
