"""P07 PQ-load tangent expressed relative to the current center-of-inertia angle."""
import numpy as np

from models.iekf_grid import Grid


class CorotatingGrid(Grid):
    def electrical(self, x, mode):
        weights = self.mass / self.mass.sum()
        angle = weights @ (x[:self.g] - self.x0[:self.g])
        frame = np.exp(1j * angle)
        relative = x.copy()
        relative[:self.g] -= angle
        e_local, v_local, derivative = super().electrical(relative, mode)
        # Differentiating the coordinate frame contributes both terms to the angle block.
        angle_part = derivative[:, :self.g]
        frame_derivative = 1j * v_local - angle_part.sum(axis=1)
        angle_part += np.outer(frame_derivative, weights)
        return frame * e_local, frame * v_local, frame * derivative
