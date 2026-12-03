# Positive Gaussian amplitude evidence

For a local Gaussian response with sufficient statistics
\(q=g^\top\Sigma^{-1}r\) and \(d=g^\top\Sigma^{-1}g\), let the amplitude
prior be \(a\sim\mathcal N(\mu,\sigma^2)\) conditioned on \(a\ge 0\).
Completing the square gives posterior variance
\[
v=(\sigma^{-2}+d)^{-1}
\]
and untruncated posterior mean
\[
m=v(q+\mu/\sigma^2).
\]
The normalized evidence ratio against the no-new-response Gaussian is
\[
\log B=-\tfrac12\log(1+\sigma^2d)
+\tfrac12\frac{\sigma^2q^2+2\mu q-\mu^2d}{1+\sigma^2d}
+\log\Phi(m/\sqrt v)-\log\Phi(\mu/\sigma).
\]
The conditional posterior MMSE amplitude is
\[
\mathbb E[a\mid r,H]=m+\sqrt v\,\frac{\phi(m/\sqrt v)}{\Phi(m/\sqrt v)}.
\]
`models/positive_gaussian.py` evaluates these expressions with `log_ndtr`,
supports NumPy broadcasting, and can cache \(d\) and inverse-signature
geometry across residuals. At \(\mu=0\), this is exactly the half-normal
prior with scale \(\sigma\). For zero variance, the implementation uses the
weak-limit point mass at \(\max(\mu,0)\). These are local Gaussian evidence
and conditional amplitude formulas, not a global event-tracker posterior.
