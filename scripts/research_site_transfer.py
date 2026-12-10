"""Retrospective cross-site transfer diagnostics on the archived P07 minimax split."""
import io
import json
import sys
import zipfile
from itertools import combinations
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from models.minimax_sites import observed


def shift_geometry(vectors):
    mean = vectors.mean(axis=0)
    total = np.sum(vectors**2)
    scatter = np.sum((vectors - mean)**2)
    return {
        "fraction_of_uncentered_energy_in_common_shift": float(1 - scatter / total),
        "norm_of_common_shift": float(np.linalg.norm(mean)),
        "rms_distance_to_common_shift": float(np.sqrt(scatter / len(vectors))),
        "norm_by_site": np.linalg.norm(vectors, axis=1).tolist(),
    }


def run():
    directory = ROOT / "reproducibility" / "minimax_sites"
    design = json.loads((directory / "design.json").read_text())
    fitted = json.loads((directory / "estimator.json").read_text())
    projected = np.asarray(fitted["transform"])
    buses = design["buses"]

    def centers(context, key):
        sites = fitted["contexts"][context]["sites"]
        return np.asarray([sites[str(bus)][key] for bus in buses])

    physical_iso = centers("isolated", "center")
    physical_load = centers("bus8", "center")
    empirical_iso = centers("isolated", "centroid")
    empirical_load = centers("bus8", "centroid")
    physical_shift = physical_load - physical_iso
    empirical_shift = empirical_load - empirical_iso
    interaction = empirical_shift - physical_shift

    rows = [row for row in design["rows"] if row["split"] == "test" and row["context"] == "bus8"]
    samples = []
    with zipfile.ZipFile(directory / "test_pmu.zip") as archive:
        for row in rows:
            report = np.load(io.BytesIO(archive.read(f"pmu/{row['id']}.npy")), allow_pickle=False)
            _, feature = observed(report)
            samples.append((buses.index(row["bus"]), row["block"], projected @ feature))

    counts = {}
    for i, j in combinations(range(len(buses)), 2):
        sources = [b for b in range(len(buses)) if b not in (i, j)]
        candidates = {
            "physical_loaded": physical_load,
            "isolated_centroid": empirical_iso,
            "isolated_centroid_plus_physical_shift": empirical_iso + physical_shift,
            "isolated_centroid_plus_transferred_empirical_shift":
                empirical_iso + empirical_shift[sources].mean(axis=0),
            "isolated_centroid_plus_physical_and_transferred_interaction":
                empirical_iso + physical_shift + interaction[sources].mean(axis=0),
            "physical_loaded_plus_transferred_loaded_bias":
                physical_load + (empirical_load - physical_load)[sources].mean(axis=0),
            "loaded_centroid": empirical_load,
        }
        for name, centers_for_test in candidates.items():
            result = counts.setdefault(name, {"correct": 0, "total": 0, "by_block": {}, "by_pair": {}})
            pair = f"{buses[i]}-{buses[j]}"
            for truth, block, feature in samples:
                if truth not in (i, j):
                    continue
                distance = np.linalg.norm(feature - centers_for_test[[i, j]], axis=1)
                correct = int((i, j)[np.argmin(distance)] == truth)
                result["correct"] += correct
                result["total"] += 1
                for group, key in (("by_block", block), ("by_pair", pair)):
                    entry = result[group].setdefault(key, {"correct": 0, "total": 0})
                    entry["correct"] += correct
                    entry["total"] += 1

    return {
        "status": "retrospective diagnostic on the published minimax test archive",
        "sites": buses,
        "records": len(samples),
        "independent_blocks": len({block for _, block, _ in samples}),
        "units": "eight whitened coordinates of the frozen P07 minimax transform",
        "geometry": {
            "empirical_load_minus_isolated": shift_geometry(empirical_shift),
            "physical_load_minus_isolated": shift_geometry(physical_shift),
            "empirical_shift_minus_physical_shift": shift_geometry(interaction),
        },
        "decisions": counts,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
