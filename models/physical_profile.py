"""Bounded iterated physical profiling with Schur elimination of arrival/clearance states."""
import numpy as np
from scipy.linalg import solve

from models.iekf_reader import diff
from models.minimax_sites import PlantModes

CHANNEL_SCALE = np.tile([.0025,.003,6.,.35],8)
ARRIVAL_SCALE = np.repeat([.008,.0004,.05,.005],10)
PARAMETERS = 52


def summarize(values, duration):
    centered = values-values[:12].mean(axis=0)
    active = np.array_split(centered[12:12+duration],3)
    recovery = np.split(centered[12+duration:],6)
    return np.concatenate([part.mean(axis=0) for part in (*active,*recovery)])


def observed(report,start,end):
    window = report[start-12:end+60]
    if start<12 or end<=start or len(window)!=12+end-start+60 or not (window[:,:,4]==1).all():
        raise ValueError("incomplete physical profile window")
    values = window[:,:,:4].reshape(-1,32).astype(float)
    return summarize(diff(values,values[11])/CHANNEL_SCALE,end-start)


def schur_step(jacobian,residual,parameters):
    weight = 1/np.maximum(1.,abs(residual))
    precision = np.r_[np.full(2,.25),np.ones(50)]
    h = jacobian.T@(weight[:,None]*jacobian)+np.diag(precision)
    gradient = jacobian.T@(weight*residual)+precision*parameters
    hn = h[2:,2:]
    cross = solve(hn,h[2:,:2],assume_a="pos")
    gn = solve(hn,gradient[2:],assume_a="pos")
    information = h[:2,:2]-h[:2,2:]@cross
    event = solve(information,-gradient[:2]+h[:2,2:]@gn,assume_a="pos")
    # Apply bounds to the event before conditionally solving for the nuisance increment.
    event = np.clip(parameters[:2]+event,np.log(.4),np.log(2.5))-parameters[:2]
    nuisance = -gn-cross@event
    return np.r_[event,nuisance],information,h,gradient


class PhysicalProfile:
    def __init__(self,grid,bank):
        self.grid = grid
        self.correction = bank["joint"]-bank["physics"]
        self.phase_scale = np.r_[np.full(96,np.sqrt(96)),np.full(192,np.sqrt(192))]

    def discrepancy(self,bus,logs,duration):
        scale = np.clip(np.exp(logs.mean()),.5,2.)
        x = np.log([.5,1.,2.])
        values = self.correction[bus-1].reshape(3,3,288)
        duration_curves = np.array([np.array([np.interp(duration,[9,15,24],row[:,j])
                                            for j in range(288)]) for row in values])
        return np.array([np.interp(np.log(scale),x,duration_curves[:,j]) for j in range(288)])

    def trajectory(self,bus,duration,parameters,jacobian=True):
        grid = self.grid
        modes = PlantModes(grid,bus,np.r_[0.,0.,parameters[:2]/.2])
        state = grid.x0+ARRIVAL_SCALE*parameters[2:42]
        sensitivity = np.zeros((40,50))
        sensitivity[:,:40] = np.diag(ARRIVAL_SCALE)
        values, derivatives = [],[]
        for k in range(12+duration+60):
            if k==12+duration:
                state[30:40] += .03*parameters[42:]
                sensitivity[30:40,40:] += .03*np.eye(10)
            mode = modes.fault if 12<=k<12+duration else modes.normal
            value, measurement = grid.measure(state,mode)
            values.append(value)
            if jacobian:
                derivatives.append((measurement@sensitivity)/CHANNEL_SCALE[:,None])
            state, transition = grid.step(state,mode)
            if jacobian:
                sensitivity = transition@sensitivity
        value = summarize(diff(np.array(values),values[11])/CHANNEL_SCALE,duration)
        value += self.discrepancy(bus,parameters[:2],duration)
        return value,(summarize(np.array(derivatives),duration) if jacobian else None)

    @staticmethod
    def objective(residual,parameters):
        magnitude = abs(residual)
        huber = np.where(magnitude<=1.,.5*residual**2,magnitude-.5)
        return float(huber.sum()+.125*(parameters[:2]@parameters[:2])+.5*(parameters[2:]@parameters[2:]))

    def fit_site(self,z,bus,duration):
        parameters = np.zeros(PARAMETERS)
        accepted = 0
        costs = []
        info = np.eye(2)
        for iteration in range(2):
            prediction,nuisance = self.trajectory(bus,duration,parameters)
            residual = (prediction-z)/self.phase_scale
            event = []
            for axis in range(2):
                offset = np.zeros(PARAMETERS)
                offset[axis] = 1e-3
                pos = self.trajectory(bus,duration,parameters+offset,False)[0]
                neg = self.trajectory(bus,duration,parameters-offset,False)[0]
                event.append((pos-neg)/.002)
            jacobian = np.column_stack((*event,nuisance))/self.phase_scale[:,None]
            step,info,_,_ = schur_step(jacobian,residual,parameters)
            cost = self.objective(residual,parameters)
            costs.append(cost)
            for alpha in (1.,.25):
                proposal = parameters+alpha*step
                fitted = self.trajectory(bus,duration,proposal,False)[0]
                trial = self.objective((fitted-z)/self.phase_scale,proposal)
                if np.isfinite(trial) and trial<cost:
                    parameters = proposal
                    accepted += 1
                    break
        final = self.trajectory(bus,duration,parameters,False)[0]
        cost = self.objective((final-z)/self.phase_scale,parameters)
        costs.append(cost)
        if not np.isfinite(cost):
            raise ArithmeticError("nonfinite physical objective")
        return dict(cost=cost,parameters=parameters.tolist(),accepted=accepted,
                    costs=costs,local_information_eigenvalues=np.linalg.eigvalsh(info).tolist())
