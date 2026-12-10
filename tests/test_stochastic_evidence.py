"""Regression checks for marginalization and stochastic physical covariance."""
import numpy as np
import pytest
from scipy.stats import multivariate_normal
from threadpoolctl import threadpool_limits

from cli import research_joint_discrepancy as previous
from cli import research_site_atlas as atlas
from models.physical_profile import PhysicalProfile
from models.research_corotating_grid import CorotatingGrid
from models.stochastic_evidence import (DIMENSION,conditional_model,generator_basis,
    log_likelihood,tensor_posterior,location_set,observation)


def test_gaussian_integration_matches_dense_density():
    rng=np.random.default_rng(23)
    mean=rng.normal(size=DIMENSION)
    response=rng.normal(size=(DIMENSION,5))*.1
    covariance=np.eye(DIMENSION)+response@response.T
    y=rng.normal(size=DIMENSION)
    actual=log_likelihood([mean],[np.linalg.cholesky(covariance)],y)[0]
    expected=multivariate_normal.logpdf(y,mean=mean,cov=covariance)
    np.testing.assert_allclose(actual,expected,atol=1e-10)


def test_tensor_sums_to_one_and_singleton_requires_mass():
    p,evidence=tensor_posterior(np.array([-1.,-2.]),np.log([.25,.75]))
    np.testing.assert_allclose(p.sum(),1.)
    np.testing.assert_allclose(np.exp(evidence),.25*np.exp(-1)+.75*np.exp(-2))
    sites=np.full(39,.1/38)
    sites[0]=.9
    assert len(location_set(sites,.2))==2
    sites=np.full(39,.01/38)
    sites[0]=.99
    assert location_set(sites,.2)==[1]


def test_ou_adds_positive_covariance_and_packed_storage_preserves_evidence():
    with threadpool_limits(limits=1),np.load(previous.DEST/"models.npz",allow_pickle=False) as bank:
        grid=CorotatingGrid(atlas.CASE)
        reader=PhysicalProfile(grid,bank)
        mean,a,b=conditional_model(grid,reader,generator_basis(grid),6,.9,1.2,14)
        addition=b@b.T-a@a.T
        assert np.linalg.eigvalsh(addition).min()>-1e-9
        assert np.trace(addition)>0
        lower=np.tril_indices(DIMENSION)
        restored=np.zeros_like(b)
        restored[lower]=b[lower].astype(np.float32)
        y=mean+np.linspace(-1.,1.,DIMENSION)
        np.testing.assert_allclose(log_likelihood([mean],[b],y),
            log_likelihood([mean],[restored],y),atol=1e-5)


def test_missing_window_is_rejected():
    with pytest.raises(ValueError):
        observation(np.ones((100,8,5)),4)
