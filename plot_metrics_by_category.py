"""
Containment rate / MR / FAR / CSI by forecast category, read directly from a
metrics CSV produced by compute_metrics_progression.py (e.g.
progression_metrics_after_may.csv) -- no hardcoded numbers.

Categories plotted are whichever of the five week windows are actually
present as rows in the input CSV (no "uncertain" -- that label is always
excluded from this chart, even if its row is present):
    week1, week1+week2, week2+week3, week3+week4, week4+later

Since compute_metrics_progression.py's --categories/--siloed flags can now
produce a metrics CSV with FEWER than all 5 week categories (e.g.
--categories week1,week1+week2), this script no longer requires all 5 to be
present -- it plots whichever subset is there and prints a note listing any
that are missing, so a CSV generated with a category subset doesn't look
like a silent error. Passing a CSV with none of the 5 week categories is
still an error (nothing to plot).

For each category, from the CSV's own columns:
    containment_rate = of the times this category was issued, how often did
                        its own claimed window actually contain the truth?
    MR  (miss rate)          = misses / (hits + misses)
    FAR (false alarm ratio)  = false_alarms / (hits + false_alarms)
    CSI (critical success index) = hits / (hits + misses + false_alarms)

Usage:
    python3 plot_metrics_by_category.py
    python3 plot_metrics_by_category.py --input progression_metrics_unfiltered.csv --output mr_far_csi_unfiltered.png
"""
import argparse

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

DEFAULT_INPUT = "progression_metrics_after_may.csv"
CATEGORY_ORDER = ["week1", "week1+week2", "week2+week3", "week3+week4", "week4+later"]

# --- colorblind-safe palette: single hue (blue), dark -> light ---
# Distinguishable by lightness alone, so it stays readable under every type
# of color vision deficiency (which affects hue perception, not brightness).
# Validated as an ordinal ramp (monotone lightness, step gaps >= 0.06 L,
# light end clears 2:1 contrast on white): node validate_palette.js
# "#0d366b,#1c5cab,#3987e5,#86b6ef" --mode light --ordinal -> ALL PASS
COLOR_CONTAINMENT, COLOR_MR, COLOR_FAR, COLOR_CSI = "#0D366B", "#1C5CAB", "#3987E5", "#86B6EF"
INK, MUTED, GRID = "#0B0B0B", "#6B6B6B", "#E1E0D9"


def load_metrics(path):
    df = pd.read_csv(path).set_index("category")
    present = [c for c in CATEGORY_ORDER if c in df.index]
    missing = [c for c in CATEGORY_ORDER if c not in df.index]
    if not present:
        raise ValueError(
            f"Input CSV has none of the 5 week categories ({', '.join(CATEGORY_ORDER)}) -- "
            "nothing to plot. If this CSV was generated with --categories, check it included "
            "at least one week category."
        )
    if missing:
        print(f"Note: input CSV is missing {', '.join(missing)} -- plotting only {', '.join(present)}.")
    df = df.loc[present]
    return df


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", default=DEFAULT_INPUT, help=f"Metrics CSV (default: {DEFAULT_INPUT}).")
    parser.add_argument("--output", default="metrics_by_category.png", help="Output PNG path.")
    parser.add_argument("--title", default="Containment rate, MR, FAR, CSI by forecast category",
                         help="Chart title (default: 'Containment rate, MR, FAR, CSI by forecast category').")
    return parser.parse_args()


def main():
    args = parse_args()
    df = load_metrics(args.input)

    categories = list(df.index)
    containment = (df["containment_rate"] * 100).tolist()
    MR = (df["MR"] * 100).tolist()
    FAR = (df["FAR"] * 100).tolist()
    CSI = (df["CSI"] * 100).tolist()

    x = np.arange(len(categories))
    width = 0.19

    fig, ax = plt.subplots(figsize=(12, 6.5), dpi=200)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    series = [
        ("Containment rate", containment, COLOR_CONTAINMENT),
        ("MR (miss rate)", MR, COLOR_MR),
        ("FAR (false alarm ratio)", FAR, COLOR_FAR),
        ("CSI (critical success index)", CSI, COLOR_CSI),
    ]
    n = len(series)
    for i, (label, vals, color) in enumerate(series):
        offset = (i - (n - 1) / 2) * width
        bars = ax.bar(x + offset, vals, width, label=label, color=color, zorder=3)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.1f}%",
                     ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=INK)

    ax.set_xticks(x)
    ax.set_xticklabels(categories, fontsize=11)
    ax.set_ylim(0, 105)
    ax.set_ylabel("Percent", fontsize=10.5, color=MUTED)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)
    for spine in ["top", "right", "left"]:
        ax.spines[spine].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(axis="x", length=0)
    ax.tick_params(axis="y", colors=MUTED)

    ax.set_title(args.title, fontsize=15, fontweight="bold", loc="left")
    n_note = ", ".join(f"{c} n={int(df.loc[c, 'n_issued'])}" for c in categories)
    ax.text(0, 1.06, f"Sample sizes: {n_note}", transform=ax.transAxes, fontsize=9, color=MUTED)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=4, frameon=False, fontsize=10)

    plt.tight_layout()
    plt.savefig(args.output, facecolor="white", bbox_inches="tight")
    print(f"Saved: {args.output}")


if __name__ == "__main__":
    main()
