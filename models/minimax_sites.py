"""P07 switched sensitivities and a numerically certified Gaussian minimax separator."""
from copy import copy
from dataclasses import dataclass

import numpy as np
from scipy.linalg import block_diag, solve_triangular
from scipy.stats import norm

from models.fault_site_certificate import locate_drop
from models.iekf_grid import DURATION, NORMAL
from models.iekf_reader import diff

PRE, ACTIVE, EARLY, LATE = 12, DURATION[1], 15, 30
SCALE = np.tile([.0025, .003, 6., .35], 8)
TARGET_DISTANCE = 2 * norm.isf(.05)
PARAMETERS = 55
PARAM_STEP = 1.e-4


def summarize(values):
    """Linear temporal contrasts, for either a T x 32 vector or its T x 32 x p derivative."""
    baseline = values[:PRE].mean(axis=0)
    parts = np.split(values[PRE:], [ACTIVE, ACTIVE+EARLY])
    scale = SCALE if values.ndim == 2 else SCALE[:,None]
    return np.concatenate([(v.mean(axis=0)-baseline)/scale for v in parts])


def observed(report, onset=None):
    if report.ndim != 3 or report.shape[1:] != (8,5):
        raise ValueError("expected T x 8 x 5")
    if onset is None:
        onset = locate_drop(report)
    end = onset + ACTIVE + EARLY + LATE
    window = report[onset-PRE:end]
    if onset < PRE or end > len(report) or not (window[:,:,4] == 1).all():
        raise ValueError("incomplete eight-PMU phase window")
    y = window[:,:,:4].reshape(-1,32).astype(float)
    if not np.isfinite(y).all():
        raise ValueError("nonfinite PMU channel")
    return onset, summarize(diff(y,y[PRE-1]))


class PlantModes:
    """Global log-inertia, previous load magnitude, and shunt log-resistance/reactance."""
    def __init__(self, grid, bus, theta):
        self.grid = copy(grid)
        self.grid.mass = grid.mass * np.exp(.20*theta[0])
        self.normal = grid.mode(NORMAL)
        loaded = copy(grid)
        loaded.modes = {}
        loaded.load = grid.load.copy()
        loaded.load[7] *= (1.10 + .02*theta[1])/1.10
        self.load = loaded.mode((4,8,8))
        faulted = copy(grid)
        faulted.modes = {}
        faulted.y = grid.y.copy()
        impedance = .01*np.exp(.20*theta[2]) + .10j*np.exp(.20*theta[3])
        faulted.y[bus-1,bus-1] += 1/impedance - 1/(.01+.10j)
        self.fault = faulted.mode((1,bus,bus))

    def mode(self, k, context):
        if 0 <= k < ACTIVE:
            return self.fault
        if context == "bus8" and -150 <= k < -150 + DURATION[4]:
            return self.load
        return self.normal

    def clearance(self, x, before):
        g = self.grid
        swing = x-before
        swing[:g.g] -= np.average(swing[:g.g],weights=g.mass)
        active = g.electrical(x,self.fault)[1][g.gb]
        restored = g.electrical(x,self.normal)[1][g.gb]
        flux = np.zeros((len(x),g.g))
        flux[3*g.g:] = np.diag(np.log(abs(active/restored)))
        return .5*np.column_stack((swing,flux))


def trajectory(grid, bus, context, perturbation=None):
    """At zero return the signature and its full Jacobian; nonzero input replays nonlinear perturbations."""
    if context not in ("isolated","bus8"):
        raise ValueError("unknown history context")
    jacobian = perturbation is None
    theta = np.zeros(PARAMETERS) if jacobian else np.asarray(perturbation,dtype=float)
    if theta.shape != (PARAMETERS,):
        raise ValueError("expected 40 arrival, 11 clearance and four parameter coordinates")
    model = PlantModes(grid,bus,theta[51:])
    variants = []
    if jacobian:
        for unit in np.eye(4):
            variants.append((PlantModes(grid,bus,PARAM_STEP*unit),PlantModes(grid,bus,-PARAM_STEP*unit)))
    arrival = np.diag(np.repeat([.008,.0004,.05,.005],grid.g))
    x = grid.x0.copy()
    dx = np.zeros((len(x),PARAMETERS))
    values, derivatives = [], []
    for k in range(-150 if context=="bus8" else -PRE, ACTIVE+EARLY+LATE):
        if k == -PRE:
            x += arrival @ theta[:40]
            dx[:,:40] += arrival
        if k == 0:
            before = x.copy()
        if k == ACTIVE:
            basis = model.clearance(x,before)
            x += basis @ theta[40:51]
            dx[:,40:51] += basis
        mode = model.mode(k,context)
        after, A = model.grid.step(x,mode)
        if k >= -PRE:
            value, H = model.grid.measure(x,mode)
            values.append(value)
            if jacobian:
                derivatives.append(H @ dx)
        if jacobian:
            dx = A @ dx
            for j,(pos,neg) in enumerate(variants):
                if (j==1 and mode is not model.load) or (j>=2 and mode is not model.fault):
                    continue
                mp, mn = pos.mode(k,context), neg.mode(k,context)
                dx[:,51+j] += (pos.grid.step(x,mp)[0]-neg.grid.step(x,mn)[0])/(2*PARAM_STEP)
                if k >= -PRE and j != 0:
                    derivatives[-1][:,51+j] += diff(pos.grid.measure(x,mp)[0],
                                                       neg.grid.measure(x,mn)[0])/(2*PARAM_STEP)
        x = after
    values = np.asarray(values)
    center = summarize(diff(values,values[PRE-1]))
    return (center,summarize(np.stack(derivatives))) if jacobian else center


def projection(centers):
    centers = np.stack(centers)
    centered = centers-centers.mean(axis=0)
    active, recovery = np.split(centered,[32],axis=1)
    blocks = [np.linalg.svd(x,full_matrices=False)[2][:4] for x in (active,recovery)]
    return block_diag(*blocks)


def whiten(project, quiet_errors):
    scores = np.asarray(quiet_errors) @ project.T
    cov = np.cov(scores,rowvar=False)
    cov = .95*cov + .05*np.diag(np.diag(cov))
    return solve_triangular(np.linalg.cholesky(cov),project,lower=True)


def ellipsoid(center, tangent, examples):
    u,s,_ = np.linalg.svd(tangent,full_matrices=False)
    if len(s)!=len(center) or s[-1] <= s[0]*1.e-10:
        raise ArithmeticError("physical ellipsoid is rank deficient in the declared observation space")
    coords = ((np.asarray(examples)-center) @ u)/s
    scores = np.linalg.norm(coords,axis=1)
    if len(scores)!=19 or not np.isfinite(scores).all():
        raise ValueError("19 finite independent calibration scores required per site and context")
    radius = float(max(scores))
    return dict(center=center.tolist(), tangent=tangent.tolist(), axes=(u*s).tolist(),
                singular=s.tolist(), radius=radius, calibration_scores=scores.tolist(),
                centroid=np.mean(examples,axis=0).tolist())


@dataclass
class Body:
    center: np.ndarray
    shape: np.ndarray

    @classmethod
    def from_record(cls,row):
        return cls(np.array(row["center"]),row["radius"]*np.array(row["axes"]))


def separator(left, right):
    """Feasible primal witnesses give the upper distance, support functions the lower."""
    import cvxpy as cp
    delta = right.center-left.center
    scale = max(1.,np.linalg.norm(delta),np.linalg.norm(left.shape,2),np.linalg.norm(right.shape,2))
    u = cp.Variable(left.shape.shape[1])
    v = cp.Variable(right.shape.shape[1])
    separation = cp.Variable(len(delta))
    equality = separation == delta/scale+(right.shape/scale)@v-(left.shape/scale)@u
    problem = cp.Problem(cp.Minimize(cp.norm(separation)),[cp.norm(u)<=1,cp.norm(v)<=1,equality])
    problem.solve(solver="CLARABEL",tol_gap_abs=1.e-11,tol_gap_rel=1.e-10,tol_feas=1.e-11,max_iter=400)
    if u.value is None or v.value is None or equality.dual_value is None:
        raise ArithmeticError("missing closest-point witnesses")
    a = u.value/max(1.,np.linalg.norm(u.value))
    b = v.value/max(1.,np.linalg.norm(v.value))
    diff_centers = delta+right.shape@b-left.shape@a
    upper = float(np.linalg.norm(diff_centers))
    candidates = [delta, diff_centers, -equality.dual_value, equality.dual_value]
    # Floats: reserve an outward numerical margin based on the size of the operands.
    pad = 1.e-10*scale
    best_gap, normal, threshold = -np.inf, np.zeros_like(delta), 0.
    for direction in candidates:
        length = np.linalg.norm(direction)
        if length <= 1.e-15:
            continue
        n = direction/length
        hi = n@left.center + np.linalg.norm(left.shape.T@n)
        lo = n@right.center - np.linalg.norm(right.shape.T@n)
        if lo-hi > best_gap:
            best_gap, normal, threshold = lo-hi,n,(lo+hi)/2
    lower, upper = max(0.,best_gap-pad), upper+pad
    if lower>upper or not np.isfinite(upper):
        raise ArithmeticError("inconsistent distance certificate")
    return dict(lower=lower,upper=upper,normal=normal.tolist(),threshold=float(threshold),
                left_witness=a.tolist(),right_witness=b.tolist(),risk_upper=float(norm.sf(lower/2)),
                action="single" if lower>=TARGET_DISTANCE else "set",
                unresolved=bool(lower<TARGET_DISTANCE<=upper))


def decision(model, pair, feature):
    left,right = pair
    key = f"{left}-{right}"
    geometry = model["pairs"][key]
    if feature is None:
        return dict(pair=list(pair),sites=list(pair),status="incomplete observations")
    t = float(np.asarray(geometry["normal"])@feature-geometry["threshold"])
    forced = left if t<=0 else right
    baselines = {}
    for name in ("center","centroid"):
        baselines[name] = min(pair,key=lambda b:np.linalg.norm(feature-model["sites"][str(b)][name]))
    return dict(pair=list(pair),sites=[forced] if geometry["action"]=="single" else list(pair),
                forced=forced,margin=t,baseline=baselines)
