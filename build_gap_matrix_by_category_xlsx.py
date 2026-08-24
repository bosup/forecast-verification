"""
Builds a formatted .xlsx version of the per-district, per-issue-date signed
gap matrix (see compute_gap_matrix.py for the underlying date-window and
signed-gap math, which this script reuses directly) -- but instead of
coloring by hit/early/late, each evaluated cell is colored by WHICH FORECAST
CATEGORY (week window) was actually issued for that (district, issue date):

    week1          -- darkest blue    (claimed window closest to issue date)
    week1+week2    -- medium-dark blue
    week2+week3    -- medium blue
    week3+week4    -- light-medium blue
    week4+later    -- lightest blue   (claimed window farthest from issue date)

The numeric cell value is still the signed gap in days (0 = hit, negative =
forecast too early, positive = forecast too late) -- only the fill/font
color coding has changed, from outcome-based to category-based.

Covers all seven issue dates (1-Jun through 14-Jul), and once a district
scores a hit at some issue date, every later issue date for that district is
left blank (uncolored) rather than scored -- see
compute_gap_matrix.compute_row_values for the "stop after hit" rule.

Palette is a single-hue blue ordinal ramp (5 steps), validated with the
dataviz skill's ordinal-ramp check (lightness monotone, adjacent step gaps
>= 0.06 L, light end clears 2:1 contrast against a white surface, single
hue): steps 250/350/450/550/650 from the skill's sequential-blue ramp.

Usage: same flags as compute_gap_matrix.py.
    python3 build_gap_matrix_by_category_xlsx.py --chirps_after_may
"""
import argparse

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from compute_gap_matrix import ISSUE_COLUMNS, INPUT_CSV, WEEK_WINDOWS, load_data, compute_row_values

FONT = "Calibri"

# single-hue blue ordinal ramp, dark (closest to issue date) -> light
# (farthest from issue date). Validated: node validate_palette.js
# "#86b6ef,#5598e7,#2a78d6,#1c5cab,#104281" --mode light --ordinal -> ALL PASS
# (the validator checks the ramp itself, independent of which end is assigned
# to which category -- reversing the assignment below doesn't change that.)
CATEGORY_ORDER = ["week1", "week1+week2", "week2+week3", "week3+week4", "week4+later"]
CATEGORY_COLOR = {
    "week1":         ("104281", "FFFFFF"),  # darkest blue, white text
    "week1+week2":   ("1C5CAB", "FFFFFF"),  # medium-dark blue, white text
    "week2+week3":   ("2A78D6", "FFFFFF"),  # medium blue, white text
    "week3+week4":   ("5598E7", "10243D"),  # light-medium blue, dark navy text
    "week4+later":   ("86B6EF", "10243D"),  # lightest blue, dark navy text
}
HEADER_FILL = PatternFill("solid", fgColor="3B3F58")    # muted slate navy
HEADER_FONT = Font(name=FONT, bold=True, color="FFFFFF")


def category_label(row, issue_col, val):
    """Return the forecast category actually issued in this cell, or None if
    the cell wasn't evaluated -- either blank/'uncertain'/no chirps_observed,
    OR excluded by the stop-after-hit rule (an earlier issue date for this
    district already hit). `val` is this column's value from
    compute_row_values, so a cell gets a fill if and only if it also got a
    numeric gap value."""
    if val != val:  # NaN
        return None
    return row[issue_col]


def build_workbook(df, output_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "gap_matrix_by_category"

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

        row_vals = compute_row_values(row)
        for j, col in enumerate(ISSUE_COLUMNS, start=3):
            val = row_vals[col]
            cat = category_label(row, col, val)
            cell = ws.cell(row=i, column=j)
            if val == val:  # not NaN
                cell.value = int(val)
            if cat is not None:
                hexfill, hexfont = CATEGORY_COLOR[cat]
                cell.fill = PatternFill("solid", fgColor=hexfill)
                cell.font = Font(name=FONT, color=hexfont)
            else:
                cell.font = Font(name=FONT)
            cell.alignment = Alignment(horizontal="center")

        avg_range = f"{issue_col_letters[0]}{i}:{issue_col_letters[-1]}{i}"
        avg_cell = ws.cell(row=i, column=3 + len(ISSUE_COLUMNS), value=f"=IFERROR(AVERAGE({avg_range}),\"\")")
        avg_cell.font = Font(name=FONT)
        avg_cell.number_format = "0.0"
        avg_cell.alignment = Alignment(horizontal="center")

    widths = [14, 26] + [10] * len(ISSUE_COLUMNS) + [10]
    for col_idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = w
    ws.freeze_panes = "A2"

    # legend, ordered light -> dark to match the ramp's own reading order.
    # Each label is merged across columns A:E (rather than left in column A
    # alone) because LibreOffice's PDF export clips overflowing text at the
    # cell boundary instead of letting it spill into blank neighbor cells --
    # merging guarantees enough width regardless of that export quirk.
    last_row = n + 1
    legend_row = last_row + 2
    ws.merge_cells(start_row=legend_row, start_column=1, end_row=legend_row, end_column=5)
    ws.cell(row=legend_row, column=1, value="Legend (fill = forecast category issued):").font = Font(name=FONT, bold=True)
    for k, cat in enumerate(CATEGORY_ORDER):
        r = legend_row + 1 + k
        dmin, dmax = WEEK_WINDOWS[cat]
        span = f"day {dmin}+" if dmax is None else f"day {dmin}-{dmax}"
        hexfill, hexfont = CATEGORY_COLOR[cat]
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=5)
        for col in range(1, 6):
            cell = ws.cell(row=r, column=col)
            cell.fill = PatternFill("solid", fgColor=hexfill)
            cell.font = Font(name=FONT, color=hexfont)
        ws.cell(row=r, column=1, value=f"{cat}   ({span} from issue date)")
    note_row = legend_row + 1 + len(CATEGORY_ORDER) + 1
    ws.merge_cells(start_row=note_row, start_column=1, end_row=note_row, end_column=5)
    ws.cell(row=note_row, column=1,
            value="Cell values unchanged: 0 = hit, negative = forecast too early, positive = forecast too late.").font = \
        Font(name=FONT, italic=True, color="6B6B6B")

    wb.save(output_path)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--chirps_after_may", action="store_true")
    parser.add_argument("--enacts_after_may", action="store_true")
    parser.add_argument("--input", default=INPUT_CSV)
    parser.add_argument("--output", default="progression_gap_matrix_by_category.xlsx")
    return parser.parse_args()


def main():
    args = parse_args()
    df = load_data(args.input, args.chirps_after_may, args.enacts_after_may)
    build_workbook(df, args.output)
    print(f"Saved: {args.output} ({len(df)} districts)")


if __name__ == "__main__":
    main()
