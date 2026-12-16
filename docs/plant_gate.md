# How much mismatch can a fixed pulse test tolerate?

The answer below concerns one candidate and one pair of windows. It is separate from the bound on a tie between two named generators in the paper. A threshold failure and an ambiguous location can produce the same missed diagnosis.

## The signed transition

Let $x$ be the current-angle increments after selecting live channels and solving the Cholesky system for their recovery covariance. Take a unit vector $u$ in the corresponding physical direction. At removal reverse its sign. With $n$ observed coordinates write

$$
 z=u^\top x,\qquad r=\|(I-uu^\top)x\|,\qquad
 b=\gamma/\sqrt{n-1}.
$$

The scaled threshold for either transition is equivalent to the intersection of a half-space and a circular cone,

$$
 \frac{z}{\max(1,r/\sqrt{n-1})}>\gamma
 \quad\Longleftrightarrow\quad
 z>\gamma,\quad z>br .
$$

For a strictly passing observation the largest guaranteed Euclidean perturbation radius, understood as an open ball, is

$$
 \rho(x,u)=\min\left\{z-\gamma,\frac{z-br}{\sqrt{1+b^2}}\right\}.
$$

A tie or a failing observation gets radius zero. Equality is handled conservatively here. The implementation uses a threshold including ties and a peak tie-breaker for the full scan.

## Derivation

A displacement parallel to $u$ reaches the first boundary with norm $z-\gamma$. For the second boundary, take a new axial coordinate $z'$ and orthogonal length $r'$. For fixed $r'$ the nearest perpendicular vector has the same direction as the original one by Cauchy–Schwarz. If $r=0$ any perpendicular direction is valid. The constrained squared distance therefore reduces to the quadratic

$$
 f(r')=(z-br')^2+(r-r')^2.
$$

Setting its derivative $2[(1+b^2)r'-r-bz]$ to zero gives $r'=(r+bz)/(1+b^2)\geq 0$. The second derivative $2(1+b^2)$ is positive. Substitution gives $f(r')=(z-br)^2/(1+b^2)$. A failure occurs if either constraint fails, so the smaller distance is the required radius. [Numerical tests](../tests/test_plant_shift.py) check both surfaces and the attaining displacements.

## The paired audit

[The diagnostic](../cli/plant_audit.py) runs after prediction and uses the scheduled generator, start and removal. Each window stacks 25 reports, so pulses lasting 25–64 reports have nonoverlapping windows. For each scheduled torque event, including mixed events, compute a separate radius for onset and removal on the nominal record. On its matched replica, compute the norm of each change using the **same** mask and whitening. The gate is certified for this realized change if both perturbation norms are strictly below their respective nominal radii.

This is an a posteriori test of a sufficient condition. An uncertified event can retain its score. A certified pair can still be lost through the switching veto, competition with another proposal, peak suppression or final location ranking. It cannot license a confidence claim for a single bus or provide a prospective plant error budget. Calibration, search and decisions are unchanged. The diagnostic is reported for all prespecified shifts in [gate.json](../reproducibility/plant_shift/gate.json).

For the three isolated conditions compare each with its own matched subset of eight nominal blocks. For the combined intervention compare all 24. The schedule label is used only to evaluate a fixed physical candidate after the predictions are sealed.
