import numpy as np
import pytest
from scipy.linalg import expm

from models.implicit_sampling import discretize_trapezoid


def _recurrence(A, B, interval, max_step):
    n = int(np.ceil(interval/max_step))
    h = interval/n
    eye = np.eye(A.shape[0])
    f = np.linalg.solve(eye-h*A/2, eye+h*A/2)
    g = np.linalg.solve(eye-h*A/2, h*B)
    fr, gr = eye.copy(), np.zeros_like(B)
    for _ in range(n):
        gr = f@gr+g
        fr = f@fr
    return fr, gr


def test_matches_independent_repeated_trapezoid_recurrence_and_nstep():
    A = np.array([[-2., .4, 0.], [-.2, -1., .3], [0., .1, -.5]])
    B = np.arange(1., 13.).reshape(3, 4)/7.
    F, G, meta = discretize_trapezoid(A, B, 1/30, 1/128)
    Fr, Gr = _recurrence(A, B, 1/30, 1/128)
    assert meta["substeps"] == 5
    assert meta["step_size"] == pytest.approx(1/150)
    np.testing.assert_allclose(F, Fr, rtol=1e-13, atol=1e-14)
    np.testing.assert_allclose(G, Gr, rtol=1e-13, atol=1e-14)


def test_converges_to_exact_zoh_block_exponential():
    A = np.array([[-1.2, .3], [-.1, -.6]])
    B = np.array([[.7, -.2], [.1, .5]])
    dt = .2
    block = np.block([[A, B], [np.zeros((2, 4))]])
    exact = expm(dt*block)
    errors = []
    for hmax in (.08, .04, .02):
        F, G, _ = discretize_trapezoid(A, B, dt, hmax)
        errors.append(np.linalg.norm(F-exact[:2, :2])+np.linalg.norm(G-exact[:2, 2:]))
    assert errors[2] < errors[1] < errors[0]
    assert errors[2] < .002


def test_singular_A_is_supported_without_inverting_A():
    A = np.zeros((3, 3))
    B = np.array([[1., 2.], [-3., .5], [0., 4.]])
    F, G, meta = discretize_trapezoid(A, B, .01, .02)
    np.testing.assert_array_equal(F, np.eye(3))
    np.testing.assert_allclose(G, .01*B, rtol=0., atol=0.)
    assert meta["substeps"] == 1


def test_interval_is_split_with_equal_steps_and_accepts_vector_B():
    A = np.array([[-.2]])
    B = np.array([2.])
    F, G, meta = discretize_trapezoid(A, B, .11, .04)
    Fr, Gr = _recurrence(A, B[:, None], .11, .04)
    assert meta["substeps"] == 3
    np.testing.assert_allclose(F, Fr)
    np.testing.assert_allclose(G, Gr)
    assert G.shape == (1, 1)


@pytest.mark.parametrize("A,B,dt,step", [
    (np.ones((2, 3)), np.ones((2, 1)), .1, .01),
    (np.eye(2), np.ones((3, 1)), .1, .01),
    (np.eye(2), np.ones((2, 1)), 0., .01),
    (np.eye(2), np.ones((2, 1)), .1, -1.),
    (np.full((2, 2), np.nan), np.ones((2, 1)), .1, .01),
])
def test_invalid_inputs_rejected(A, B, dt, step):
    with pytest.raises(ValueError):
        discretize_trapezoid(A, B, dt, step)
