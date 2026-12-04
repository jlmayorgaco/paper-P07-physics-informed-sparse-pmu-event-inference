import json

import numpy as np
import pytest

from models.pmu_noise_state import family_realization, fit_noise_state


def _spec():
    return {"VAR1_transition": [[.6]], "PMU_local_AR1": [.2]*8,
            "innovation_covariance": [[.3]],
            "PMU_local_innovation_covariance": (.4*np.eye(8)).tolist(),
            "loadings": [[.5]*8], "normalization_scale": 1.}


def test_noise_realization_preserves_stationary_covariance_and_units():
    f, q, h, p = family_realization(_spec())
    np.testing.assert_allclose(p, f@p@f.T+q, atol=1e-12)
    assert h.shape == (8, 9)
    assert np.linalg.eigvalsh(h@p@h.T).min() > 0
    doubled = dict(_spec(), normalization_scale=2.)
    _, _, h2, _ = family_realization(doubled)
    np.testing.assert_allclose(h2@p@h2.T, 4*(h@p@h.T))


def test_fit_recovers_process_scale_from_independent_quiet_parents(tmp_path):
    train = tmp_path/"train"; train.mkdir()
    spec = _spec(); f, q, h, p = family_realization(spec)
    rng = np.random.default_rng(615)
    records, design = [], []
    for parent in range(4):
        raw = np.zeros((720, 8, 5)); raw[:, :, 4] = 1.
        raw[:, :, :2] = rng.normal(0, .001, (720, 8, 2))
        for channel in (2, 3):
            noise = rng.multivariate_normal(np.zeros(9), 2.5*p)
            for t in range(720):
                noise = f@noise+rng.multivariate_normal(np.zeros(9), 2.5*q)
                raw[t, :, channel] = h@noise
        raw[:, :, 2] += 100
        records.append(raw)
        design.append({"parent": f"p{parent}", "truth": [], "split": "train"})
    # Duplicate views cannot create extra independent fitting parents.
    records.append(records[0].copy()); design.append(dict(design[0]))
    np.save(train/"pmu.npy", np.array(records, np.float32))
    (train/"design.json").write_text(json.dumps(design))
    reference = tmp_path/"noise.json"
    reference.write_text(json.dumps({"families": {"current_magnitude": spec, "current_angle": spec}}))
    fitted = fit_noise_state(train, reference, tmp_path/"fit.npz")
    assert fitted["quiet_parents"] == 4
    for family in ("current_magnitude", "current_angle"):
        assert fitted["diagnostics"][family]["process_variance_multiplier"] == pytest.approx(2.5, rel=.12)
    with pytest.raises(FileExistsError):
        fit_noise_state(train, reference, tmp_path/"fit.npz")


def test_calibration_inputs_are_rejected_before_reading_labels(tmp_path):
    with pytest.raises(ValueError, match="TRAIN only"):
        fit_noise_state(tmp_path/"cal", tmp_path/"absent.json", tmp_path/"fit.npz")
