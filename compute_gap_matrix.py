"""
Per-district, per-issue-date "miss gap" matrix for the onset forecast
progression data (onset_message_progression.csv), evaluating each of the
ten forecasts issued on 12-May, 19-May, 26-May, 1-Jun, 9-Jun, 16-Jun,
23-Jun, 30-Jun, 7-Jul, and 14-Jul SEPARATELY (unlike
compute_metrics_progression.py, which pools them into per-category
MR/FAR/CSI).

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
    week4+later  : day 29 .. open-ended

Optional filters (same as compute_metrics_progression.py, all default off,
combinable):
  --chirps_after_may     keep only rows where observed_after_may == TRUE
  --enacts_after_may     keep only rows where enacts_may == TRUE
  --chirps_after_may15   keep only rows where chirps_observed is after
                          May 15 (i.e. May 16 onward) -- a finer-grained cutoff
                          than --chirps_after_may, applied directly to the
                          date rather than a precomputed boolean column
  --max_p25_p75_diff N   keep only rows where the p25_p75_chirps_minus_enacts
                          range (format '-35 .. -1') has absolute width <= N,
                          e.g. '-35 .. -1' -> |-35 - (-1)| = 34. Blank or
                          unparseable cells (e.g. '#ERROR!') are excluded.
  --no_stop_after_hit    DIAGNOSTIC: disable the stop-after-hit rule above --
                          evaluate every issue-date column independently,
                          even after an earlier hit. Off by default so
                          nothing currently generated changes; kept
                          consistent with compute_metrics_progression.py's
                          own --no_stop_after_hit.
  --woredas_output PATH  also write a CSV (adm3_pcode, adm3_name) listing
                          every district with at least one evaluated
                          (non-blank) cell under the current filters. Off by
                          default.
"""
import argparse

import numpy as np
import pandas as pd

INPUT_CSV = "onset_message_progression.csv"
# chronological order matters here: compute_row_values below walks this list
# IN ORDER to apply the stop-after-hit rule, it does not re-sort by the
# actual parsed issue date. Keep any new issue-date columns inserted in
# their correct calendar position (not just appended) or the stop-after-hit
# truncation will silently walk dates out of order.
ISSUE_COLUMNS = ["12-May", "19-May", "26-May", "1-Jun", "9-Jun", "16-Jun", "23-Jun", "30-Jun", "7-Jul", "14-Jul"]
YEAR = 2026

# the full one-month forecast horizon (union of all 5 week categories' spans),
# used only for scoring an 'uncertain' issuance -- see is_uncertain_miss below
GENERAL_WINDOW_DAYS = 28

WEEK_WINDOWS = {
    "week1":       (0, 7),
    "week1+week2": (0, 14),
    "week2+week3": (8, 21),
    "week3+week4": (15, 28),
    "week4+later": (29, None),
}


def forecast_window(category, issue_date):
    """Return (start, end) Timestamps for what `category` claims, given the
    issue date it was forecast on. dmax=None ('week4+later', no upper bound)
    is represented as pd.Timestamp.max directly rather than issue_date + a
    large Timedelta -- adding a large enough offset to overflow the funnel
    of realistic issue dates (e.g. 100000 days) can silently overflow
    pandas' underlying int64 nanosecond timestamp arithmetic on some pandas
    versions/platforms, raising OutOfBoundsDatetime or (worse) wrapping to a
    garbage date. Assigning Timestamp.max directly is exact and involves no
    arithmetic, so there's nothing to overflow."""
    dmin, dmax = WEEK_WINDOWS[category]
    start = issue_date + pd.Timedelta(days=dmin)
    end = pd.Timestamp.max if dmax is None else issue_date + pd.Timedelta(days=dmax)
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


def parse_p25_p75_range_width(series):
    """p25_p75_chirps_minus_enacts holds strings like '-35 .. -1' or
    '-16 .. +2' (two signed integers separated by ' .. '). Returns the
    absolute width between the two numbers (e.g. '-35 .. -1' -> |-35 - (-1)|
    = 34). Blank cells and malformed values (e.g. the literal '#ERROR!' seen
    in this dataset) become NaN via str.extract's no-match behavior, same as
    a missing value -- rows with NaN width are excluded by <= comparisons
    downstream, same as the other filters exclude their missing rows."""
    extracted = series.str.extract(r"^\s*([+-]?\d+)\s*\.\.\s*([+-]?\d+)\s*$")
    lo = pd.to_numeric(extracted[0], errors="coerce")
    hi = pd.to_numeric(extracted[1], errors="coerce")
    return (lo - hi).abs()


def load_data(path, chirps_after_may=False, enacts_after_may=False, chirps_after_may15=False,
              max_p25_p75_diff=None):
    df = pd.read_csv(path)
    df["observed_after_may"] = parse_bool_column(df["observed_after_may"])
    df["enacts_may"] = parse_bool_column(df["enacts_may"])
    df["chirps_observed"] = pd.to_datetime(df["chirps_observed"], errors="coerce")

    if chirps_after_may:
        df = df[df["observed_after_may"] == True].copy()  # noqa: E712
    if enacts_after_may:
        df = df[df["enacts_may"] == True].copy()  # noqa: E712
    if chirps_after_may15:
        # exclusive of May 15 itself -- keeps May 16 onward. Unlike
        # chirps_after_may, there's no precomputed boolean column for this
        # cutoff, so it's applied directly against the parsed date; a
        # missing chirps_observed (NaT) compares as False and is excluded,
        # same as the other two filters exclude their missing/NaN rows.
        df = df[df["chirps_observed"] > pd.Timestamp(year=YEAR, month=5, day=15)].copy()
    if max_p25_p75_diff is not None:
        width = parse_p25_p75_range_width(df["p25_p75_chirps_minus_enacts"])
        df = df[width <= max_p25_p75_diff].copy()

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
    if (label != "uncertain" or pd.isna(row["chirps_observed"])
            or pd.isna(row["days_to_add_min"]) or pd.isna(row["days_to_add_max"])):
        return False
    issue_date = pd.to_datetime(f"{issue_col}-{YEAR}", format="%d-%b-%Y")
    ref_start = row["chirps_observed"] + pd.Timedelta(days=row["days_to_add_min"])
    ref_end = row["chirps_observed"] + pd.Timedelta(days=row["days_to_add_max"])
    w_start = issue_date
    w_end = issue_date + pd.Timedelta(days=GENERAL_WINDOW_DAYS)
    return ranges_overlap(ref_start, ref_end, w_start, w_end)


def compute_cell(row, issue_col):
    label = row[issue_col]
    if (pd.isna(label) or label == "uncertain" or pd.isna(row["chirps_observed"])
            or pd.isna(row["days_to_add_min"]) or pd.isna(row["days_to_add_max"])):
        # days_to_add_min/max missing while chirps_observed is present does
        # happen in this dataset (~27 districts) -- without this check,
        # pd.Timedelta(days=NaN) below raises ValueError instead of just
        # leaving the cell unevaluated, same as a missing chirps_observed
        # already does.
        return np.nan

    issue_date = pd.to_datetime(f"{issue_col}-{YEAR}", format="%d-%b-%Y")
    ref_start = row["chirps_observed"] + pd.Timedelta(days=row["days_to_add_min"])
    ref_end = row["chirps_observed"] + pd.Timedelta(days=row["days_to_add_max"])
    win_start, win_end = forecast_window(label, issue_date)
    return signed_gap_days(ref_start, ref_end, win_start, win_end)


def compute_row_values(row, issue_columns=None, stop_after_hit=True):
    """Evaluate every issue-date column for this district IN CHRONOLOGICAL
    ORDER, stopping after the first hit: once some issue date scores 0 (its
    claimed window overlapped the reference band), every later issue date
    for this same district is excluded entirely (np.nan), regardless of
    what forecast label it holds -- there's no reason to keep scoring
    re-forecasts issued after the onset was already correctly bracketed.
    Returns {issue_col: value_or_nan}.

    Pass stop_after_hit=False to disable this and evaluate every issue-date
    column independently, regardless of any earlier hit -- a diagnostic
    mode, e.g. to see a category (like week3+week4) that in this dataset
    never happens to be the FIRST forecast issued for any district, so
    normally always gets truncated away before it's ever scored."""
    if issue_columns is None:
        issue_columns = ISSUE_COLUMNS
    values = {}
    hit_seen = False
    for col in issue_columns:
        if stop_after_hit and hit_seen:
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
    parser.add_argument("--chirps_after_may15", action="store_true",
                         help="Restrict to rows where chirps_observed is after May 15 (May 16 onward).")
    parser.add_argument(
        "--max_p25_p75_diff", type=float, default=None, metavar="N",
        help=(
            "Restrict to rows where the p25_p75_chirps_minus_enacts range "
            "(format '-35 .. -1') has absolute width <= N. E.g. with "
            "--max_p25_p75_diff 14: '-35 .. -1' has width |-35 - (-1)| = 34 "
            "> 14, so it's dropped; '-10 .. +2' has width |-10 - 2| = 12 <= "
            "14, so it's kept. Blank or unparseable cells (e.g. '#ERROR!') "
            "are excluded, same as a value that fails the threshold. Off by "
            "default (no filtering on this column)."
        ),
    )
    parser.add_argument("--no_stop_after_hit", action="store_true",
                         help="DIAGNOSTIC: evaluate every issue-date column independently, ignoring the stop-after-hit rule.")
    parser.add_argument("--input", default=INPUT_CSV, help=f"Input CSV (default: {INPUT_CSV}).")
    parser.add_argument("--output", default="progression_gap_matrix.csv",
                         help="Output CSV (default: progression_gap_matrix.csv).")
    parser.add_argument(
        "--woredas_output", default=None, metavar="PATH",
        help=(
            "Optional: also write a CSV (columns adm3_pcode, adm3_name) listing "
            "every district that was actually EVALUATED under the current filters "
            "-- i.e. has at least one non-blank value across the issue-date "
            "columns (so a district present in the input but with no forecast, "
            "or no chirps_observed on file, or entirely filtered out, is NOT "
            "listed). Off by default."
        ),
    )
    return parser.parse_args()


def main():
    args = parse_args()
    df = load_data(args.input, args.chirps_after_may, args.enacts_after_may, args.chirps_after_may15,
                    max_p25_p75_diff=args.max_p25_p75_diff)
    stop_after_hit = not args.no_stop_after_hit

    out = df[["woreda_pcode", "woreda_name"]].copy()
    row_values = df.apply(lambda row: compute_row_values(row, stop_after_hit=stop_after_hit), axis=1)
    for col in ISSUE_COLUMNS:
        # nullable "Int64" (capital I) keeps blanks as blank while writing
        # whole numbers (no trailing ".0") for every computed cell
        out[col] = row_values.apply(lambda d, c=col: d[c]).astype("Int64")

    out["average"] = out[ISSUE_COLUMNS].mean(axis=1, skipna=True)

    out.to_csv(args.output, index=False)
    print(out.to_string(index=False, max_rows=20))
    print(f"\n... {len(out)} districts total. Saved: {args.output}")

    if args.woredas_output:
        evaluated = out[out[ISSUE_COLUMNS].notna().any(axis=1)]
        woredas = evaluated[["woreda_pcode", "woreda_name"]].rename(
            columns={"woreda_pcode": "adm3_pcode", "woreda_name": "adm3_name"}
        )
        woredas.to_csv(args.woredas_output, index=False)
        print(f"Saved: {args.woredas_output} ({len(woredas)} districts with at least one evaluated cell)")


if __name__ == "__main__":
    main()
