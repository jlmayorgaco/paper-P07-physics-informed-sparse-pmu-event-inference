"""Numerical sensitivity only. Never replace a failed record of the registered trial."""
from concurrent.futures import ProcessPoolExecutor
import io
import sys
from unittest.mock import patch
import zipfile

import numpy as np
from threadpoolctl import threadpool_limits

from cli import seven_support_trial as trial

DEST,base = trial.DEST,trial.base
FOLDER = trial.TEMP/"step256"
ARC = DEST/"step256.zip"
INDEX = DEST/"step256.json"
RESULT = DEST/"step256_results.json"


def finer(row):
    from andes.routines.tds import TDS
    init = TDS.init
    observed = []

    def initialize(system,*args,**kwargs):
        system.config.tstep = 1/256
        result = init(system,*args,**kwargs)
        observed.append(float(system.config.tstep))
        return result

    trial.seven.old.RUN = FOLDER
    with patch.object(TDS,"init",initialize):
        receipt = trial.seven.old.generate_one(row)
    if "failure" not in receipt and (not observed or set(observed)!={1/256}):
        raise RuntimeError("unverified integration step")
    return dict(receipt,initialized_steps=observed)


def generate():
    from cli import forensic_stress as native
    plan = trial.verify()
    if trial.config(native.base.Plant(base.RUNTIME))!=plan["plant"]:
        raise ValueError("plant changed")
    failed = {r["id"] for r in base.read(trial.GEN)["records"] if "failure" in r}
    FOLDER.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(6,initializer=native.init_worker,initargs=(base.RUNTIME,)) as pool:
        rows = list(pool.map(finer,[r for r in plan["rows"] if r["id"] in failed]))
    with zipfile.ZipFile(ARC,"x") as z:
        for r in rows:
            if "failure" not in r:
                path = FOLDER/(r["id"]+".npy")
                if base.digest(path)!=r["sha256"]:
                    raise ValueError("file changed")
                trial.seven.add_entry(z,path.name,path.read_bytes())
    base.write(INDEX,dict(archive=base.digest(ARC),original=base.digest(trial.GEN),records=rows,
        scope="Post-hoc numerical sensitivity only. Same failed cases and seeds with 1/256 s at TDS.init. "
              "The upstream runtime has a constant step string in its return metadata; use the observed configuration here."))


def replay():
    if trial.NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant imported")
    sys.meta_path.insert(0,trial.NoPlant())
    rows = {r["id"]:r for r in trial.verify()["rows"]}
    manifest = base.read(INDEX)
    if manifest["archive"]!=base.digest(ARC) or manifest["original"]!=base.digest(trial.GEN):
        raise ValueError("manifest mismatch")
    bank,t = trial.load_bank(DEST)
    data = {}
    with zipfile.ZipFile(ARC) as z:
        for r in manifest["records"]:
            key = r["id"]
            data[key] = None if "failure" in r else np.load(io.BytesIO(z.read(key+".npy")),allow_pickle=False)
    result = dict(manifest=base.digest(INDEX),runs={})
    for view in ("full","without39"):
        for name,reader in (("original",trial.locate),("support",trial.locate_supported)):
            scores = []
            for rid,a in data.items():
                if a is not None and view=="without39":
                    a[:,trial.sw.PMUS.index(39),:] = 0.
                calls = [] if a is None else reader(a,bank,t)
                scores.append(trial.scored(rows[rid],calls,a is None))
            v = trial.metrics(scores)
            result["runs"][view+"_"+name] = dict(metrics=v,rows=scores)
            print(view,name,v["exact"],v["scheduled"],v["extras"],v["failed"])
    if RESULT.exists():
        if base.read(RESULT)!=result:
            raise ValueError("results mismatch")
    else:
        base.write(RESULT,result)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        {"generate":generate,"replay":replay}[sys.argv[1]]()
