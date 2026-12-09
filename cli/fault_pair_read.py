"""Conservative output for an already identified shunt with BUS23 and BUS35 as rivals."""
import argparse
import os
from pathlib import Path
import sys

for var in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[var] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import expit
from cli import fault_site_trial as trial
from cli.iekf_trial import read, write
from models import fault_site_certificate as cert
from models.forensic_sweep import inputs
from models.iekf_grid import DURATION


def decide(active, full, witness):
    boundary = np.log((1-cert.ALPHA)/cert.ALPHA)
    for bus, sign in ((23,-1), (35,1)):
        if sign*active >= boundary and sign*full >= boundary and list(witness) == [bus,bus]:
            return [bus]
    return list(cert.PAIR)


def pair_read(model, report, centroids, load_start=None):
    reader = model.reader
    first, y, mask, sd, scale, _ = inputs(reader, report)
    try:
        onset = cert.locate_drop(report)
        features = cert.phase_features(report,onset)
    except ValueError as exc:
        return dict(sites=list(cert.PAIR), reason=str(exc), onset=None)
    t = onset-first
    finish = t+DURATION[1]
    a = None if load_start is None else load_start-first
    if a is not None and (a < 0 or a+DURATION[4]>t):
        return dict(sites=list(cert.PAIR), reason="incomplete common BUS8 prehistory", onset=onset)
    load = (4,8,8)
    def step(state,k,key,release=None):
        x,p = state
        if release is not None:
            b = model.clearance[release]
            p = p+b@b.T
        mode = reader.normal if key is None else reader.grid.mode(key)
        return reader.advance((x,p), y[k], mask[k], sd, mode, scale[k])
    common = reader.grid.x0, reader.p0
    for k in range(t):
        in_load = a is not None and a <= k < a+DURATION[4]
        release = a is not None and k == a+DURATION[4]
        common, _ = step(common,k,load if in_load else None, load if release else None)
    phases = {}
    for bus in cert.PAIR:
        key = (1,bus,bus)
        state, scores = common, np.zeros(2)
        for k in range(t,len(y)):
            state, inc = step(state,k,key if k<finish else None,key if k==finish else None)
            scores[int(k>=finish)] += inc
        phases[bus] = scores
    active, after = phases[35]-phases[23]
    full = active+after
    witness = []
    for i, x in enumerate(features):
        d = [np.linalg.norm(x-np.asarray(centroids[str(b)][i])) for b in cert.PAIR]
        witness.append(None if d[0] == d[1] else cert.PAIR[int(np.argmin(d))])
    sites = decide(active, full, witness)
    return dict(sites=sites, onset=onset, witness=witness, active=active, after=after, full=full,
                p35_active=float(expit(active)), p35_full=float(expit(full)), omitted_mass=0.)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pmu", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--bus8-start",type=int,help="first affected report of a known prior BUS8 load")
    args = p.parse_args()
    trial.verify()
    lock = read(trial.LOCK)
    if lock["freeze"] != trial.base.digest(trial.FREEZE):
        raise ValueError("unbound calibration")
    trial.init_reader()
    result = pair_read(trial.model, np.load(args.pmu,allow_pickle=False),lock["centroids"],args.bus8_start)
    write(args.output,result)


if __name__ == "__main__":
    main()
