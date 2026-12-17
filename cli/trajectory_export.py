"""Extend the original equilibrium output map by one current phase. No TDS runs."""
import numpy as np
from threadpoolctl import threadpool_limits
from models.native_state_model import NativeStateModel, ROOT, FEATURE_SCALE

DEST = ROOT/"reproducibility/trajectory_map"
PARENT = ROOT/"reproducibility/transfer_36/equilibria.npz"


def export():
    eq = np.load(PARENT, allow_pickle=False)
    rows = []
    for i, load in enumerate(eq["load"]):
        with NativeStateModel(load_scale=float(load)) as p:
            s = p.linearize()
            for k in ("F","Gamma"):
                np.testing.assert_allclose(s[k],eq[k][i],rtol=1e-7,atol=1e-10)
            angles = s["H"][3::4]*FEATURE_SCALE[3::4,None]
            np.testing.assert_allclose(angles[:7],.021*eq["H"][i],rtol=1e-7,atol=1e-10)
            assert s["time"]==0. and np.max(abs(s["measurement_input_sensitivity"]))<1.e-9
            rows.append(angles[-1])
            print(load, np.linalg.norm(rows[-1]),flush=True)
    DEST.mkdir(exist_ok=True)
    with (DEST/"phase39.npy").open("xb") as fp:
        np.save(fp,np.stack(rows),allow_pickle=False)


if __name__=="__main__":
    with threadpool_limits(1):
        export()
