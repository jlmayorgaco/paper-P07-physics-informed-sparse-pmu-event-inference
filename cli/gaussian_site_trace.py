"""Retrospective worked example of a bias-corrected Gaussian site posterior.

Use an anonymous PMU .npy file from the minimax archive and its known prehistory.
Iteration runs over the eight whitened forensic features. Sites have equal priors.
The mean is the clean calibration centroid. The latent covariance is a scalar
times the identity in the identifiable right-singular subspace of each physical
tangent, using the mean sample variance about the centroid. The sensor noise
covariance is the identity in the frozen whitening coordinates. The final joint
Gaussian check is separate from the previously frozen minimax decision rule.
"""
import argparse
import io
import json
from pathlib import Path
import sys
import zipfile

import numpy as np
from scipy.linalg import solve_triangular
from scipy.special import logsumexp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import minimax_plant as study
from cli.iekf_read import NoPlant
from models.minimax_sites import observed


def calibration(lock, context, sites):
    transform = np.asarray(lock["transform"])
    models = lock["contexts"][context]["sites"]
    rows = study.base.read(study.DESIGN)["rows"]
    samples = {b: [] for b in sites}
    with zipfile.ZipFile(study.DEST/"development_clean.zip") as archive:
        for row in rows:
            b = row["bus"]
            if row["split"] == "calibration" and row["context"] == context and b in samples:
                raw = np.load(io.BytesIO(archive.read("clean/"+row["id"]+".npy")), allow_pickle=False)
                samples[b].append(transform @ observed(raw, row["time"]+1)[1])
    bank = {}
    for b in sites:
        model = models[str(b)]
        # For the thin SVD B=U S V', an isotropic latent prior needs only A=U S.
        A = np.asarray(model["axes"])
        mu = np.asarray(model["centroid"])
        sample = np.stack(samples[b])
        if len(sample) != 19 or not np.allclose(sample.mean(axis=0), mu, rtol=1.e-9, atol=1.e-9):
            raise ValueError("calibration mean differs from the frozen record")
        latent = np.linalg.solve(A, (sample-mu).T)
        variance = float(np.sum(latent**2)/(A.shape[1]*(len(sample)-1)))
        bank[b] = mu, A, variance
    return bank


def solve(y, bank):
    """Independent unit measurement noise in the common whitened observation coordinates."""
    sites = list(bank)
    log_weights = np.full(len(sites), -np.log(len(sites)))
    states = {b: (np.zeros(A.shape[1]), var*np.eye(A.shape[1])) for b, (_, A, var) in bank.items()}
    trace = []
    for k, value in enumerate(y):
        increments = []
        for i,b in enumerate(sites):
            mu,A,_ = bank[b]
            m,P = states[b]
            a = A[k]
            e = float(value-mu[k]-a@m)
            S = float(1.+a@P@a)
            gain = (P@a)/S
            ll = -.5*(np.log(2*np.pi*S)+e*e/S)
            log_weights[i] += ll
            rem = np.eye(len(m))-np.outer(gain,a)
            states[b] = m+gain*e, rem@P@rem.T+np.outer(gain,gain)
            increments.append(dict(innovation=e,variance=S,log_likelihood=ll))
        lp = log_weights-logsumexp(log_weights)
        trace.append(dict(coordinate=k+1,value=float(value),log_p=lp.tolist(),
                          p=np.exp(lp).tolist(),predictive=increments))

    joint = []
    for b in sites:
        mu,A,var = bank[b]
        # R'R = I + var A A'. QR avoids forming an ill-conditioned Gram matrix.
        root = np.linalg.qr(np.vstack([np.eye(len(y)),np.sqrt(var)*A.T]),mode="r")
        v = solve_triangular(root.T,y-mu,lower=True)
        joint.append(-np.log(len(sites))-.5*(len(y)*np.log(2*np.pi)+2*np.log(abs(root.diagonal())).sum()+v@v))
    err = float(np.max(np.abs(log_weights-joint)))
    if not np.allclose(log_weights,joint,rtol=1.e-9,atol=1.e-8):
        raise ArithmeticError("sequential likelihood disagrees with direct joint Gaussian")
    return dict(sites=sites,prior=np.full(len(sites),1/len(sites)).tolist(),trace=trace,
                map=sites[int(np.argmax(log_weights))],max_log_weight_difference=err)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("context", choices=study.CONTEXTS)
    p.add_argument("--sites", nargs="+", type=int, choices=study.BUSES, default=list(study.BUSES))
    args = p.parse_args()
    if len(set(args.sites)) != len(args.sites):
        p.error("candidate sites must be distinct")
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant module already imported")
    sys.meta_path.insert(0, NoPlant())
    lock = study.verify_lock()
    onset,raw = observed(np.load(args.input,allow_pickle=False))
    bank = calibration(lock,args.context,args.sites)
    result = solve(np.asarray(lock["transform"])@raw,bank)
    print(json.dumps(dict(onset=onset,context=args.context,**result),indent=2,allow_nan=False))


if __name__=="__main__":
    main()
