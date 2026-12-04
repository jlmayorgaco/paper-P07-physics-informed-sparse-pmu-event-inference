"""Conservative graph certificate for structural PMU indistinguishability.

A certificate is deliberately stricter than a small likelihood ratio: it only
applies when the faulted bus's current electrical component has no observed
voltage, no observed current on an in-service incident branch, and the caller
has audited every controller dependency. It does not infer observability from
covariance changes.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, asdict
from typing import Iterable, Mapping, Sequence


@dataclass(frozen=True)
class Line:
    """A native branch row; ``ue`` is ANDES' effective equation status."""
    idx: str
    bus1: int
    bus2: int
    ue: float


@dataclass(frozen=True)
class Certificate:
    certified: bool
    bus: int
    component: tuple[int, ...]
    reason: str
    assumptions: tuple[str, ...]
    bayes_factor: float | None
    log_bayes_factor: float | None

    def to_dict(self) -> dict:
        return asdict(self)


def _line(line) -> Line:
    if isinstance(line, Line):
        return line
    if isinstance(line, Mapping):
        return Line(str(line["idx"]), int(line["bus1"]), int(line["bus2"]), float(line["ue"]))
    raise TypeError("lines must be Line values or mappings with idx,bus1,bus2,ue")


def _components(bus_ids: Iterable[int], lines: Sequence[Line], control_edges):
    graph = {int(b): set() for b in bus_ids}
    for line in lines:
        if line.ue > .5:
            if line.bus1 not in graph or line.bus2 not in graph:
                raise ValueError(f"line {line.idx} references an unknown bus")
            graph[line.bus1].add(line.bus2)
            graph[line.bus2].add(line.bus1)
    for a, b in control_edges:
        a, b = int(a), int(b)
        if a not in graph or b not in graph:
            raise ValueError("controller dependency references an unknown bus")
        graph[a].add(b)
        graph[b].add(a)
    return graph


def certify_fault_unobservable(*, bus: int, bus_ids: Iterable[int], lines: Iterable,
                                voltage_pmu_buses: Iterable[int],
                                monitored_current_lines: Iterable[str],
                                controller_dependencies: Iterable[tuple[int, int]] = (),
                                controller_audit_complete: bool = False,
                                global_controller_path: bool = False) -> Certificate:
    """Return a structural certificate, or a conservative refusal.

    ``lines`` must describe the *current* native topology with effective
    ``Line.ue`` values, not desired ``u`` flags. Current observations are
    identified by native branch IDs after terminal mapping and are considered
    only when the branch is in service. Controller dependencies are undirected
    bus-to-bus signal paths; this intentionally errs toward connecting regions.
    The function never chooses or removes a hypothesis: a certified comparison
    is neutral (BF=1, log BF=0), and non-certification returns no BF.
    """
    bus = int(bus)
    buses = tuple(sorted(set(map(int, bus_ids))))
    if bus not in buses:
        raise ValueError(f"unknown fault bus {bus}")
    parsed = tuple(_line(item) for item in lines)
    if len({line.idx for line in parsed}) != len(parsed):
        raise ValueError("native line IDs must be unique")
    graph = _components(buses, parsed, tuple(controller_dependencies))
    seen, queue = {bus}, deque([bus])
    while queue:
        here = queue.popleft()
        for nxt in graph[here] - seen:
            seen.add(nxt); queue.append(nxt)
    component = tuple(sorted(seen))
    assumptions = (
        "topology uses current ANDES Line.ue effective statuses",
        "current channels are mapped to native branch IDs and only in-service branches count",
        "voltage PMU bus list is the set of currently available voltage reports",
        "controller dependencies are conservatively treated as bidirectional graph links",
        "neutral BF expresses structural indistinguishability only; covariance is not physical evidence",
    )
    def refuse(reason):
        return Certificate(False, bus, component, reason, assumptions, None, None)
    if not controller_audit_complete:
        return refuse("controller dependency audit is incomplete")
    if global_controller_path:
        return refuse("a global or unlocalized controller path is present")
    observed_v = set(map(int, voltage_pmu_buses))
    if observed_v.intersection(seen):
        return refuse("fault component contains an available voltage PMU")
    active_ids = {line.idx for line in parsed if line.ue > .5}
    observed_i = set(map(str, monitored_current_lines))
    for line in parsed:
        if line.idx in active_ids and line.idx in observed_i and (line.bus1 in seen or line.bus2 in seen):
            return refuse(f"fault component has observed active branch current on {line.idx}")
    return Certificate(True, bus, component,
        "component is disconnected from all listed voltage/current observations under audited local controls",
        assumptions, 1.0, 0.0)


def native_lines_from_plant(plant) -> tuple[Line, ...]:
    """Extract line IDs/endpoints and the equation status used by native ANDES."""
    system = getattr(plant, "system", plant)
    model = system.Line
    return tuple(Line(str(idx), int(a), int(b), float(ue))
                 for idx, a, b, ue in zip(model.idx.v, model.bus1.v, model.bus2.v,
                                          model.ue.v, strict=True))


def native_monitored_current_line_ids(plant, available_pmu_mask=None) -> tuple[str, ...]:
    """Resolve PMU current sites to native branch IDs; mask shape is [8,5] or [8].

    The mapping comes from the plant's terminal operator, including the remote
    terminals at PMU2 and PMU10. A report contributes current only if at least
    one current magnitude/angle coordinate is available.
    """
    system = getattr(plant, "system", plant)
    if not hasattr(plant, "_terminal_lines"):
        raise ValueError("plant terminal mapping (_terminal_lines) is required")
    terminal = tuple(map(int, plant._terminal_lines))
    if available_pmu_mask is None:
        active = [True] * len(terminal)
    else:
        import numpy as np
        mask = np.asarray(available_pmu_mask, dtype=bool)
        if mask.shape == (len(terminal), 5):
            active = list(mask[:, 2:4].any(axis=1))
        elif mask.shape == (len(terminal),):
            active = list(mask)
        else:
            raise ValueError("available_pmu_mask must have shape [nPMU] or [nPMU,5]")
    ids = tuple(map(str, system.Line.idx.v))
    return tuple(ids[line] for line, enabled in zip(terminal, active, strict=True) if enabled)


def audit_native_controllers(system, *, external_paths_reviewed: bool = False) -> dict:
    """Audit known ANDES remote PSS signal links in an initialized system.

    The installed ANDES PSSBase schema exposes optional ``busr`` and
    ``busf`` inputs; ST2CUT adds ``busr2``/``busf2``. These links are mapped
    back to the stabilizer's generator bus and treated as undirected graph
    edges. Any unrecognized controller carrying remote-signal parameters, or
    any remote frequency signal that cannot be resolved to a BusFreq bus,
    disables certification. This audit intentionally does not claim to audit
    arbitrary user-defined callbacks or controls outside ANDES' model tables.
    ``external_paths_reviewed`` is an explicit caller attestation that those
    non-table paths were inspected and ruled out.
    """
    import numpy as np

    models = getattr(system, "models", None)
    if not isinstance(models, Mapping):
        return {"complete": False, "dependencies": (), "global_or_unknown": True,
                "reasons": ("system.models unavailable",)}
    edges, reasons = set(), []
    supported_remote = {"IEEEST", "ST2CUT"}
    recognized_local_groups = {"EXCITER", "TURBINEGOV"}
    # A group may be backed by several model classes, and an empty class can
    # precede the active one in registry order. Merge every populated SynGen
    # member instead of selecting the first model with that group label.
    syn_to_bus = {}
    for syn_model in models.values():
        if str(getattr(syn_model, "group", "")).upper() != "SYNGEN":
            continue
        syn_n = getattr(syn_model, "n", None)
        if syn_n is not None and int(syn_n) == 0:
            continue
        ids = np.asarray(getattr(getattr(syn_model, "idx", None), "v", ())).astype(str)
        buses = np.asarray(getattr(getattr(syn_model, "bus", None), "v", ())).astype(str)
        if ids.shape != buses.shape or ids.size == 0:
            reasons.append(f"{getattr(syn_model, 'class_name', type(syn_model).__name__)}: SynGen IDs/buses unavailable")
            continue
        syn_to_bus.update(zip(ids.tolist(), buses.tolist(), strict=True))
    for name, model in models.items():
        name = str(name).upper()
        group = str(getattr(model, "group", "")).upper()
        n = getattr(model, "n", None)
        if n is not None and int(n) == 0:
            continue
        fields = {key: getattr(model, key, None) for key in
                  ("busr", "busr2", "busf", "busf2")}
        def populated(param):
            if param is None:
                return False
            values = np.asarray(getattr(param, "v", ())).astype(str)
            return any(v.strip() not in {"", "None", "none", "0", "nan"} for v in values)
        has_remote_fields = any(populated(value) for value in fields.values())
        if name not in supported_remote:
            # ACEC is an area-frequency diagnostic equation. Its output is not
            # wired into the native IEEE39 exciter/governor inputs; external
            # callbacks still require the caller's explicit attestation below.
            if name == "ACEC" and group == "CALCULATION":
                continue
            if group in {"PSS", "POWER SYSTEM STABILIZER"} or has_remote_fields:
                reasons.append(f"unsupported remote-capable controller model {name}")
            elif group in recognized_local_groups:
                syn_values = np.asarray(getattr(getattr(model, "syn", None), "v", ())).astype(str)
                if not len(syn_values) or any(value not in syn_to_bus for value in syn_values):
                    reasons.append(f"{name}: local controller-to-machine mapping unresolved")
            elif any(token in group or token in name for token in ("EXCITER", "TURBINEGOV", "GOVERNOR", "STABILIZER")):
                reasons.append(f"unsupported active controller family {name}")
            continue

        local_values = getattr(getattr(model, "bus", None), "v", None)
        if local_values is None:
            reasons.append(f"{name}: controlled generator buses unavailable")
            continue
        local = np.asarray(local_values).astype(str)
        busfreq = models.get("BusFreq", getattr(system, "BusFreq", None))
        freq_map = {}
        if busfreq is not None:
            ids = np.asarray(getattr(getattr(busfreq, "idx", None), "v", ())).astype(str)
            freq_buses = np.asarray(getattr(getattr(busfreq, "bus", None), "v", ())).astype(str)
            if ids.shape == freq_buses.shape:
                freq_map = dict(zip(ids, freq_buses, strict=True))

        for field in ("busr", "busr2", "busf", "busf2"):
            param = fields[field]
            if param is None:
                continue
            values = np.asarray(getattr(param, "v", ())).astype(str)
            if values.size not in (0, len(local)):
                reasons.append(f"{name}.{field}: signal vector shape is ambiguous")
                continue
            if not values.size:
                continue
            for j, raw in enumerate(values):
                val = raw.strip()
                if val in {"", "None", "none", "0", "nan"}:
                    continue
                remote = freq_map.get(val) if field.startswith("busf") else val
                if remote is None:
                    reasons.append(f"{name}.{field}: remote signal {val!r} is unresolved")
                    continue
                try:
                    # ANDES ExtParam bus values can be float arrays (e.g.
                    # ``30.0``), while IdxParam values are strings/ints.
                    a, b = int(float(local[j])), int(float(remote))
                except (ValueError, IndexError):
                    reasons.append(f"{name}.{field}: bus IDs are not resolvable")
                    continue
                if a != b:
                    edges.add(tuple(sorted((a, b))))

    if not external_paths_reviewed:
        reasons.append("external/user-defined signal paths were not attested as reviewed")

    return {"complete": not reasons, "dependencies": tuple(sorted(edges)),
            "global_or_unknown": bool(reasons), "reasons": tuple(reasons),
            "audited_models": ("IEEEST", "ST2CUT"),
            "scope": "remote PSS links in initialized ANDES model tables plus caller-reviewed external paths"}
