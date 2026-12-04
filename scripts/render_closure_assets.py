"""Render manuscript summaries from released seven-class evidence only."""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "figures/generated"
TABLES = ROOT / "tables/generated"


def esc(value):
    return str(value).replace("\\", r"\textbackslash{} ").replace("_", r"\_").replace("%", r"\%").replace("&", r"\&").replace("#", r"\#")


def main():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.5, "pdf.fonttype": 42})
    result = json.loads((ROOT / "reproducibility/andes7/results.json").read_text())
    physics = result["readers"]["physics"]
    confusion = np.asarray(physics["confusion"], dtype=int)
    order = [1, 2, 3, 4, 5, 6, 7, 0]
    matrix = confusion[np.ix_(order, order)]
    assert confusion[1:].sum() == 510 and confusion[0].sum() == 100
    assert confusion[1:, 1:].sum() == physics["counts"]["detected"]
    shade = matrix / np.maximum(1, matrix.sum(axis=1, keepdims=True))
    cmap = LinearSegmentedColormap.from_list("ieee_pmu", ["#ffffff", "#e2edf2", "#81b2c5", "#28637d", "#143e57"])
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 3.4), gridspec_kw={"width_ratios": [1.05, 1.]})
    fig.subplots_adjust(left=.085, right=.97, bottom=.27, top=.88, wspace=.50)
    ax = axes[0]
    ax.imshow(shade, vmin=0, vmax=1, cmap=cmap)
    labels = ["Fault", "Line", "Torque", "Load", "Lost", "Mixed", "Bias"]
    ax.set_xticks(range(8), labels + ["Miss"], rotation=40, ha="right", fontsize=7)
    ax.set_yticks(range(8), labels + ["Extra"], fontsize=7)
    ax.set_title("(a) Network observer: class counts", loc="left", fontsize=8.5)
    ax.set_xticks(np.arange(-.5, 8, 1), minor=True)
    ax.set_yticks(np.arange(-.5, 8, 1), minor=True)
    ax.grid(which="minor", color="#d5e0e5", linewidth=.4)
    ax.tick_params(which="both", length=0)
    for i in range(8):
        for j in range(8):
            if matrix[i, j]:
                ax.text(j, i, str(matrix[i, j]), ha="center", va="center", fontsize=7.8,
                        color="white" if shade[i, j] > .55 else "#153b50")
    ax = axes[1]
    colors = ["#28637d", "#81b2c5", "#e3b575", "#e4e9ec"]
    reader_ids = ["physics", "trees", "cnnf"]
    names = ["Network observer", "ExtraTrees", "Adapted CNN-F"]
    stack = []
    for rid in reader_ids:
        c = result["readers"][rid]["counts"]
        stack.append([c["joint"], c["family"]-c["joint"], c["detected"]-c["family"], 510-c["detected"]])
    left = np.zeros(3)
    for k, label in enumerate(["Exact", "Site error", "Class error", "Miss"]):
        values = np.asarray(stack)[:, k]
        ax.barh(range(3), values, left=left, color=colors[k], height=.47, label=label)
        left += values
    for i, rid in enumerate(reader_ids):
        c = result["readers"][rid]["counts"]
        ax.text(4, i, str(c["joint"]), va="center", fontsize=8, color="white")
        ax.text(510, i+.34, f"{c['extras']} unmatched", ha="right", fontsize=7, color="#8b5b2d")
    ax.set_yticks(range(3), names, fontsize=7.6)
    ax.invert_yaxis()
    ax.set_ylim(2.60, -.50)
    ax.set_xlim(0, 510)
    ax.set_xticks([0, 120, 240, 360, 510])
    ax.set_xlabel("Scheduled events (same 510 for all readers)", fontsize=7.4)
    ax.set_title("(b) Class and site at 1.5 s delivery", loc="left", fontsize=8.5)
    ax.legend(loc="upper center", bbox_to_anchor=(.5, -.24), ncol=2, frameon=False, fontsize=7)
    ax.spines[["right", "top"]].set_visible(False)
    fig.savefig(OUT / "primary_native_summary.pdf")
    plt.close(fig)
    rows = [r"\begin{tabular}{@{}lrrrrr@{}}\toprule",
            r"Reader & Det. & Class & Exact & Macro-F1 & Extras\\\midrule"]
    for rid, name in zip(reader_ids, names):
        item = result["readers"][rid]
        counts = item["counts"]
        assert counts["events"] == 510
        rows.append(f"{name} & {counts['detected']} & {counts['family']} & "
                    f"{counts['joint']} & {item['point_metrics']['macro_f1']:.3f} & {counts['extras']}" + r"\\")
    rows.append(r"\bottomrule\end{tabular}")
    (TABLES / "primary_native_comparison.tex").write_text("\n".join(rows)+"\n")

    geometry = json.loads((TABLES / "torque_geometry_audit.json").read_text())
    fig, ax = plt.subplots(figsize=(3.5, 2.65))
    fig.subplots_adjust(left=.17, right=.98, bottom=.2, top=.86)
    for offset, aperture, color, label in [(-.18, "all_pmus", "#28637d", "All PMUs"), (.18, "PMU5_missing", "#b77c39", "Without PMU 5")]:
        rows = [r for r in geometry["rows"] if r["after_electrical"] and r["availability"] == aperture]
        vals = [100*r["fraction_retained_after_motion_projection"] for r in rows]
        ax.bar(np.arange(10)+offset, vals, width=.34, color=color, label=label)
    ax.set_xticks(range(10), [str(i) for i in range(30,40)], fontsize=7.5)
    ax.set_xlabel("Generator bus")
    ax.set_ylabel("Template energy retained (%)")
    ax.set_title("After removing the recovery subspace", fontsize=8.5)
    ax.legend(frameon=False, fontsize=7.5)
    ax.spines[["right", "top"]].set_visible(False)
    fig.savefig(OUT / "torque_projection_retention.pdf")
    plt.close(fig)

    exposure = json.loads((TABLES / "recovery_exposure_audit.json").read_text())["studies"]["andes7"]
    lines = [r"\begin{tabular}{@{}lrrr@{}}\toprule", r"Reader & Electrical & Input end & All ends\\\midrule"]
    for rid, name in zip(reader_ids, names):
        rates = exposure["arms"][rid]["rates_by_interval_family"]
        keys = ["physical_transient_clearance_codes_1_2_4", "sustained_input_postclearance_codes_3_6", "union_postclearance_recovery_all_codes"]
        values = [rates[k]["unmatched_alarms_per_hour"] for k in keys]
        lines.append(esc(name) + " & " + " & ".join(f"{v:.1f}" for v in values) + r"\\")
    lines += [r"\bottomrule\end{tabular}"]
    (TABLES / "recovery_exposure_table.tex").write_text("\n".join(lines)+"\n")
    macro = []
    for label, key in [("Electrical", "physical_transient_clearance_codes_1_2_4"), ("Input", "sustained_input_postclearance_codes_3_6"), ("All", "union_postclearance_recovery_all_codes")]:
        rate = exposure["arms"]["physics"]["rates_by_interval_family"][key]
        macro += [f"\\newcommand{{\\Recovery{label}Hours}}{{{rate['exposure_hours']:.3f}}}",
                  f"\\newcommand{{\\Recovery{label}Count}}{{{rate['unmatched_alarms_with_published_prefix_in_union']}}}"]
    (TABLES / "closure_macros.tex").write_text("\n".join(macro)+"\n")

    rows = list(csv.DictReader((ROOT / "tables/review_parameters.csv").open(encoding="utf-8-sig")))
    selected = [r for r in rows if r["parameter"] in {"Electrical window", "Electrical channel scales", "Electrical event energy floor", "Electrical amplitude box", "Electrical score gate", "Fault-line window", "Fault-line scales", "Torque innovation window", "Torque channel scales", "Torque subspace ranks", "Torque amplitude box", "Torque event selection", "Torque post-electrical gain threshold", "Delayed standalone PMU-loss report"}]
    lines = [r"\begin{table*}[t]\centering\small", r"\caption{Principal settings of the evaluated native-response observer. The complete versioned register gives all 40 recovered settings, their code locations and available selection provenance.}", r"\label{tab:principal-parameters}", r"\begin{tabularx}{\textwidth}{@{}p{.25\textwidth}X@{}}\toprule", r"Setting & Executed value\\\midrule"]
    readable = {
        "Electrical window": r"7 pre-onset and 4 post-onset reports; quadratic detrending",
        "Electrical channel scales": r"$0.002$ log-$|V|$, $0.002$ rad voltage angle, $7$ A current magnitude, $0.015^\circ$ current angle",
        "Electrical amplitude box": r"Fault/opening: $[0.62,1.48]$; load: $[0.40,2.05]$ response scale",
        "Electrical score gate": r"Profile gain $\ge115$ and explained fraction $\ge0.66$",
        "Fault-line window": r"12 pre-onset and 4 post-onset reports",
        "Fault-line scales": r"$0.001$ log-$|V|$, $0.001$ rad voltage angle, $3.565$ A current magnitude, $10^\circ$ current angle",
        "Torque innovation window": r"12 pre-onset and 24 post-onset reports; linear detrending",
        "Torque channel scales": r"$0.0015$ log-$|V|$, $0.0015$ rad voltage angle, $5$ A current magnitude, $0.012^\circ$ current angle",
        "Torque subspace ranks": r"Up to 20 modes before an electrical event, 40 afterward; relative singular-value cutoff $0.002$. Auxiliary development basis: at most 20 modes, cutoff $0.025$",
        "Torque event selection": r"Three-point local peak; matched fraction $\ge0.06$; onset spacing $\ge7$ reports; ordinary gain threshold $75$",
        "Delayed standalone PMU-loss report": r"34 reports after loss; direct torque/loss association within $\pm10$ reports; auxiliary mixed-event fallback within $\pm11$ reports",
    }
    lines += [esc(r["parameter"])+" & "+readable.get(r["parameter"], esc(r["value"].replace("3.5646149188476555", "3.565")))+r"\\" for r in selected]
    lines += [r"\bottomrule\end{tabularx}\end{table*}"]
    (TABLES / "principal_parameters.tex").write_text("\n".join(lines)+"\n")
    print("Rendered two evidence figures, parameter/exposure tables and macros")


if __name__ == "__main__":
    main()
