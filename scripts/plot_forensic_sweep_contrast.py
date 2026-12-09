"""Plot the observed voltage and the signed evidence from a saved forensic phase contrast."""

import argparse
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def plot(observation, decomposition, output):
    data = np.load(observation, allow_pickle=False)
    doc = json.loads((decomposition / "phases.json").read_text())
    with (decomposition / "reports.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    t = np.array([int(row["report"]) for row in rows])
    odds = np.array([float(row["cumulative_log_odds"]) for row in rows])
    asset_a = doc["episode"]["key"][1]
    rivals = [e for e in doc["history_b"] if e["onset"] == doc["onset"] and e["key"][0] == 1]
    if len(rivals) != 1 or doc["episode"]["key"][0] != 1:
        raise ValueError("this comparison requires two bus faults at the same report")
    asset_b = rivals[0]["key"][1]
    color, accent = "#14586b", "#9d4817"
    fig, axes = plt.subplots(2, 1, figsize=(8, 4.8), sharex=True, layout="constrained")
    voltages = 100 * np.expm1(data[t, 5, 0])
    axes[0].plot(t / 30, np.where(data[t, 5, 4] == 1, voltages, np.nan), color=color, lw=1.1)
    axes[0].set_ylabel("Cambio de |V| (%)")
    axes[0].set_title("Tensión observada en PMU22", loc="left", fontsize=11)
    axes[1].axhline(0, color="#606970", lw=0.8)
    axes[1].plot(t / 30, odds, color=accent, lw=1.3)
    axes[1].set_title(f"Evidencia acumulada de BUS{asset_a} frente a BUS{asset_b}", loc="left", fontsize=11)
    axes[1].set_ylabel("Log-odds")
    axes[1].set_xlabel("Tiempo del registro (s)")
    for ax in axes:
        ax.axvspan(
            doc["onset"] / 30, doc["clearance"] / 30, color="#e0ab4b", alpha=0.26, label="Falla modelada"
        )
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", alpha=0.17)
        ax.set_xlim(t[0] / 30, t[-1] / 30)
    axes[0].legend(frameon=False, loc="lower left")
    fig.savefig(output, dpi=180, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("observation", "decomposition", "output"):
        ap.add_argument(name, type=Path)
    plot(**vars(ap.parse_args()))
