"""
Per-district, per-issue-date "miss gap" matrix for the onset forecast
progression data (onset_message_progression.csv), evaluating each of the
seven forecasts issued on 1-Jun, 9-Jun, 16-Jun, 23-Jun, 30-Jun, 7-Jul, and
14-Jul SEPARATELY (unlike compute_metrics_progression.py, which pools them
into per-category MR/FAR/CSI).

For each (district, issue date) cell, evaluated IN CHRONOLOGICAL ORDER per
district (see compute_row_values -- this is the "stop after hit" rule):
    0              the forecast's claimed window overlaps the reference band
                   around chirps_observed (a "hit")
    +N days (late) the forecast's window comes ENTIRELY AFTER the reference
                   band -- the true onset (band) had already passed before
                   the forecast's claimed window even began. N is the gap
                   between the reference band's end and the window's start.
    -N days (early) the forecast's window comes ENTIRELY BEFORE the
                   reference band -- the forecast's claimed window was over
                   before the true onset band began. N is the gap between
                   the window's end and the reference band's start.
    blank          not evaluated: no forecast issued, forecast was
                   'uncertain', chirps_observed is missing, OR an earlier
                   issue date for this same district already scored a hit
                   (once a district hits, every later issue date is excluded
                   entirely -- there's nothing left to re-forecast)

An "average" column is appended: each row's mean across whichever of the
issue-date columns have a value (blank cells are skipped, same as pandas'
default row-mean behavior).

Reference band = [chirps_observed + days_to_add_min, chirps_observed +
days_to_add_max]. Forecast window per category, relative to its own issue
date (see WEEK_WINDOWS below -- this convention isn't stated in the source
file, so it's this script's assumption; keep it consistent with
compute_metrics_progression.py unless told otherwise):
    week1        : day 0  .. day 7
    week1+week2  : day 0  .. day 14
    week2+week3  : day 8  .. day 21
    week3+week4  : day 15 .. day 28
    week4+later  : day 22 .. open-ended

Optional filters (same as compute_metrics_progression.py, both default off,
combinable):
  --chirps_after_may   keep only rows where observed_after_may == TRUE
  --enacts_after_may   keep only rows where enacts_may == TRUE
"""
import argparse

import numpy as np
import pandas as pd

INPUT_CSV = "onset_message_progression.csv"
ISSUE_COLUMNS = ["1-Jun", "9-Jun", "16-Jun", "23-Jun", "30-Jun", "7-Jul", "14-Jul"]
YEAR = 2026
OPEN_ENDED = pd.Timedelta(days=100000)  # stand-in for "no upper bound"

# the full one-month forecast horizon (union of all 5 week categories' spans),
# used only for scoring an 'uncertain' issuance -- see is_uncertain_miss below
GENERAL_WINDOW_DAYS = 28

WEEK_WINDOWS = {
    "week1":       (0, 7),
    "week1+week2": (0, 14),
    "week2+week3": (8, 21),
    "week3+week4": (15, 28),
    "week4+later": (22, None),
}


def forecast_window(category, issue_date):
    """Return (start, end) Timestamps for what `category` claims, given the
    issue date it was forecast on."""
    dmin, dmax = WEEK_WINDOWS[category]
    start = issue_date + pd.Timedelta(days=dmin)
    end = issue_date + OPEN_ENDED if dmax is None else issue_date + pd.Timedelta(days=dmax)
    return start, end


def signed_gap_days(ref_start, ref_end, win_start, win_end):
    """0 if the closed intervals [ref_start, ref_end] (reference band) and
    [win_start, win_end] (forecast's claimed window) overlap. Otherwise a
    signed day count: positive if the forecast's window is entirely AFTER
    the reference band (forecast was late), negative if entirely BEFORE it
    (forecast was early)."""
    if win_start > ref_end:          # forecast window starts after truth ends -> late
        return (win_start - ref_end).days
    if win_end < ref_start:          # forecast window ends before truth begins -> early
        return (win_end - ref_start).days
    return 0                        # they overlap -> hit


def parse_bool_column(series):
    """observed_after_may / enacts_may hold the strings 'TRUE' / 'FALSE' /
    '#VALUE!'. Map to real booleans; '#VALUE!' becomes NaN."""
    return series.map({"TRUE": True, "FALSE": False}).astype("boolean")


def load_data(path, chirps_after_may=False, enacts_after_may=False):
    df = pd.read_csv(path)
    df["observed_after_may"] = parse_bool_column(df["observed_after_may"])
    df["enacts_may"] = parse_bool_column(df["enacts_may"])
    df["chirps_observed"] = pd.to_datetime(df["chirps_observed"], errors="coerce")

    if chirps_after_may:
        df = df[df["observed_after_may"] == True].copy()  # noqa: E712
    if enacts_after_may:
        df = df[df["enacts_may"] == True].copy()  # noqa: E712

    return df


def ranges_overlap(a_start, a_end, b_start, b_end):
    """True if closed intervals [a_start, a_end] and [b_start, b_end] share
    at least one day."""
    return max(a_start, b_start) <= min(a_end, b_end)


def is_uncertain_miss(row, issue_col):
    """True if 'uncertain' was issued at this (district, issue date) AND the
    true-onset reference band overlaps the FULL 4-week forecast horizon
    (issue_date .. issue_date+28, spanning all 5 week categories combined) --
    i.e. the message declined to commit to any window, but the onset was
    actually capturable somewhere within it. This is a different question
    from the signed-gap value computed by compute_cell (which only applies
    to a committed category); it's specifically about 'uncertain' cells."""
    label = row[issue_col]
    if label != "uncertain" or pd.isna(row["chirps_observed"]):
        return False
    issue_date = pd.to_datetime(f"{issue_col}-{YEAR}", format="%d-%b-%Y")
    ref_start = row["chirps_observed"] + pd.Timedelta(days=row["days_to_add_min"])
    ref_end = row["chirps_observed"] + pd.Timedelta(days=row["days_to_add_max"])
    w_start = issue_date
    w_end = issue_date + pd.Timedelta(days=GENERAL_WINDOW_DAYS)
    return ranges_overlap(ref_start, ref_end, w_start, w_end)


def compute_cell(row, issue_col):
    label = row[issue_col]
    if pd.isna(label) or label == "uncertain" or pd.isna(row["chirps_observed"]):
        return np.nan

    issue_date = pd.to_datetime(f"{issue_col}-{YEAR}", format="%d-%b-%Y")
    ref_start = row["chirps_observed"] + pd.Timedelta(days=row["days_to_add_min"])
    ref_end = row["chirps_observed"] + pd.Timedelta(days=row["days_to_add_max"])
    win_start, win_end = forecast_window(label, issue_date)
    return signed_gap_days(ref_start, ref_end, win_start, win_end)


def compute_row_values(row, issue_columns=None):
    """Evaluate every issue-date column for this district IN CHRONOLOGICAL
    ORDER, stopping after the first hit: once some issue date scores 0 (its
    claimed window overlapped the reference band), every later issue date
    for this same district is excluded entirely (np.nan), regardless of
    what forecast label it holds -- there's no reason to keep scoring
    re-forecasts issued after the onset was already correctly bracketed.
    Returns {issue_col: value_or_nan}."""
    if issue_columns is None:
        issue_columns = ISSUE_COLUMNS
    values = {}
    hit_seen = False
    for col in issue_columns:
        if hit_seen:
            values[col] = np.nan
            continue
        val = compute_cell(row, col)
        values[col] = val
        if val == 0:  # a real hit (not NaN -- NaN == 0 is False)
            hit_seen = True
    return values


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--chirps_after_may", action="store_true",
                         help="Restrict to rows where observed_after_may is TRUE.")
    parser.add_argument("--enacts_after_may", action="store_true",
                         help="Restrict to rows where enacts_may is TRUE.")
    parser.add_argument("--input", default=INPUT_CSV, help=f"Input CSV (default: {INPUT_CSV}).")
    parser.add_argument("--output", default="progression_gap_matrix.csv",
                         help="Output CSV (default: progression_gap_matrix.csv).")
    return parser.parse_args()


def main():
    args = parse_args()
    df = load_data(args.input, args.chirps_after_may, args.enacts_after_may)

    out = df[["woreda_pcode", "woreda_name"]].copy()
    row_values = df.apply(compute_row_values, axis=1)
    for col in ISSUE_COLUMNS:
        # nullable "Int64" (capital I) keeps blanks as blank while writing
        # whole numbers (no trailing ".0") for every computed cell
        out[col] = row_values.apply(lambda d, c=col: d[c]).astype("Int64")

    out["average"] = out[ISSUE_COLUMNS].mean(axis=1, skipna=True)

    out.to_csv(args.output, index=False)
    print(out.to_string(index=False, max_rows=20))
    print(f"\n... {len(out)} districts total. Saved: {args.output}")


if __name__ == "__main__":
    main()
