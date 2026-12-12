"""Marginal-channel metric after profiling a common rotation of electrical phase."""
import numpy as np

from models.heldout_line_torque import Reader
from models.physical_profile import CHANNEL_SCALE


class RelativeReader(Reader):
    def terms(self,k,active):
        key=(k,active.tobytes())
        if key not in self.cache:
            means=self.banks[k][:,:,active]
            cov=self.model["cov"][np.ix_(active,active)]
            W=np.linalg.inv(cov)
            # One radian of frame rotation is 180/pi degrees at a current terminal.
            rotation=(np.tile([0.,1.,0.,180/np.pi],8)/CHANNEL_SCALE)[active]
            direction=W@rotation
            energy=float(rotation@direction)
            if energy>0:
                W-=np.outer(direction,direction)/energy
            dual=means@W
            self.cache[key]=dual,np.sum(dual*means,axis=2)
        return self.cache[key]
