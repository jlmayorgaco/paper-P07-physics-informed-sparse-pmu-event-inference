"""Estimate channel-wise shrinkage of P07 switch predictions from independent no-torque repeats."""
import numpy as np
from models.reclosure_separation import INERTIAS, measured_reference


def centered(trace):
    # Unknown offsets are already eliminated by the online baseline operator.
    return trace - trace.mean(axis=-2,keepdims=True)


def reliable_trajectory(knots, physical, records):
    cross = np.zeros(32)
    energy = np.zeros(32)
    means = []
    indices = [int(np.abs(INERTIAS-m).argmin()) for m in knots]
    for m,i in zip(knots,indices,strict=True):
        curves = np.stack([measured_reference(report) for inertia,report in records if np.isclose(inertia,m)])
        if len(curves)<2:
            raise ValueError("channel shrinkage needs independent repeats at each inertia knot")
        means.append(curves.mean(axis=0))
        for held in curves:
            others = (curves.sum(axis=0)-held)/(len(curves)-1)
            direction = centered(physical[i]-others)
            residual = centered(held-others)
            cross += (direction*residual).sum(axis=0)
            energy += (direction**2).sum(axis=0)
    weight = np.clip(np.divide(cross,energy,out=np.zeros_like(cross),where=energy>0),0,1)
    discrepancy = (1-weight)*(np.stack(means)-physical[indices])
    j = np.clip(np.searchsorted(knots,INERTIAS)-1,0,len(knots)-2)
    alpha = ((INERTIAS-knots[j])/(knots[j+1]-knots[j]))[:,None,None]
    bank = physical+(1-alpha)*discrepancy[j]+alpha*discrepancy[j+1]
    return bank,weight,cross,energy
