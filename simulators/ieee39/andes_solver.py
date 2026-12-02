"""Retry a nonconverged DAE at finer integration steps on the same realization."""
from unittest.mock import patch


def solve_record(task):
    import andes
    from bayes_v2.plants import simulate_andes_record
    truth, condition, seed, noise_seed = task
    load = andes.load
    for rate in (128, 256, 512):
        def load_case(*args, **kwargs):
            system = load(*args, **kwargs)
            initialize = system.TDS.init
            def initialize_tds(*a, **kw):
                system.TDS.config.tstep = 1 / rate
                return initialize(*a, **kw)
            system.TDS.init = initialize_tds
            return system
        try:
            with patch.object(andes, "load", load_case):
                raw, audit = simulate_andes_record(truth, condition, seed=seed, noise_seed=noise_seed)
            audit["integrator_step_s"] = 1/rate
            return raw, audit
        except RuntimeError as exc:
            if rate == 512 or "DAE run failed" not in str(exc):
                raise
