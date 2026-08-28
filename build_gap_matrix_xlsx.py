"""
Builds a formatted, color-coded .xlsx version of the per-district,
per-issue-date gap matrix (see compute_gap_matrix.py for the underlying
signed-gap calculation, which this script reuses directly).

Cell meaning, UP TO AND INCLUDING each district's first hit (12-May / 19-May
/ 26-May / 1-Jun / 9-Jun / 16-Jun / 23-Jun / 30-Jun / 7-Jul / 14-Jul
columns) -- these are the cells compute_row_values actually evaluates
before the stop-after-hit rule kicks in:
    0            HIT       -- soft green fill
    negative N   TOO EARLY -- soft blue fill  (forecast window ended before
                              the true-onset reference band began)
    positive N   TOO LATE  -- soft red fill   (forecast window began after
                              the true-onset reference band ended)
    (no committed category was issued here -- 'uncertain' or no forecast at
    all -- so there's no gap value to show; these blank-value cells are
    still colored, using a separate two-color scale so they read as
    secondary to the primary hit/early/late colors):
    MISS         -- soft yellow fill, no value. Specifically: the label
                    issued there is 'uncertain' (no committed window) AND
                    the true-onset reference band overlaps the FULL 4-week
                    forecast horizon (issue_date .. issue_date+28) -- i.e.
                    the message declined to commit, but the onset really was
                    capturable somewhere in that window.
    everything else -- light grey fill. Covers an 'uncertain' cell whose
                    reference band does NOT overlap the 4-week horizon
                    (correctly non-committal), or no forecast issued at all.

AFTER the first hit: nothing is evaluated or shown -- no fill, no value.
Once a district's onset has been correctly bracketed, later re-forecasts
aren't scored (matches compute_gap_matrix.compute_row_values exactly).

Only green/blue/red cells ever carry a numeric value; yellow and grey cells
are always blank (no gap to measure), so the "average" column reflects only
real committed-category gaps.

Pass --categories to highlight only a subset of the 5 week categories,
comma-separated (e.g. --categories week1,week1+week2). Default is all 5
(unchanged behavior). A cell whose own committed category ISN'T selected is
blanked out exactly like a post-hit cell -- no value, no fill -- so it reads
as outside the current view. This only affects WEEK categories: 'uncertain'
and no-forecast cells keep their usual yellow/grey treatment regardless of
--categories. Since Excel's AVERAGE() skips blank cells automatically, the
"average" column then reflects only the selected categories' gaps with no
further changes needed. Note this does NOT change the stop-after-hit point
-- that's still computed from the district's FULL message history (any
category), so the matrix stays visually consistent with the unfiltered one;
only DISPLAY is restricted to the selected categories.

Pass --no_stop_after_hit (DIAGNOSTIC, off by default) to disable the
stop-after-hit rule: every issue-date column is evaluated independently,
even ones after a district's real first hit -- so a category that never
happens to be a district's FIRST forecast (e.g. week3+week4) can actually
be seen colored, instead of always falling in the blank post-hit region.

Usage: same flags as compute_gap_matrix.py.
    python3 build_gap_matrix_xlsx.py --chirps_after_may
"""
import argparse

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from compute_gap_matrix import ISSUE_COLUMNS, INPUT_CSV, WEEK_WINDOWS, load_data, compute_row_values, is_uncertain_miss

WEEK_CATEGORIES = list(WEEK_WINDOWS.keys())

FONT = "Calibri"

# soft, modern, PowerPoint-style palette -- applied as STATIC per-cell fills
# (not Excel conditional-formatting rules) so the pre-hit and post-hit
# regions can use two different color scales without their rules colliding.
FILL_HIT = PatternFill("solid", fgColor="C6EFCE")       # soft green
FONT_HIT = Font(name=FONT, color="1E6B3C")
FILL_EARLY = PatternFill("solid", fgColor="DCE6F1")     # soft blue
FONT_EARLY = Font(name=FONT, color="1F4E78")
FILL_LATE = PatternFill("solid", fgColor="FADBD8")      # soft red
FONT_LATE = Font(name=FONT, color="922B21")

FILL_MISS = PatternFill("solid", fgColor="FFF2B2")      # soft yellow (pre-hit 'uncertain' miss)
FONT_MISS = Font(name=FONT, color="7F6000")
FILL_OTHER = PatternFill("solid", fgColor="E7E6E6")     # light grey (pre-hit, everything else blank)
FONT_OTHER = Font(name=FONT, color="595959")

HEADER_FILL = PatternFill("solid", fgColor="3B3F58")    # muted slate navy
HEADER_FONT = Font(name=FONT, bold=True, color="FFFFFF")


def build_workbook(df, output_path, stop_after_hit=True, categories=None):
    if categories is None:
        categories = WEEK_CATEGORIES
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "gap_matrix"

    headers = ["woreda_pcode", "woreda_name"] + ISSUE_COLUMNS + ["average"]
    for j, h in enumerate(headers, start=1):
        c = ws.cell(row=1, column=j, value=h)
        c.font = HEADER_FONT
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center")

    n = len(df)
    issue_col_letters = [get_column_letter(3 + i) for i in range(len(ISSUE_COLUMNS))]

    for i, (_, row) in enumerate(df.iterrows(), start=2):
        ws.cell(row=i, column=1, value=row["woreda_pcode"]).font = Font(name=FONT)
        ws.cell(row=i, column=2, value=row["woreda_name"]).font = Font(name=FONT)

        row_vals = compute_row_values(row, stop_after_hit=stop_after_hit)
        # index (within ISSUE_COLUMNS) of this district's first hit, if any --
        # everything at or before it is the evaluated region (green/blue/red
        # for a real category, yellow/grey for a blank 'uncertain'/no-forecast
        # cell); everything strictly after it is left entirely blank -- UNLESS
        # stop_after_hit=False, in which case every cell is always evaluated
        # and this post-hit blanking never applies.
        hit_idx = next((k for k, c in enumerate(ISSUE_COLUMNS) if row_vals[c] == 0), None)

        for j, col in enumerate(ISSUE_COLUMNS, start=3):
            k = j - 3
            cell = ws.cell(row=i, column=j)
            cell.alignment = Alignment(horizontal="center")

            if stop_after_hit and hit_idx is not None and k > hit_idx:
                # after the actual hit: nothing more to evaluate or show
                cell.font = Font(name=FONT)
                continue

            label = row[col]
            if pd.notna(label) and label in WEEK_CATEGORIES and label not in categories:
                # this row's own committed week category wasn't selected --
                # blank it out exactly like a post-hit cell (no value, no
                # fill). 'uncertain'/no-forecast cells are untouched by this
                # check since they're not in WEEK_CATEGORIES to begin with.
                cell.font = Font(name=FONT)
                continue

            val = row_vals[col]  # real category's signed gap, or NaN for uncertain/blank
            if val == val:  # not NaN -- a real, committed category
                cell.value = int(val)
                if val == 0:
                    cell.fill, cell.font = FILL_HIT, FONT_HIT
                elif val < 0:
                    cell.fill, cell.font = FILL_EARLY, FONT_EARLY
                else:
                    cell.fill, cell.font = FILL_LATE, FONT_LATE
            else:
                # 'uncertain' or no forecast -- never a numeric value, and
                # only reached here pre-hit (post-hit is handled above)
                if is_uncertain_miss(row, col):
                    cell.fill, cell.font = FILL_MISS, FONT_MISS
                else:
                    cell.fill, cell.font = FILL_OTHER, FONT_OTHER

        avg_range = f"{issue_col_letters[0]}{i}:{issue_col_letters[-1]}{i}"
        avg_cell = ws.cell(row=i, column=3 + len(ISSUE_COLUMNS), value=f"=IFERROR(AVERAGE({avg_range}),\"\")")
        avg_cell.font = Font(name=FONT)
        avg_cell.number_format = "0.0"
        avg_cell.alignment = Alignment(horizontal="center")

    last_row = n + 1
    widths = [14, 26] + [10] * len(ISSUE_COLUMNS) + [10]
    for col_idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = w
    ws.freeze_panes = "A2"

    # legend
    legend_row = last_row + 2
    ws.cell(row=legend_row, column=1, value="Legend:").font = Font(name=FONT, bold=True)
    legend_items = [
        ("0 = hit", FILL_HIT, FONT_HIT),
        ("negative = forecast too early", FILL_EARLY, FONT_EARLY),
        ("positive = forecast too late (delayed)", FILL_LATE, FONT_LATE),
        ("before the hit, 'uncertain' but truth was within the 4-week window = miss (no value)", FILL_MISS, FONT_MISS),
        ("before the hit, everything else blank (uncertain that stayed outside 4wk, or no forecast) (no value)", FILL_OTHER, FONT_OTHER),
    ]
    for k, (label, fill, font) in enumerate(legend_items):
        c = ws.cell(row=legend_row + 1 + k, column=1, value=label)
        c.fill = fill
        c.font = font

    wb.save(output_path)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--chirps_after_may", action="store_true")
    parser.add_argument("--enacts_after_may", action="store_true")
    parser.add_argument("--chirps_after_may15", action="store_true",
                         help="Restrict to rows where chirps_observed is after May 15 (May 16 onward).")
    parser.add_argument(
        "--max_p25_p75_diff", type=float, default=None, metavar="N",
        help=(
            "Restrict to rows where the p25_p75_chirps_minus_enacts range "
            "(format '-35 .. -1') has absolute width <= N. Blank/unparseable "
            "cells are excluded. Off by default."
        ),
    )
    parser.add_argument("--no_stop_after_hit", action="store_true",
                         help="DIAGNOSTIC: evaluate every issue-date column independently, ignoring the stop-after-hit rule.")
    parser.add_argument(
        "--categories", default=",".join(WEEK_CATEGORIES),
        help=(
            "Comma-separated subset of " + ", ".join(WEEK_CATEGORIES) + " to "
            "highlight. Default (all 5): unchanged behavior. A cell whose own "
            "committed category isn't selected is blanked out (no value, no "
            "fill) like a post-hit cell; 'uncertain'/no-forecast cells are "
            "unaffected. The stop-after-hit point itself is unaffected too -- "
            "still computed from the district's full message history."
        ),
    )
    parser.add_argument("--input", default=INPUT_CSV)
    parser.add_argument("--output", default="progression_gap_matrix.xlsx")
    return parser.parse_args()


def main():
    args = parse_args()
    requested = [c.strip() for c in args.categories.split(",") if c.strip()]
    unknown = [c for c in requested if c not in WEEK_CATEGORIES]
    if unknown:
        raise SystemExit(
            f"Unknown categor{'y' if len(unknown) == 1 else 'ies'} in --categories: "
            f"{', '.join(unknown)}. Valid options: {', '.join(WEEK_CATEGORIES)}"
        )
    if not requested:
        raise SystemExit("--categories must include at least one category.")

    df = load_data(args.input, args.chirps_after_may, args.enacts_after_may, args.chirps_after_may15,
                    max_p25_p75_diff=args.max_p25_p75_diff)
    build_workbook(df, args.output, stop_after_hit=not args.no_stop_after_hit, categories=requested)
    print(f"Saved: {args.output} ({len(df)} districts)")


if __name__ == "__main__":
    main()
