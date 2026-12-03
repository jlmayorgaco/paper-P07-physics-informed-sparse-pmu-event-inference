"""Render the audited confusion figure for the primary seven-class panels.

The source JSON uses row order [Extra, Fault, Line, Torque, Load, Lost,
Mixed, Bias] and column order [Miss, Fault, Line, Torque, Load, Lost,
Mixed, Bias]. The plotted order moves Extra and Miss to the final row and
column, respectively.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap, to_rgb


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "figures" / "generated" / "primary_plant_confusion_audited.pdf"
PLANTS = (
    {
        "name": "reduced",
        "path": ROOT / "tables" / "generated" / "v2_primary_reduced_scores.json",
        "panel": "(a) Reduced-model plant",
        "expected_extras": 55,
    },
    {
        "name": "andes",
        "path": ROOT / "tables" / "generated" / "v2_primary_andes_scores.json",
        "panel": "(b) ANDES transfer",
        "expected_extras": 254,
    },
)

# Raw JSON code order is 0=miss/extra, 1=fault, ..., 7=bias. Display the
# seven scheduled/reported classes first, with Miss and Extra at the ends.
DISPLAY_ORDER = (1, 2, 3, 4, 5, 6, 7, 0)
DISPLAY_LABELS = ("Fault", "Line", "Torque", "Load", "Lost", "Mixed", "Bias", "Miss")
EVENT_COUNTS = (120, 120, 120, 60, 30, 30, 30)
EXPECTED_BLOCK_EVENTS = 510


class AuditError(ValueError):
    """Raised when published score JSON is internally inconsistent."""


def _read_scores(path: Path, plant: str, expected_extras: int) -> tuple[np.ndarray, dict[str, Any]]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise AuditError(f"Cannot read score JSON {path}: {exc}") from exc

    if not isinstance(payload, dict) or "v2" not in payload:
        raise AuditError(f"{path} has no v2 reader score")
    score = payload["v2"]
    if not isinstance(score, dict):
        raise AuditError(f"{path}: v2 score must be a JSON object")
    raw = score.get("confusion")
    if not isinstance(raw, list) or len(raw) != 8 or any(not isinstance(row, list) or len(row) != 8 for row in raw):
        raise AuditError(f"{path}: confusion must be an 8 x 8 matrix")
    if any(type(value) is not int or value < 0 for row in raw for value in row):
        raise AuditError(f"{path}: confusion cells must be non-negative integers")

    matrix = np.asarray(raw, dtype=np.int64)
    row_totals = matrix.sum(axis=1)
    event_row_totals = tuple(int(value) for value in row_totals[1:])
    extras = int(row_totals[0])
    if event_row_totals != EVENT_COUNTS:
        raise AuditError(
            f"{plant}: scheduled-class row totals {event_row_totals} do not match {EVENT_COUNTS}"
        )
    if sum(event_row_totals) != EXPECTED_BLOCK_EVENTS or score.get("events") != EXPECTED_BLOCK_EVENTS:
        raise AuditError(f"{plant}: event rows or score total do not equal {EXPECTED_BLOCK_EVENTS}")
    if extras != expected_extras or score.get("extras") != expected_extras:
        raise AuditError(
            f"{plant}: extra row/score total {extras}/{score.get('extras')} "
            f"does not match expected {expected_extras}"
        )
    if int(matrix[0, 0]) != 0:
        raise AuditError(f"{plant}: an extra declaration cannot occupy the Miss column")

    detected = int(matrix[1:, 1:].sum())
    misses = int(matrix[1:, 0].sum())
    family = int(sum(matrix[code, code] for code in range(1, 8)))
    by_family = score.get("by_family")
    if not isinstance(by_family, dict):
        raise AuditError(f"{plant}: v2 score has no per-family counts")
    for code, expected_events in enumerate(EVENT_COUNTS, start=1):
        family_score = by_family.get(str(code))
        if not isinstance(family_score, dict):
            raise AuditError(f"{plant}: missing by_family entry for code {code}")
        if family_score.get("events") != expected_events:
            raise AuditError(f"{plant}: by_family[{code}].events does not match its confusion row")
        if int(matrix[code, 1:].sum()) != family_score.get("detected"):
            raise AuditError(f"{plant}: confusion row {code} detected count disagrees with score JSON")
        if int(matrix[code, code]) != family_score.get("family"):
            raise AuditError(f"{plant}: confusion diagonal {code} disagrees with correct-family count")

    if detected != score.get("detected"):
        raise AuditError(f"{plant}: detected total {detected} disagrees with score JSON")
    if misses != score.get("unresolved_events"):
        raise AuditError(f"{plant}: Miss column total {misses} disagrees with unresolved_events")
    if family != score.get("family"):
        raise AuditError(f"{plant}: diagonal total {family} disagrees with correct-family score")
    if score.get("quiet_extras") != 0:
        raise AuditError(f"{plant}: expected zero quiet-stream extras, got {score.get('quiet_extras')}")

    # Apply the same display permutation to both axes: raw rows [1..7,0]
    # and raw columns [1..7,0]. Keeping this explicit prevents the extra and
    # miss bins from being transposed or silently omitted.
    visible = matrix[np.ix_(DISPLAY_ORDER, DISPLAY_ORDER)]
    return visible, score


def load_and_validate() -> list[tuple[dict[str, Any], np.ndarray, dict[str, Any]]]:
    panels = []
    for config in PLANTS:
        visible, score = _read_scores(config["path"], config["name"], config["expected_extras"])
        panels.append((config, visible, score))
    return panels


def _text_color(color: tuple[float, float, float]) -> str:
    red, green, blue = color
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return "#ffffff" if luminance < 0.48 else "#153b50"


def render(panels: list[tuple[dict[str, Any], np.ndarray, dict[str, Any]]], output: Path) -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.linewidth": 0.65,
            "xtick.major.width": 0.55,
            "ytick.major.width": 0.55,
            "pdf.fonttype": 42,
            "savefig.transparent": False,
        }
    )
    fig, axes = plt.subplots(1, 2, figsize=(7.05, 3.25), constrained_layout=False)
    fig.subplots_adjust(left=0.09, right=0.995, top=0.87, bottom=0.19, wspace=0.38)
    fig.suptitle(
        "Step-arbitrated reduced-model observer",
        x=0.5,
        y=0.98,
        fontsize=9.0,
        fontweight="bold",
        color="#153b50",
    )

    cmap = LinearSegmentedColormap.from_list(
        "ieee_observer", ["#ffffff", "#e2edf2", "#81b2c5", "#28637d", "#143e57"]
    )
    for ax, (config, matrix, _score) in zip(axes, panels, strict=True):
        row_totals = matrix.sum(axis=1)
        fractions = np.divide(
            matrix,
            row_totals[:, None],
            out=np.zeros_like(matrix, dtype=float),
            where=row_totals[:, None] != 0,
        )
        image = ax.imshow(fractions, cmap=cmap, vmin=0.0, vmax=1.0, interpolation="nearest")
        ax.set_aspect("equal", adjustable="box")
        ax.set_xticks(np.arange(8), labels=DISPLAY_LABELS, rotation=42, ha="right", rotation_mode="anchor")
        ylabels = ("Fault", "Line", "Torque", "Load", "Lost", "Mixed", "Bias", "Extra")
        ax.set_yticks(np.arange(8), labels=ylabels)
        ax.tick_params(axis="both", length=0, pad=2, labelsize=8.3)
        ax.set_xlabel("Delivered class", labelpad=1, fontsize=8.5)
        ax.set_title(
            f"{config['panel']}  |  {config['expected_extras']} extras",
            loc="center",
            pad=5,
            fontsize=8.5,
            fontweight="bold",
            color="#153b50",
        )
        for spine in ax.spines.values():
            spine.set_color("#8299a5")
            spine.set_linewidth(0.65)
        ax.set_xticks(np.arange(-0.5, 8, 1), minor=True)
        ax.set_yticks(np.arange(-0.5, 8, 1), minor=True)
        ax.grid(which="minor", color="#d5e0e5", linewidth=0.45)
        ax.tick_params(which="minor", bottom=False, left=False)
        ax.set_axisbelow(False)

        for row in range(8):
            denominator = int(row_totals[row])
            for col in range(8):
                count = int(matrix[row, col])
                if count == 0:
                    continue
                shade = to_rgb(cmap(float(fractions[row, col])))
                ax.text(
                    col,
                    row,
                    str(count),
                    ha="center",
                    va="center",
                    fontsize=8.8,
                    fontweight="bold" if row == col and row < 7 else "normal",
                    color=_text_color(shade),
                )
        # Thin cell borders are drawn above the image and below annotations.
        ax.grid(which="minor", color="#d5e0e5", linewidth=0.45)

    axes[0].set_ylabel("Scheduled class", labelpad=3, fontsize=8.5)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        output,
        format="pdf",
        metadata={
            "Title": "Primary seven-class confusion matrices, step-arbitrated observer",
            "Subject": "Row-normalized counts for reduced-model and ANDES transfer panels",
            "CreationDate": None,
            "ModDate": None,
        },
    )
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate JSON totals without rendering")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="destination PDF path")
    args = parser.parse_args()

    try:
        panels = load_and_validate()
    except AuditError as exc:
        parser.error(str(exc))

    for config, _matrix, score in panels:
        print(
            f"{config['name']}: validated {score['events']} events, "
            f"{score['extras']} extras, {score['detected']} detected, "
            f"{score['family']} correct classes; raw-to-visible permutation verified"
        )
    if args.check:
        print("Check passed; no figure rendered.")
        return 0

    render(panels, args.output)
    print(f"Rendered {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
