"""P07 AC initialization, graph stamps, reduced swing model and PMU Jacobians."""
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
from scipy.linalg import solve
from scipy.optimize import root


PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
DT = 1 / 30
DURATION = {1: 15, 2: 24, 3: 30, 4: 30, 7: 36}
NORMAL = (0, 0, 0)


def rectangular(a):
    return np.block([[a.real, -a.imag], [a.imag, a.real]])


@dataclass
class Mode:
    transfer: np.ndarray
    offset: np.ndarray
    terminal: np.ndarray
    torque: np.ndarray
    bias: np.ndarray


class Grid:
    def __init__(self, path):
        case = json.loads(Path(path).read_text())
        buses, machines = case["Bus"], case["GENROU"]
        self.n, self.g = len(buses), len(machines)
        assert [b["idx"] for b in buses] == list(range(1, self.n + 1))
        assert tuple(int(p["pmu_bus"]) for p in case["pmu"]) == PMUS
        self.gb = np.array([m["bus"] - 1 for m in machines])
        self.pb = np.array(PMUS) - 1
        machine_scale = np.array([m["Sn"] / 100 for m in machines])
        self.mass = machine_scale * [m["M"] for m in machines]
        self.damp = machine_scale * [m["D"] for m in machines]
        governors = {r["syn"]: r for r in case["TGOV1N"]}
        self.droop = machine_scale / [governors[m["idx"]]["R"] for m in machines]
        self.tg = np.array([governors[m["idx"]]["T3"] for m in machines])
        # Report-interval mean of a first-order subtransient-to-transient reactance.
        reactance = [m["xd1"] + (m["xd2"]-m["xd1"])*(-np.expm1(-DT/m["Td20"]))*m["Td20"]/DT
                     for m in machines]
        self.z = (np.array([m["ra"] for m in machines]) + 1j*np.array(reactance)) / machine_scale
        self.y = np.zeros((self.n, self.n), complex)
        self.stamps = {}
        for line in case["Line"]:
            i, j = line["bus1"] - 1, line["bus2"] - 1
            assert line["Sn"] == 100
            a = line["tap"] * np.exp(1j * line["phi"])
            series = 1 / complex(line["r"], line["x"])
            sh = complex(line["g"], line["b"]) / 2
            stamp = np.array([[(series + sh + complex(line["g1"], line["b1"])) / abs(a)**2,
                               -series / a.conjugate()], [-series / a,
                               series + sh + complex(line["g2"], line["b2"])]])
            key = tuple(sorted((i + 1, j + 1)))
            if key in self.stamps:
                raise ValueError("parallel branches require circuit identifiers")
            self.stamps[key] = ([i, j], stamp)
            self.y[np.ix_([i, j], [i, j])] += stamp
        for sh in case["Shunt"]:
            self.y[sh["bus"] - 1, sh["bus"] - 1] += sh["Sn"] / 100 * complex(sh["g"], sh["b"])
        self.load = np.zeros(self.n, complex)
        for row in case["PQ"]:
            self.load[row["bus"] - 1] += complex(row["p0"], row["q0"])
        self.v0 = self.power_flow(case)
        sg = (self.v0 * (self.y @ self.v0).conj() + self.load)[self.gb]
        i0 = (sg / self.v0[self.gb]).conj()
        self.e0 = self.v0[self.gb] + self.z * i0
        self.pe0 = (self.e0 * i0.conj()).real
        self.inc = np.eye(self.n)[:, self.gb] / self.z
        self.terminal = np.zeros((8, self.n), complex)
        self.meter_line = []
        for k, p in enumerate(case["pmu"]):
            key = tuple(sorted((int(p["src"]), int(p["dst"]))))
            ends, stamp = self.stamps[key]
            ix = int(p["terminal"]) - 1
            factor = 1e5 / (np.sqrt(3) * buses[ix]["Vn"])
            self.terminal[k, ends] = (stamp[ends.index(ix)] * factor * p["gain"]
                                       * p["polarity"] * np.exp(1j * np.deg2rad(p["bias_deg"])))
            self.meter_line.append(key)
        self.i0 = self.terminal @ self.v0
        self.center = np.array(case["ampere_offset"])
        self.modes = {}
        self.x0 = np.r_[np.angle(self.e0), np.zeros(3 * self.g)]
        self.eye = np.eye(4 * self.g)

    def power_flow(self, case):
        slack = case["Slack"][0]
        free = np.arange(self.n) != slack["bus"] - 1
        pq = ~np.isin(np.arange(self.n), self.gb)
        mag = np.array([b["v0"] for b in case["Bus"]])
        angle = np.array([b["a0"] for b in case["Bus"]])
        power = -self.load.copy()
        for row in case["PV"]:
            power[row["bus"] - 1] += row["p0"]
            mag[row["bus"] - 1] = row["v0"]
        mag[~free], angle[~free] = slack["v0"], slack["a0"]

        def unpack(value):
            a, v = angle.copy(), mag.copy()
            a[free], v[pq] = value[:free.sum()], value[free.sum():]
            return v * np.exp(1j * a)

        def mismatch(value):
            v = unpack(value)
            ds = v * (self.y @ v).conj() - power
            return np.r_[ds.real[free], ds.imag[pq]]

        sol = root(mismatch, np.r_[angle[free], mag[pq]], tol=1e-11)
        self.pf_error = float(np.max(np.abs(mismatch(sol.x))))
        if not sol.success or self.pf_error > 1e-8:
            raise ArithmeticError("AC power-flow initialization failed")
        return unpack(sol.x)

    def catalogue(self):
        return ([(1, i, i) for i in range(1, self.n + 1)]
                + [(2, i, j) for i, j in sorted(self.stamps)]
                + [(3, int(b+1), int(b+1)) for b in self.gb]
                + [(4, int(b+1), int(b+1)) for b in np.flatnonzero(self.load)]
                + [(7, b, b) for b in PMUS])

    def mode(self, key):
        if key in self.modes:
            return self.modes[key]
        code, i, j = key
        y, term, load = self.y.copy(), self.terminal.copy(), self.load.copy()
        torque, bias = np.zeros(self.g), np.zeros((8, 4))
        if code == 1:
            y[i-1, i-1] += 1 / (.01 + .10j)
        elif code == 2:
            ends, stamp = self.stamps[i, j]
            y[np.ix_(ends, ends)] -= stamp
            for k, meter in enumerate(self.meter_line):
                if meter == (i, j):
                    term[k] = 0
        elif code == 3:
            torque[self.gb == i - 1] = .10
        elif code == 4:
            load[i-1] *= 1.10
        elif code == 7:
            bias[PMUS.index(i), [0, 2]] = (.015, 25.)
        y[self.gb, self.gb] += 1 / self.z
        # Wirtinger tangent of conj(S / v) at the AC operating point.
        c = -load.conj() / self.v0.conj()**2
        d = 2 * (load / self.v0).conj()
        matrix = rectangular(y) + rectangular(np.diag(c)) * np.r_[np.ones(self.n), -np.ones(self.n)]
        rhs = np.column_stack((rectangular(self.inc), -np.r_[d.real, d.imag]))
        real = solve(matrix, rhs)
        transfer = real[:self.n] + 1j * real[self.n:]
        mode = Mode(transfer[:, :-1], transfer[:, -1], term, torque, bias)
        self.modes[key] = mode
        return mode

    def electrical(self, x, mode):
        angle, _, _, flux = x.reshape(4, self.g)
        e = abs(self.e0) * np.exp(flux + 1j * angle)
        a, b = np.split(mode.transfer, 2, axis=1)
        v = mode.offset + a @ e.real + b @ e.imag
        dv = np.hstack((-a * e.imag + b * e.real, a * e.real + b * e.imag))
        return e, v, dv

    def flow(self, x, mode):
        e, v, dv = self.electrical(x, mode)
        _, w, pm, flux = x.reshape(4, self.g)
        ig = (e - v[self.gb]) / self.z
        pe = (e * ig.conj()).real
        de = np.hstack((np.diag(1j * e), np.diag(e)))
        di = (de - dv[self.gb]) / self.z[:, None]
        dp = (de * ig.conj()[:, None] + e[:, None] * di.conj()).real
        f = np.r_[120*np.pi*w, (self.pe0+pm+mode.torque-pe-self.damp*w)/self.mass,
                  (-pm-self.droop*w)/self.tg, -flux/.8]
        ix = np.arange(self.g)
        g = self.g
        jac = np.zeros((4*g, 4*g))
        jac[ix, g+ix] = 120*np.pi
        jac[g:2*g, :g], jac[g:2*g, 3*g:] = np.split(-dp/self.mass[:, None], 2, axis=1)
        jac[g+ix, g+ix], jac[g+ix, 2*g+ix] = -self.damp/self.mass, 1/self.mass
        jac[2*g+ix, g+ix], jac[2*g+ix, 2*g+ix] = -self.droop/self.tg, -1/self.tg
        jac[3*g+ix, 3*g+ix] = -1/.8
        return f, jac

    def step(self, x, mode):
        f, j = self.flow(x, mode)
        mid, jm = self.flow(x + .5*DT*f, mode)
        return x + DT*mid, self.eye + DT*jm @ (self.eye + .5*DT*j)

    def measure(self, x, mode):
        _, v, dv = self.electrical(x, mode)
        vp, di = v[self.pb], mode.terminal @ dv
        current = mode.terminal @ v
        live = abs(current) > 1e-8
        ratio = np.divide(di, current[:, None], where=live[:, None], out=np.zeros_like(di))
        rv = dv[self.pb] / vp[:, None]
        values = np.column_stack((np.log(abs(vp/self.v0[self.pb])), np.angle(vp/self.v0[self.pb]),
                                  abs(current)+self.center, np.rad2deg(np.angle(current/self.i0))))
        values[~live, 3] = 0.
        active = np.stack((rv.real, rv.imag, abs(current[:, None])*ratio.real,
                           np.rad2deg(ratio.imag)), axis=1).reshape(32, 2*self.g)
        jac = np.zeros((32, 4*self.g))
        jac[:, :self.g], jac[:, 3*self.g:] = np.split(active, 2, axis=1)
        return (values + mode.bias).ravel(), jac
