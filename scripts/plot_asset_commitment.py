"""Draw source identification at fixed times after the scheduled onset."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

ROOT = Path(__file__).resolve().parents[1]


def main():
    rows = json.loads((ROOT / "reproducibility/asset_decision/diagnostic_held.json").read_text(
        encoding="utf-8"))["scheduled_offset_diagnostic"]
    styles = [
        ("old_exact", "Prior source score", "#66727b", "--", "o"),
        ("new_exact", "Accumulated source score", "#006c9e", "-", "s"),
        ("correct_source_with_family_and_age", "All evidence gates pass", "#ac581e", ":", "^"),
    ]
    fig, axes = plt.subplots(1, 2, sharey=True, figsize=(6.9, 2.7))
    for ax, code, label in zip(axes, [3, 6], ["Shaft input", "Shaft input with PMU loss"], strict=True):
        points = sorted((r for r in rows if r["code"] == code), key=lambda r: r["offset_reports"])
        x = [r["offset_reports"] / 30 for r in points]
        for key, legend, color, line, marker in styles:
            ax.plot(x, [r[key]/r["events"] for r in points], label=legend, color=color,
                    linestyle=line, marker=marker, linewidth=1.4, markersize=3.5, clip_on=False)
        ax.set_title(f"{label}  (n = {points[0]['events']})", fontsize=10, loc="left")
        ax.set_xticks([.3, .6, .9, 1.2, 1.5])
        ax.set_xlim(.26, 1.54)
        ax.set_ylim(-.025, 1.025)
        ax.set_yticks([0, .25, .5, .75, 1.])
        ax.yaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))
        ax.tick_params(labelsize=8)
        ax.grid(axis="y", color="#d3dadd", linewidth=.55)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Correct site(s)", fontsize=9)
    fig.supxlabel("Time from scheduled second onset (s)", fontsize=9, y=.22)
    fig.legend(*axes[0].get_legend_handles_labels(), frameon=False, loc="lower center",
               ncol=3, fontsize=8, columnspacing=1.2)
    fig.subplots_adjust(left=.10, right=.97, top=.85, bottom=.40, wspace=.17)
    output = ROOT / "output/asset_decision"
    fig.savefig(output / "source_evidence_timing.pdf", bbox_inches="tight", pad_inches=.04)
    fig.savefig(output / "source_evidence_timing.png", dpi=200, bbox_inches="tight", pad_inches=.04)
    plt.close(fig)


if __name__ == "__main__":
    main()
