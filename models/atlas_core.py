"""Small, explicit Gaussian and electrical identities from the PMU atlas.

These routines are algebraic building blocks. They do not estimate an
unobserved trajectory, certify identifiability, or implement a PMU reader.
"""
from __future__ import annotations

import numpy as np


def electrical_power(emf, coupling, delta):
    """Classical electrical power ``Re{E exp(jδ) conj(K E exp(jδ))}``.

    ``coupling`` is the complex terminal coupling matrix K; rows index power
    outputs and columns index internal sources. ``emf`` is a real, nonnegative
    magnitude vector and ``delta`` is a real angle vector in radians.
    """
    e = np.asarray(emf, dtype=float)
    k = np.asarray(coupling, dtype=complex)
    d = np.asarray(delta, dtype=float)
    if e.ndim != 1 or k.shape != (e.size, e.size) or d.shape != e.shape:
        raise ValueError("expected emf and delta (n,), and coupling (n,n)")
    phasors = e * np.exp(1j * d)
    return np.real(phasors * np.conjugate(k @ phasors))


def secant_stiffness(emf, coupling, delta0, delta1):
    """Exact matrix secant S satisfying ΔPe = S @ (δ1-δ0).

    Off-diagonal terms use the midpoint angle and normalized sinc identity.
    The diagonal self-admittance contribution is angle invariant and is
    therefore absent from the secant. This identity concerns the two supplied
    endpoints only; it does not provide an unknown trajectory between them.
    """
    e = np.asarray(emf, dtype=float)
    k = np.asarray(coupling, dtype=complex)
    d0, d1 = np.asarray(delta0, dtype=float), np.asarray(delta1, dtype=float)
    n = e.size
    if e.ndim != 1 or k.shape != (n, n) or d0.shape != (n,) or d1.shape != (n,):
        raise ValueError("expected emf, delta0, delta1 (n,), coupling (n,n)")
    secant = np.zeros((n, n), dtype=float)
    for i in range(n):
        for j in range(n):
            if i == j:
                continue  # K_ii |E_i exp(jδ_i)|² is invariant in δ_i.
            theta0, theta1 = d0[i] - d0[j], d1[i] - d1[j]
            mid = 0.5 * (theta0 + theta1)
            half_change = 0.5 * (theta1 - theta0)
            # Re(conj(Kij) exp(jθ)) = Re(Kij) cos θ + Im(Kij) sin θ.
            # Its exact divided difference is derivative-at-midpoint times sinc.
            c = e[i] * e[j] * (-k[i, j].real * np.sin(mid)
                                + k[i, j].imag * np.cos(mid)) * np.sinc(half_change / np.pi)
            secant[i, i] += c
            secant[i, j] -= c
    return secant


def parity_project(operator, observations, covariance, mask=None):
    """Project observations onto the whitened parity space of a masked model.

    The selected principal covariance block must be Hermitian positive
    definite. The Boolean mask selects available coordinates before
    whitening. Returns ``(residual, projector)`` in whitened coordinates;
    arrays are oriented with the measurement dimension last, and the projector
    acts on that final dimension. Complex inputs use Hermitian inner products.
    """
    a, y, r = map(np.asarray, (operator, observations, covariance))
    if a.ndim != 2 or r.shape != (a.shape[0], a.shape[0]) or y.shape[-1] != a.shape[0]:
        raise ValueError("incompatible operator, observations, or covariance shapes")
    m = a.shape[0]
    keep = np.ones(m, dtype=bool) if mask is None else np.asarray(mask, dtype=bool)
    if keep.shape != (m,) or not np.any(keep):
        raise ValueError("mask must select at least one measurement coordinate")
    ix = np.flatnonzero(keep)
    ac, rc = a[ix], r[np.ix_(ix, ix)]
    yc = y[..., ix]
    if not np.allclose(rc, rc.conj().T, rtol=1e-10, atol=1e-12):
        raise ValueError("covariance must be Hermitian")
    # Cholesky both verifies SPD and defines R^{-1/2} via triangular solve.
    chol = np.linalg.cholesky(rc)
    aw = np.linalg.solve(chol, ac)
    yw = np.linalg.solve(chol, yc.reshape(-1, ix.size).T).T
    # Use SVD to get the actual column space and keep the parity projector
    # independent of redundant or rank-deficient columns.
    u, s, _ = np.linalg.svd(aw, full_matrices=False)
    tol = max(aw.shape) * np.finfo(float).eps * (s[0] if s.size else 0.0)
    basis = u[:, s > tol]
    p = np.eye(ix.size, dtype=complex if np.iscomplexobj(aw) else float) - basis @ basis.conj().T
    residual = (yw @ p.T).reshape(yc.shape)
    return residual, p


def marginalize_arrival(residual, noise_covariance, arrival_operator,
                        arrival_covariance, mean=None):
    """Integrate ``x_a ~ N(mean, P)`` from ``r = O x_a + ε``.

    Returns the marginal mean and covariance ``(O mean, R + O P Oᴴ)``.
    """
    y = np.asarray(residual)
    r = np.asarray(noise_covariance)
    o = np.asarray(arrival_operator)
    p = np.asarray(arrival_covariance)
    if y.ndim != 1 or o.ndim != 2 or o.shape[0] != y.size:
        raise ValueError("expected residual (m,) and arrival_operator (m,k)")
    if r.shape != (y.size, y.size) or p.shape != (o.shape[1], o.shape[1]):
        raise ValueError("incompatible covariance shapes")
    mu = np.zeros(o.shape[1], dtype=np.result_type(y, o)) if mean is None else np.asarray(mean)
    if mu.shape != (o.shape[1],):
        raise ValueError("arrival mean must have shape (k,)")
    if not np.allclose(r, r.conj().T) or not np.allclose(p, p.conj().T):
        raise ValueError("covariances must be Hermitian")
    np.linalg.cholesky(r)
    np.linalg.cholesky(p)
    return o @ mu, r + o @ p @ o.conj().T


def gaussian_logpdf(value, mean, covariance):
    """Normalized real or circular-complex Gaussian log density."""
    x, mu, cov = np.asarray(value), np.asarray(mean), np.asarray(covariance)
    if x.ndim != 1 or mu.shape != x.shape or cov.shape != (x.size, x.size):
        raise ValueError("incompatible Gaussian value, mean, or covariance")
    if not np.allclose(cov, cov.conj().T, rtol=1e-10, atol=1e-12):
        raise ValueError("covariance must be Hermitian")
    chol = np.linalg.cholesky(cov)
    z = np.linalg.solve(chol, x - mu)
    logdet = 2 * np.log(np.real(np.diag(chol))).sum()
    complex_case = np.iscomplexobj(x) or np.iscomplexobj(mu) or np.iscomplexobj(cov)
    if complex_case:
        return float(-x.size * np.log(np.pi) - logdet - np.vdot(z, z).real)
    return float(-0.5 * (x.size * np.log(2 * np.pi) + logdet + z @ z))


def gaussian_amplitude_log_evidence(residual, covariance, signature,
                                    amplitude_mean=0.0, amplitude_variance=1.0):
    """Normalized evidence after integrating a scalar Gaussian amplitude.

    Model: ``residual = signature * amplitude + noise``, with independent
    ``amplitude ~ N(amplitude_mean, amplitude_variance)``. The prior variance
    must be positive; the result includes all normalization terms.
    """
    y, r, h = np.asarray(residual), np.asarray(covariance), np.asarray(signature)
    if y.ndim != 1 or h.shape != y.shape or r.shape != (y.size, y.size):
        raise ValueError("incompatible residual, covariance, or signature")
    if np.iscomplexobj(y) or np.iscomplexobj(r) or np.iscomplexobj(h):
        raise ValueError("scalar real amplitude evidence currently expects real data")
    if not np.isfinite(amplitude_variance) or amplitude_variance <= 0:
        raise ValueError("amplitude_variance must be finite and positive")
    marginal_mean = amplitude_mean * h
    marginal_cov = r + amplitude_variance * np.outer(h, h.conj())
    return gaussian_logpdf(y, marginal_mean, marginal_cov)
