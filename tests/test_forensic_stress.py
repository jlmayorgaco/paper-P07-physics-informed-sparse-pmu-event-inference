import numpy as np

from cli import forensic_stress as stress


def test_mixed_diagnosis_requires_both_assets_and_consumes_dropout_once():
    values = np.ones((720, 8, 5))
    values[:stress.START] = 0
    values[187:219, 0, :] = 0
    gaps = stress.dropouts(values)
    torque = dict(code=3, onset=184, end=214, source="BUS35")
    assert len(gaps) == 1
    prediction = stress.compose([torque], gaps)
    assert len(prediction) == 1
    assert prediction[0]["code"] == 6 and prediction[0]["pmu"] == "PMU2"
    truth = [dict(prediction[0], pmu="PMU5")]
    result = stress.score_events(prediction, truth)
    assert result["detected"] == result["correct_class"] == 1
    assert result["exact"] == 0


def test_added_noise_is_paired_and_does_not_modify_availability():
    clean = np.ones((720, 8, 5), dtype=np.float32)
    center = np.zeros(8)
    first, rms = stress.add_error(clean, .001, 30, center)
    second, _ = stress.add_error(clean, .001, 30, center)
    np.testing.assert_array_equal(first, second)
    np.testing.assert_array_equal(first[..., 4], clean[..., 4])
    assert .0009 < rms < .0011
    np.testing.assert_array_equal(stress.add_error(clean, 0, 30, center)[0], clean)


def test_bias_signature_matches_measurement_overlay():
    clean = np.ones((720, 8, 5), dtype=np.float32)
    shifted = stress.overlay(clean, [(340, 7, 29, stress.BIAS_LENGTH, 1.)])
    event = stress.base.Event(340, 7, "PMU29")
    expected = stress.bias_shape(event)
    np.testing.assert_allclose(stress.base.phasor_difference(shifted, clean),
                               expected, atol=1e-6)
