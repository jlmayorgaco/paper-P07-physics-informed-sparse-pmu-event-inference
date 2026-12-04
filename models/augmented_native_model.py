"""Native DAE torque and constant-power-load input operators.

Loads change both algebraic PMU output and subsequent machine motion. Their
operators are obtained from the same constrained DAE sensitivity as torque;
they are not fitted source labels. Units are 0.1 of the corresponding PQ base
demand per unit scalar amplitude, with P and Q scaled together.
"""
from __future__ import annotations

from contextlib import contextmanager
import numpy as np
from scipy.linalg import expm, lu_solve

from models.native_state_model import NativeStateModel


class AugmentedNativeModel(NativeStateModel):
    load_unit = .1
    _TDS_CHECKPOINT_FIELDS = (
        "niter", "mis", "mis_inc", "last_converged", "h",
        "_last_switch_t", "chatter", "custom_event",
    )
    _DISCRETE_SCALAR_STATE = frozenset({
        "_eval", "cache", "direction", "equal", "interval", "lower_denom",
        "mask_lower", "mask_upper", "mode", "n_select", "nql", "nqu",
        "offset", "rate_lower_cond", "rate_no_lower", "rate_no_upper",
        "rate_upper_cond", "rewind", "t_enable", "t_last", "upper_denom",
    })

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.load_sites = tuple(f"BUS{int(b)}" for b in self.system.PQ.bus.v)
        if len(set(self.load_sites)) != len(self.load_sites):
            raise ValueError("load source needs a distinct PQ device identifier on duplicate buses")
        self.load_buses = tuple(int(b) for b in self.system.PQ.bus.v)
        self._current_readout = {}
        self._discrete_checkpoint_plan = self._build_discrete_checkpoint_plan()

    def load_amplitudes(self):
        return (np.asarray(self.system.PQ.Ppf.v)/self._p0-1)/self.load_unit

    def apply_electrical(self, code, site, active=True, amplitude=0.):
        super().apply_electrical(code, site, active=active, amplitude=amplitude)
        if int(code) == 2:
            # ANDES 2 uses effective status ``ue`` in the residual equations.
            # Writing ``u.v`` alone changes the diagnostic flag and leaves the
            # physical branch in service. Use the public propagation API.
            for idx, status in zip(self.system.Line.idx.v, self.system.Line.u.v, strict=True):
                self.system.Line.set_status(idx, float(status))
            self._refresh_connectivity()

    def _refresh_connectivity(self):
        # The producer's TDS.run calls do_switch(), which also refreshes island
        # metadata. Manual itm_step() does not. Those flags change ANDES's
        # residual/Jacobian treatment of isolated buses, not just a plot label.
        if int(self.system.TDS.config.check_conn) == 1:
            self.system.conn.check_connectivity(info=False)

    @staticmethod
    def _clone_checkpoint_value(value):
        """Copy small mutable state while excluding model/Var/service objects."""
        if isinstance(value, np.ndarray):
            if value.dtype.kind == "O":
                return None
            return value.copy()
        if isinstance(value, np.generic):
            return value.item()
        if value is None or isinstance(value, (bool, int, float, complex, str, bytes)):
            return value
        if isinstance(value, list):
            items = [AugmentedNativeModel._clone_checkpoint_value(item) for item in value]
            if any(item is None and original is not None
                   for item, original in zip(items, value, strict=True)):
                return None
            return items
        if isinstance(value, tuple):
            items = [AugmentedNativeModel._clone_checkpoint_value(item) for item in value]
            if any(item is None and original is not None
                   for item, original in zip(items, value, strict=True)):
                return None
            return tuple(items)
        if isinstance(value, dict):
            items = {}
            for key, item in value.items():
                ck = AugmentedNativeModel._clone_checkpoint_value(key)
                cv = AugmentedNativeModel._clone_checkpoint_value(item)
                if ck is None or (cv is None and item is not None):
                    return None
                items[ck] = cv
            return items
        return None

    @staticmethod
    def _restore_checkpoint_value(current, saved):
        """Restore arrays/containers in place where that preserves live references."""
        if isinstance(current, np.ndarray) and isinstance(saved, np.ndarray):
            if current.shape == saved.shape and current.dtype == saved.dtype:
                current[...] = saved
                return current
            return saved.copy()
        if isinstance(current, list) and isinstance(saved, list):
            restored = [
                AugmentedNativeModel._restore_checkpoint_value(c, v)
                if i < len(current) else AugmentedNativeModel._clone_checkpoint_value(v)
                for i, (v, c) in enumerate(zip(saved, current))
            ]
            if len(saved) > len(current):
                restored.extend(AugmentedNativeModel._clone_checkpoint_value(v)
                                for v in saved[len(current):])
            current[:] = restored
            return current
        if isinstance(current, dict) and isinstance(saved, dict):
            restored = {}
            for key, value in saved.items():
                restored[key] = AugmentedNativeModel._restore_checkpoint_value(
                    current.get(key), value)
            current.clear()
            current.update(restored)
            return current
        if isinstance(current, tuple) and isinstance(saved, tuple):
            return tuple(
                AugmentedNativeModel._restore_checkpoint_value(
                    current[i] if i < len(current) else None, value)
                for i, value in enumerate(saved)
            )
        return AugmentedNativeModel._clone_checkpoint_value(saved)

    def _snapshot_runtime_state(self):
        discrete = [
            (model_name, discrete_name,
             {name: self._clone_checkpoint_value(getattr(item, name))
              for name in names})
            for model_name, discrete_name, item, names in self._discrete_checkpoint_plan
        ]

        tds = self.system.TDS
        tds_values = {
            name: self._clone_checkpoint_value(getattr(tds, name))
            for name in self._TDS_CHECKPOINT_FIELDS
            if hasattr(tds, name)
        }
        return {"discrete": discrete, "tds": tds_values}

    def _restore_runtime_state(self, state):
        rows = state.get("discrete", ())
        if len(rows) != len(self._discrete_checkpoint_plan):
            raise ValueError("snapshot discrete-state layout differs from this native model")
        for plan, row in zip(self._discrete_checkpoint_plan, rows, strict=True):
            model_name, discrete_name, item, _ = plan
            if row[0] != model_name or row[1] != discrete_name:
                raise ValueError("snapshot discrete-state ordering differs from this native model")
            values = row[2]
            for name, saved in values.items():
                current = vars(item).get(name)
                restored = self._restore_checkpoint_value(current, saved)
                setattr(item, name, restored)

        tds = self.system.TDS
        for name, saved in state.get("tds", {}).items():
            current = getattr(tds, name, None)
            setattr(tds, name, self._restore_checkpoint_value(current, saved))

    def _build_discrete_checkpoint_plan(self):
        """Precompute mutable discrete fields; model topology is fixed after setup."""
        plan = []
        for model_name, model in self.system.models.items():
            for discrete_name, item in model.discrete.items():
                names = tuple(
                    name for name, value in vars(item).items()
                    if ((isinstance(value, np.ndarray) and value.dtype.kind != "O")
                        or name == "x_set"
                        or name == "_v_unconstrained"
                        or (name in self._DISCRETE_SCALAR_STATE
                            and (value is None or isinstance(value, (bool, int, float,
                                                                      complex, str, bytes,
                                                                      np.generic)))))
                )
                plan.append((model_name, discrete_name, item, names))
        return tuple(plan)

    def snapshot(self):
        snapshot = super().snapshot()
        snapshot["augmented_runtime_state"] = self._snapshot_runtime_state()
        return snapshot

    def restore(self, snapshot):
        # Make topology/effective status consistent BEFORE the parent's final
        # residual evaluation; that evaluation also updates native limiters.
        status_values = np.asarray(snapshot['line_u'], float)
        if status_values.shape != self.system.Line.u.v.shape:
            raise ValueError('snapshot line status has incompatible shape')
        for idx, status in zip(self.system.Line.idx.v, status_values, strict=True):
            self.system.Line.set_status(idx, float(status))
        self._refresh_connectivity()
        runtime_state = snapshot.get("augmented_runtime_state")
        if runtime_state is not None:
            # Set limiter memory and iteration context before the parent's
            # residual evaluation, which reevaluates discretes and may clamp x.
            self._restore_runtime_state(runtime_state)
        super().restore(snapshot)

    def _measurement_raw(self):
        out, mask, voltage, current = super()._measurement_raw()
        # The authenticated producer reports I=0 and relative phase=0 for
        # an open monitored branch, then adds measurement noise. Those are
        # recorded coordinates, not missing PMU data. Every hypothesis must
        # score the same received fields; deleting them only under an opening
        # would compare densities on different observation spaces.
        for j, line in enumerate(self._terminal_lines):
            closed = self._current_readout.get(line, bool(self.system.Line.u.v[line]))
            if not closed:
                out[4*j+2] = -abs(self._base_i[j])
                out[4*j+3] = 0.
            elif not int(self.system.Line.u.v[line]):
                # The archived producer restores its terminal-current readout
                # at the tagged report, before the timed topology action.
                cur, base = current[j], self._base_i[j]
                out[4*j+2] = abs(cur)-abs(base)
                out[4*j+3] = np.rad2deg(np.angle(cur/base)) if abs(cur*base) > 1e-24 else 0.
        mask[:] = True
        return out, mask, voltage, current

    @contextmanager
    def current_readout(self, site, *, closed):
        """Select the producer's tagged terminal readout without switching the DAE.

        In the pinned data generator the V trajectory is sampled before a
        coincident timed switch; monitored I is explicitly zeroed on the
        tagged half-open report interval. This context describes that archived
        reporting convention, not asynchronous sampling of a certified PMU.
        """
        ids = np.asarray(self.system.Line.idx.v).astype(str)
        found = np.flatnonzero(ids == str(site))
        if not len(found) and str(site).startswith('LINE'):
            a, b = map(int, str(site)[4:].split('-'))
            found = [j for j, (u, v) in enumerate(zip(self.system.Line.bus1.v,
                                                      self.system.Line.bus2.v))
                     if {int(u), int(v)} == {a, b}]
        if len(found) != 1:
            raise ValueError(f'current readout needs one unambiguous branch: {site}')
        previous = self._current_readout.copy()
        self._current_readout[int(found[0])] = bool(closed)
        try:
            yield
        finally:
            self._current_readout = previous

    def _measurement_y_jacobian(self):
        # The parent uses u solely to choose current-output rows here; its
        # electrical residuals use ue and are not evaluated in this context.
        status = self.system.Line.u.v.copy()
        try:
            for line, closed in getattr(self, '_current_readout', {}).items():
                self.system.Line.u.v[line] = float(closed)
            return super()._measurement_y_jacobian()
        finally:
            self.system.Line.u.v[:] = status

    def set_load_amplitudes(self, amplitudes):
        a = np.asarray(amplitudes, float)
        if a.shape != self._p0.shape or not np.isfinite(a).all() or np.any(1+self.load_unit*a <= 0):
            raise ValueError("load amplitudes must preserve finite positive base demand")
        p, q = self._p0*(1+self.load_unit*a), self._q0*(1+self.load_unit*a)
        s = self.system
        if np.array_equal(p, s.PQ.Ppf.v) and np.array_equal(q, s.PQ.Qpf.v):
            return
        s.PQ.Ppf.v[:] = p
        s.PQ.Qpf.v[:] = q
        self._last_linearization = None
        self._project_constraints()
        s.TDS.custom_event = True

    def set_physical_inputs(self, torque, loads, *, project=True):
        t, a = np.asarray(torque, float), np.asarray(loads, float)
        if t.shape != self._torque.shape or a.shape != self._p0.shape:
            raise ValueError("physical input dimensions do not match the native network")
        if not np.isfinite(t).all() or not np.isfinite(a).all() or np.any(1+self.load_unit*a <= 0):
            raise ValueError("invalid physical inputs")
        p, q = self._p0*(1+self.load_unit*a), self._q0*(1+self.load_unit*a)
        s = self.system
        if np.array_equal(t, self._torque) and np.array_equal(p, s.PQ.Ppf.v) and np.array_equal(q, s.PQ.Qpf.v):
            return
        self._torque[:] = t
        s.PQ.Ppf.v[:], s.PQ.Qpf.v[:] = p, q
        self._last_linearization = None
        if project:
            self._project_constraints()
        s.TDS.custom_event = True

    def load_residual_operator(self):
        """Partial global residual derivative, holding native state fixed."""
        s, m = self.system, self.system.dae.m
        operator = np.zeros((m, s.PQ.n))
        for j, (p_row, q_row) in enumerate(zip(s.PQ.a.a, s.PQ.v.a, strict=True)):
            operator[int(p_row), j] += self.load_unit*self._p0[j]*s.PQ.u.v[j]
            operator[int(q_row), j] += self.load_unit*self._q0[j]*s.PQ.u.v[j]
        return operator

    def _load_sensitivity(self, lin, *, flow):
        dae = self.system.dae
        (_, _, Gx, Gz), _, zero, _ = self._folded_jacobians()
        C, _, lu, piv = self._projection_tangent(Gx, Gz)
        residual = np.vstack((self.load_residual_operator(),
                              np.zeros((len(zero), self.system.PQ.n))))
        solution = lu_solve((lu, piv), -residual, check_finite=False)
        dependent, active = self._dependent, self._aug_active_cols
        xpart = np.zeros((self._ndiff, self.system.PQ.n))
        xpart[dependent] = solution[:len(dependent)]
        zpart = np.zeros((Gz.shape[1], self.system.PQ.n))
        zpart[active] = solution[len(dependent):]
        error = float(np.max(np.abs(Gx@xpart+Gz@zpart+residual)))
        if error > 2e-7:
            raise RuntimeError(f"load algebraic sensitivity is inconsistent ({error:g})")
        output = self._measurement_y_jacobian() @ zpart[:dae.m]
        lin["D_load"] = output
        lin["load_sites"] = self.load_sites
        lin["load_buses"] = self.load_buses
        lin["load_unit"] = self.load_unit
        if flow:
            fx, fy, _, _ = self._dense_jacobian_cache
            nz = self._nonzero_x
            invmass = 1/np.asarray(dae.Tf)[nz]
            Mx = fx[np.ix_(nz, nz)]
            Mz = np.column_stack((fy[nz], fx[np.ix_(nz, zero)]))
            gauge = invmass[:, None]*(Mz@self._gauge_basis)
            K = C@gauge
            particular = invmass[:, None]*(Mx@xpart+Mz@zpart)
            closed = particular-gauge@np.linalg.solve(K, C@particular)
            B = closed[self._free]
            n, count = len(self._free), B.shape[1]
            aug = np.zeros((n+count, n+count))
            aug[:n, :n] = lin["A"]
            aug[:n, n:] = B
            discrete = expm(aug*lin["h"])
            lin["B_load"] = B
            lin["Gamma_load"] = discrete[:n, n:]
        return lin

    def linearize(self, dt=None):
        # The load and torque operators use exactly the same local constraint
        # factorization. Reuse it inside this call only; a state/mode change
        # must never reuse a projection from a preceding linearization.
        self._capture_local_factorization = True
        self._reuse_local_factorization = False
        try:
            result = super().linearize(dt)
            self._reuse_local_factorization = True
            result = self._load_sensitivity(result, flow=True)
            self._last_linearization = result
            return result
        finally:
            self._capture_local_factorization = False
            self._reuse_local_factorization = False
            self._local_folded = self._local_projection = None

    def _folded_jacobians(self):
        if getattr(self, '_reuse_local_factorization', False):
            return self._local_folded
        result = super()._folded_jacobians()
        if getattr(self, '_capture_local_factorization', False):
            self._local_folded = result
        return result

    def _projection_tangent(self, Gx, Gz):
        if getattr(self, '_reuse_local_factorization', False):
            return self._local_projection
        result = super()._projection_tangent(Gx, Gz)
        if getattr(self, '_capture_local_factorization', False):
            self._local_projection = result
        return result

    def observation_model(self):
        # The base observation tangent and the instantaneous load-output
        # sensitivity use the same local DAE Jacobians and projection LU.
        self._capture_local_factorization = True
        self._reuse_local_factorization = False
        try:
            result = super().observation_model()
            self._reuse_local_factorization = True
            result = self._load_sensitivity(result, flow=False)
            self._last_linearization = result
            return result
        finally:
            self._capture_local_factorization = False
            self._reuse_local_factorization = False
            self._local_folded = self._local_projection = None
