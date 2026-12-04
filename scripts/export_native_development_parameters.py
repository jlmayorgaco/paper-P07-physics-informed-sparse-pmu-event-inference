"""Extract the six used TRAIN moments and preserve the complex-error fit.

This copies existing fitted values; it does not train, tune, or inspect CAL.
Existing destinations are accepted only when their values/bytes match.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
KEYS = ('pulse_mean', 'pulse_variance', 'load_mean', 'load_variance',
        'bias_mean', 'bias_variance')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def export(source, discrepancy, receipt, destination):
    source, discrepancy, receipt, destination = map(Path, (source, discrepancy, receipt, destination))
    destination.mkdir(parents=True, exist_ok=True)
    with np.load(source, allow_pickle=False) as fitted:
        values = {key: float(fitted[key]) for key in KEYS}
    prior_path = destination/'input_priors.npz'
    if prior_path.exists():
        with np.load(prior_path, allow_pickle=False) as existing:
            if set(existing.files) != set(KEYS) or any(float(existing[k]) != values[k] for k in KEYS):
                raise FileExistsError(f'prior extraction differs: {prior_path}')
    else:
        np.savez(prior_path, **values)
    for src, name in ((discrepancy, 'complex_current_discrepancy.npz'),
                      (receipt, 'complex_current_fit_receipt.json')):
        dst = destination/name
        if dst.exists() and digest(src) != digest(dst):
            raise FileExistsError(f'fit copy differs: {dst}')
        if not dst.exists():
            shutil.copyfile(src, dst)
    provenance = {
        'schema': 1,
        'scope': 'development candidate; complete calibration and independent evaluation pending',
        'new_training_or_calibration': False,
        'amplitude_moments': values,
        'amplitude_source_sha256': digest(source),
        'amplitude_extraction': 'Exact six existing TRAIN-fitted scalar moments; unused covariance arrays omitted.',
        'amplitude_prior': 'Positive-truncated Gaussian, with these untruncated moments and explicit normalizer.',
        'discrepancy_fit': 'TRAIN native state-increment diagnostics, four parents per physical family; Cartesian current coordinates before polar observation.',
        'files': {p.name: digest(p) for p in (prior_path, destination/'complex_current_discrepancy.npz',
                                              destination/'complex_current_fit_receipt.json')},
    }
    text = json.dumps(provenance, indent=2, sort_keys=True)+'\n'
    output = destination/'parameters.json'
    if output.exists() and output.read_text(encoding='utf-8') != text:
        raise FileExistsError(f'parameter provenance differs: {output}')
    if not output.exists():
        output.write_text(text, encoding='utf-8')
    return provenance


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT/'output/review_campaign_20261203_changepoint/weights/joint_predictive_fit.npz')
    parser.add_argument('--discrepancy', type=Path, default=ROOT/'output/native_uncertainty_20261203/cartesian_v4_pmu/cartesian_discrepancy_diagnostic.npz')
    parser.add_argument('--receipt', type=Path, default=ROOT/'output/native_uncertainty_20261203/cartesian_v4_pmu/manifest.json')
    parser.add_argument('--destination', type=Path, default=ROOT/'reproducibility/native_seven_development')
    args = parser.parse_args()
    print(json.dumps(export(args.source, args.discrepancy, args.receipt, args.destination), indent=2))
