"""Augment the P07 nonlinear grid with four graph-mode OU torque coordinates."""
from dataclasses import replace

import numpy as np
from scipy.linalg import block_diag

from models.iekf_grid import DT
from models.iekf_reader import Reader
from models.stochastic_evidence import generator_basis,TAU,SIGMA


class RecoveryGrid:
    def __init__(self,physical):
        self.physical=physical
        self.basis=generator_basis(physical)
        self.x0=np.r_[physical.x0,np.zeros(4)]
        self.eye=np.eye(44)
        self.decay=np.exp(-DT/TAU)
        self.noise=SIGMA**2*(1-self.decay**2)*np.eye(4)
        self.stationary=SIGMA**2*np.eye(4)

    def __getattr__(self,name):
        return getattr(self.physical,name)

    def measure(self,state,mode):
        value,jac=self.physical.measure(state[:40],mode)
        return value,np.pad(jac,((0,0),(0,4)))

    def step(self,state,mode):
        x,eta=state[:40],state[40:]
        first=replace(mode,torque=mode.torque+self.basis@eta)
        f,j=self.physical.flow(x,first)
        middle=replace(mode,torque=mode.torque+self.basis@(np.sqrt(self.decay)*eta))
        fm,jm=self.physical.flow(x+.5*DT*f,middle)
        result=np.r_[x+DT*fm,self.decay*eta]
        response=np.zeros((40,4))
        response[10:20]=self.basis/self.mass[:,None]
        jac=np.zeros((44,44))
        jac[:40,:40]=np.eye(40)+DT*jm@(np.eye(40)+.5*DT*j)
        jac[:40,40:]=DT*(np.sqrt(self.decay)*response+.5*DT*jm@response)
        jac[40:,40:]=self.decay*np.eye(4)
        return result,jac


class RecoveryReader(Reader):
    def __init__(self,grid):
        super().__init__(grid)
        self.q=block_diag(self.q,grid.noise)
        self.p0=block_diag(self.p0,grid.stationary)

    def advance(self,state,y,mask,sd,mode,scale):
        x,p,score=self.update(*state,y,mask,sd,mode)
        after,f=self.grid.step(x,mode)
        q=self.q.copy()
        q[:40,:40]*=scale**2
        return (after,f@p@f.T+q),score
