import numpy as np

from models.forensic_dynamic_state import filter_history, moving_coordinates
from models.forensic_pmu import Information


def test_state_transport_across_open_and_closed_charts_matches_batch():
    rng = np.random.default_rng(13)
    native = rng.normal(size=(30, 6, 2))
    native[10:20, :, 0] *= 2.
    coordinates = moving_coordinates(native, static_dim=1)
    responses = rng.normal(size=(30, 5, 3))
    residual = rng.normal(size=(30, 5))
    filtered = filter_history(residual, responses, coordinates, [10, 20])
    expected_mean, expected_covariance, batch = Information.from_reports(
        residual, responses).posterior(1.)
    np.testing.assert_allclose(filtered["coefficients"], expected_mean, atol=1e-12)
    np.testing.assert_allclose(filtered["covariance"], expected_covariance, atol=1e-12)
    assert np.isclose(filtered["log_likelihood"], batch, atol=1e-11)
    assert [row["report"] for row in filtered["switches"]] == [10, 20]
    assert max(row["predicted_coefficient_error"] for row in filtered["switches"]) < 1e-12
