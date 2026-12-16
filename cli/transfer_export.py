"""Optional export of equilibrium Jacobians. No disturbance or forward TDS run."""
import json
import numpy as np
from threadpoolctl import threadpool_limits
from models.native_state_model import NativeStateModel, ROOT
from cli.iekf_trial import write, digest
import andes

OUT = ROOT/"reproducibility/transfer_36"


def export():
    rows,checks = [],[]
    for load in (.94,.97,1.,1.03,1.06):
        with NativeStateModel(load_scale=load) as plant:
            state = plant.linearize()
            ref = plant.calibration.REFERENCE
            center = json.loads((ref/"stochastic_model.json").read_text())[
                "families"]["current_magnitude"]["normalization_center"]
            assert tuple(plant.system.GENROU.bus.v)==tuple(range(30,40))
            assert np.max(abs(state["measurement_input_sensitivity"]))<1.e-9
            assert state["time"]==0.
            rows.append(dict(load=load,H=state["H"][3:28:4]*.012/.021,F=state["F"],
                             Gamma=state["Gamma"],current=abs(plant._base_i)+center))
            checks.append(dict(load=load,**state["constraint_audit"]))
            print(load,rows[-1]["current"],flush=True)
    files = [ROOT/"models/native_state_model.py",ref/"terminal_mapping.csv",
             ref/"stochastic_model.json",ROOT/"output/reproducibility/runtime/src/andes_paired_torque_dec01.py"]
    provenance = {p.name:digest(p) for p in files}
    from pathlib import Path
    provenance["case"] = digest(Path(andes.get_case("ieee39/ieee39_full.xlsx")))
    np.savez_compressed(OUT/"equilibria.npz",**{k:np.stack([r[k] for r in rows]) for k in rows[0]})
    write(OUT/"export.json",dict(sha256=provenance,checks=checks))


if __name__=="__main__":
    OUT.mkdir(exist_ok=True,parents=True)
    if any((OUT/f).exists() for f in ("protocol.json","export.json","equilibria.npz")):
        raise ValueError("export precedes freeze")
    with threadpool_limits(limits=1):
        export()
