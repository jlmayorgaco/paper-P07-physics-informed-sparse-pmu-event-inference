"""Information filtering in moving coordinates of native ANDES secants."""
from __future__ import annotations

import numpy as np
from scipy.linalg import block_diag, solve_triangular


def moving_coordinates(differential_secants: np.ndarray, static_dim: int) -> np.ndarray:
    """Map fixed perturbation coefficients to the native moving tangent chart."""
    coordinates = []
    for sample in differential_secants:
        _, triangle = np.linalg.qr(sample, mode="reduced")
        if np.linalg.cond(triangle) > 1e6:
            raise ValueError("native perturbations do not span an invertible local chart")
        coordinates.append(block_diag(triangle, np.eye(static_dim)))
    return np.asarray(coordinates)


def filter_history(residual, signatures, coordinates, switch_reports=(), first_report=0):
    """Carry mean and precision through chart changes, then assimilate PMUs.

    The fixed native secant coefficients have an independent N(0, I) prior.
    A moving chart maps them into electromechanical displacement coordinates.
    No independent process noise is injected between charts in this model.
    """
    width = signatures.shape[-1]
    mean = np.zeros(width)
    precision = np.eye(width)
    inverse_old = np.eye(width)
    old = np.eye(width)
    weight, boundaries = 0., []
    for k, (y, design, chart) in enumerate(zip(residual, signatures, coordinates, strict=True)):
        inverse = solve_triangular(chart, np.eye(width), lower=False)
        pullback = old @ inverse
        mean_predicted = chart @ (inverse_old @ mean)
        precision_predicted = pullback.T @ precision @ pullback
        precision_predicted = .5 * (precision_predicted + precision_predicted.T)
        if k + first_report in switch_reports:
            boundaries.append(dict(report=k + first_report,
                                   covariance_trace_before=float(np.trace(np.linalg.inv(precision))),
                                   covariance_trace_after_transport=float(
                                       np.trace(np.linalg.inv(precision_predicted))),
                                   predicted_coefficient_error=float(np.linalg.norm(
                                       inverse @ mean_predicted - inverse_old @ mean))))
        design = design @ inverse
        innovation = y - design @ mean_predicted
        update = design.T @ innovation
        precision = precision_predicted + design.T @ design
        increment = np.linalg.solve(precision, update)
        mean = mean_predicted + increment
        determinant_change = (np.linalg.slogdet(precision)[1]
                              - np.linalg.slogdet(precision_predicted)[1])
        weight -= .5 * (innovation @ innovation - update @ increment + determinant_change)
        old, inverse_old = chart, inverse
    return dict(log_likelihood=float(weight), coefficients=inverse_old @ mean,
                covariance=inverse_old @ np.linalg.solve(precision, inverse_old.T),
                switches=boundaries)
