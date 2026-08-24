"""
Onset forecast evaluation metrics — containment rate, MR, FAR, CSI — computed
from onset_message_progression.csv, across all seven forecasts issued on
1-Jun, 9-Jun, 16-Jun, 23-Jun, 30-Jun, 7-Jul, and 14-Jul.

DIFFERENCE FROM THE EARLIER MESSAGE_HISTORY ANALYSIS:
Instead of comparing the forecast directly to the single chirps_observed
date, a forecast is scored against a *tolerance band* of dates around
chirps_observed: [chirps_observed + days_to_add_min, chirps_observed +
days_to_add_max] (both columns are given per district in the CSV). A
forecast is a HIT if its own claimed date window overlaps that band by even
one day — not only if chirps_observed itself falls inside the window.

'uncertain' forecasts are NOT dropped: they're kept as ordinary rows, so
they remain eligible to count as a MISS for any of the 5 week categories
(the reference band overlapping that category's specific window even though
something else -- or nothing committed -- was actually forecast there).
'uncertain' never itself hits any category's window, so it never blocks a
category's containment_rate/hits.

'uncertain' ALSO gets its own row in the output, using a different question
than the 5 week categories (which each ask "did MY OWN specific window
overlap the truth"): did the message decline to commit (issue 'uncertain')
while the truth was still capturable somewhere in the FULL 4-week horizon
(issue_date .. issue_date+28, the union of all 5 week windows)? If so, that
row counts as a MISS for 'uncertain' (a real signal existed, but nothing
specific was said); otherwise it's a HIT (correctly non-committal, since the
truth genuinely wasn't imminent). 'uncertain' has no committed window of its
own, so 'false_alarms'/'FAR' aren't meaningful for it and are always 0/NaN --
see compute_gap_matrix.is_uncertain_miss for the shared boolean test, kept
consistent with the gap matrix's yellow/grey post-hit coloring.

STOP-AFTER-HIT (kept consistent with compute_gap_matrix.py): each district's
issue dates are walked in chronological order, and once one of them hits
(its own claimed window overlaps the reference band), every later issue date
for that same district is dropped entirely -- it contributes to no
category's hits, misses, or false_alarms, exactly like the corresponding
cells are left blank in the gap matrix. Without this, the two deliverables
would score the same underlying data differently. An 'uncertain' issuance
never counts as a hit for this purpose (it has no committed window), so it
never itself stops a district's sequence.

Pass --chirps_after_may to additionally restrict to districts where the
observed_after_may column is TRUE (observed onset falls after May). Rows
where that column is FALSE, or is the literal Excel error string "#VALUE!"
(no observed onset on file at all), are excluded when the flag is set.

Pass --enacts_after_may to additionally restrict to districts where the
enacts_may column is TRUE (same TRUE/FALSE/"#VALUE!" string format). The two
flags are independent and can be combined (AND'ed together).

CATEGORY -> CLAIMED WINDOW (relative to the forecast's issue date), assumed
from standard 7-day week bins (not stated explicitly in the file, so this is
this script's interpretation — adjust WEEK_WINDOWS below if a different
convention applies):
    week1        : day 0  .. day 7    (week 1)
    week1+week2  : day 0  .. day 14   (weeks 1-2)
    week2+week3  : day 8  .. day 21   (weeks 2-3)
    week3+week4  : day 15 .. day 28   (weeks 3-4)
    week4+later  : day 22 .. open-ended (week 4 onward, no upper bound)
"""
import argparse

import numpy as np
import pandas as pd

INPUT_CSV = "onset_message_progression.csv"
ISSUE_COLUMNS = ["1-Jun", "9-Jun", "16-Jun", "23-Jun", "30-Jun", "7-Jul", "14-Jul"]
YEAR = 2026
OPEN_ENDED = pd.Timedelta(days=100000)  # stand-in for "no upper bound"

# category -> (days_min, days_max_or_None) relative to that forecast's issue date
WEEK_WINDOWS = {
    "week1":       (0, 7),
    "week1+week2": (0, 14),
    "week2+week3": (8, 21),
    "week3+week4": (15, 28),
    "week4+later": (22, None),
}
CATEGORIES = list(WEEK_WINDOWS.keys())

# full one-month forecast horizon (union of all 5 week categories' spans),
# used only for scoring an 'uncertain' issuance -- kept identical to
# compute_gap_matrix.GENERAL_WINDOW_DAYS
GENERAL_WINDOW_DAYS = 28


def forecast_window(category, issue_date):
    """Return (start, end) Timestamps for what `category` claims, given the
    issue date it was forecast on."""
    dmin, dmax = WEEK_WINDOWS[category]
    start = issue_date + pd.Timedelta(days=dmin)
    end = issue_date + OPEN_ENDED if dmax is None else issue_date + pd.Timedelta(days=dmax)
    return start, end


def ranges_overlap(a_start, a_end, b_start, b_end):
    """True if closed intervals [a_start, a_end] and [b_start, b_end] share
    at least one day."""
    return max(a_start, b_start) <= min(a_end, b_end)


def parse_bool_column(series):
    """observed_after_may / enacts_may hold the strings 'TRUE' / 'FALSE' /
    '#VALUE!' (an Excel error placeholder for rows with no observed onset at
    all). Map to real booleans; '#VALUE!' becomes NaN (neither True nor
    False)."""
    return series.map({"TRUE": True, "FALSE": False}).astype("boolean")


def load_long_format(path, chirps_after_may=False, enacts_after_may=False):
    df = pd.read_csv(path)
    df["observed_after_may"] = parse_bool_column(df["observed_after_may"])
    df["enacts_may"] = parse_bool_column(df["enacts_may"])

    keep_id = ["woreda_pcode", "woreda_name", "chirps_observed", "days_to_add_min",
               "days_to_add_max", "observed_after_may", "enacts_may"]
    long = df.melt(id_vars=keep_id, value_vars=ISSUE_COLUMNS, var_name="issue_col", value_name="forecast_label")

    long["issue_date"] = pd.to_datetime(long["issue_col"] + f"-{YEAR}", format="%d-%b-%Y")
    long["chirps_observed"] = pd.to_datetime(long["chirps_observed"], errors="coerce")

    # drop rows with no forecast issued at all ('uncertain' rows are KEPT --
    # see module docstring)
    long = long.dropna(subset=["forecast_label"])

    # can't build a reference range without an observed onset date -> exclude
    long = long.dropna(subset=["chirps_observed"])

    if chirps_after_may:
        long = long[long["observed_after_may"] == True].copy()  # noqa: E712
    if enacts_after_may:
        long = long[long["enacts_may"] == True].copy()  # noqa: E712

    long["ref_start"] = long["chirps_observed"] + pd.to_timedelta(long["days_to_add_min"], unit="D")
    long["ref_end"] = long["chirps_observed"] + pd.to_timedelta(long["days_to_add_max"], unit="D")

    # stop-after-hit: does THIS row's own forecast_label's window overlap its
    # own reference band? 'uncertain' has no committed window, so it never
    # counts as a hit here (never stops a district's sequence on its own).
    def own_hit(row):
        if row["forecast_label"] == "uncertain":
            return False
        w_start, w_end = forecast_window(row["forecast_label"], row["issue_date"])
        return ranges_overlap(row["ref_start"], row["ref_end"], w_start, w_end)
    long["own_hit"] = long.apply(own_hit, axis=1)

    # walk each district's remaining issue dates in chronological order and
    # drop everything after (and excluding) its first hit
    long = long.sort_values(["woreda_pcode", "issue_date"])

    def truncate_after_hit(group):
        hit_positions = np.flatnonzero(group["own_hit"].to_numpy())
        if hit_positions.size == 0:
            return group
        return group.iloc[: hit_positions[0] + 1]

    long = long.groupby("woreda_pcode", group_keys=False).apply(truncate_after_hit)
    return long


def compute_metrics(long):
    rows = []
    for category in CATEGORIES:
        issued = long[long["forecast_label"] == category]
        n = len(issued)

        # containment rate: scoped only to rows where this category was
        # actually issued -- does ITS OWN claimed window overlap the
        # reference band around chirps_observed?
        def is_hit(row, cat=category):
            w_start, w_end = forecast_window(cat, row["issue_date"])
            return ranges_overlap(row["ref_start"], row["ref_end"], w_start, w_end)

        containment_rate = issued.apply(is_hit, axis=1).mean() if n > 0 else np.nan

        # full 2x2 table, scoped across ALL evaluable rows (every row's own
        # issue_date/reference band is tested against THIS category's window,
        # regardless of what was actually forecast for that row)
        event_yes = long.apply(is_hit, axis=1)
        predicted_yes = long["forecast_label"] == category

        hits = int((predicted_yes & event_yes).sum())
        misses = int((~predicted_yes & event_yes).sum())
        false_alarms = int((predicted_yes & ~event_yes).sum())

        mr = misses / (hits + misses) if (hits + misses) > 0 else np.nan
        far = false_alarms / (hits + false_alarms) if (hits + false_alarms) > 0 else np.nan
        csi = hits / (hits + misses + false_alarms) if (hits + misses + false_alarms) > 0 else np.nan

        rows.append(dict(
            category=category, n_issued=n,
            hits=hits, misses=misses, false_alarms=false_alarms,
            containment_rate=containment_rate, MR=mr, FAR=far, CSI=csi,
        ))

    # 'uncertain' pseudo-category: a different question from the 5 week
    # categories above. Scoped ONLY to rows where 'uncertain' was issued (it
    # never appears as another category's committed alternative, so there's
    # no cross-category false_alarms/FAR concept for it -- those are 0/NaN).
    issued_uncertain = long[long["forecast_label"] == "uncertain"]
    n_unc = len(issued_uncertain)

    def is_uncertain_miss_row(row):
        w_start = row["issue_date"]
        w_end = row["issue_date"] + pd.Timedelta(days=GENERAL_WINDOW_DAYS)
        return ranges_overlap(row["ref_start"], row["ref_end"], w_start, w_end)

    if n_unc > 0:
        miss_flags = issued_uncertain.apply(is_uncertain_miss_row, axis=1)
        unc_misses = int(miss_flags.sum())
        unc_hits = n_unc - unc_misses
        unc_containment = unc_hits / n_unc
        unc_mr = unc_misses / n_unc
    else:
        unc_misses = unc_hits = 0
        unc_containment = unc_mr = np.nan

    rows.append(dict(
        category="uncertain", n_issued=n_unc,
        hits=unc_hits, misses=unc_misses, false_alarms=0,
        containment_rate=unc_containment, MR=unc_mr, FAR=np.nan,
        CSI=unc_containment,
    ))
    return pd.DataFrame(rows)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--chirps_after_may", action="store_true",
        help="Restrict to rows where observed_after_may is TRUE (drops FALSE and '#VALUE!' rows).",
    )
    parser.add_argument(
        "--enacts_after_may", action="store_true",
        help="Restrict to rows where enacts_may is TRUE (drops FALSE and '#VALUE!' rows). Combinable with --chirps_after_may.",
    )
    parser.add_argument(
        "--input", default=INPUT_CSV,
        help=f"Path to the input CSV (default: {INPUT_CSV}).",
    )
    parser.add_argument(
        "--output", default="progression_category_metrics.csv",
        help="Path to write the metrics CSV (default: progression_category_metrics.csv).",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    long = load_long_format(args.input, chirps_after_may=args.chirps_after_may,
                            enacts_after_may=args.enacts_after_may)
    filters = []
    if args.chirps_after_may:
        filters.append("observed_after_may == TRUE")
    if args.enacts_after_may:
        filters.append("enacts_may == TRUE")
    filter_note = f" ({' AND '.join(filters)} only)" if filters else ""
    print(f"Evaluable (district, issue date) rows after dropping blanks/no-observed-onset/post-hit{filter_note}: {len(long)}\n")

    metrics = compute_metrics(long)
    display = metrics.copy()
    for col in ["containment_rate", "MR", "FAR", "CSI"]:
        display[col] = (display[col] * 100).round(1)
    print(display.to_string(index=False))

    metrics.to_csv(args.output, index=False)
    print(f"\nSaved: {args.output}")


if __name__ == "__main__":
    main()
