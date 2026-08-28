"""
Onset forecast evaluation metrics — containment rate, MR, FAR, CSI — computed
from onset_message_progression.csv, across all ten forecasts issued on
12-May, 19-May, 26-May, 1-Jun, 9-Jun, 16-Jun, 23-Jun, 30-Jun, 7-Jul, and
14-Jul.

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

Pass --no_stop_after_hit to DISABLE this rule entirely (diagnostic mode,
off by default): every evaluable issue-date row for a district stays in the
pool, even ones issued after that district's real first hit. Useful for a
category that never happens to be the FIRST forecast issued for any
district in this dataset (e.g. week3+week4, which always shows n_issued=0
under the normal rule -- see conversation/README) and so is otherwise
impossible to score at all. Kept consistent with compute_gap_matrix.py's own
--no_stop_after_hit flag; using this breaks consistency with the gap
matrix's stop point by design, since that's the whole point of the flag.

Pass --chirps_after_may to additionally restrict to districts where the
observed_after_may column is TRUE (observed onset falls after May). Rows
where that column is FALSE, or is the literal Excel error string "#VALUE!"
(no observed onset on file at all), are excluded when the flag is set.

Pass --enacts_after_may to additionally restrict to districts where the
enacts_may column is TRUE (same TRUE/FALSE/"#VALUE!" string format). The two
flags are independent and can be combined (AND'ed together).

Pass --chirps_after_may15 to additionally restrict to rows where
chirps_observed is after May 15 (i.e. May 16 onward) -- a finer-grained,
date-based cutoff than --chirps_after_may's precomputed boolean column.
Combinable with the other filters.

Pass --max_p25_p75_diff N to additionally restrict to rows where the
p25_p75_chirps_minus_enacts range (format '-35 .. -1', two signed integers
separated by ' .. ') has absolute width <= N, e.g. with
--max_p25_p75_diff 14: '-35 .. -1' has width |-35 - (-1)| = 34 > 14 so it's
dropped; '-10 .. +2' has width |-10 - 2| = 12 <= 14 so it's kept. Blank or
unparseable cells (e.g. the literal '#ERROR!' seen in this dataset) are
excluded, same as a value that fails the threshold. Combinable with the
other filters. Kept consistent with compute_gap_matrix.py's own
--max_p25_p75_diff.

Pass --categories to control which categories get computed/output, as a
comma-separated list drawn from: week1, week1+week2, week2+week3,
week3+week4, week4+later, uncertain. Default is all six (unchanged
behavior). Two different things happen depending on what you drop:
  - Dropping a WEEK category just removes its own output row. Its rows stay
    in the data pool as candidate misses for whichever categories you kept
    (e.g. --categories week1,week4+later still tests week1's window against
    every row, including ones that got week2+week3 or uncertain).
  - Dropping 'uncertain' removes its own output row AND removes every
    uncertain-labeled row from the data pool entirely, so uncertain
    issuances can no longer count as a miss for whichever week categories
    you kept. This matters: uncertain rows currently make up roughly half
    of most week categories' "misses" (see README/conversation), so MR/CSI
    for the remaining categories will look meaningfully better without it.
    Example: --categories week1,week1+week2,week2+week3,week3+week4,week4+later
    (all 5 week categories, no uncertain) scores the committed categories
    against each other only.

Pass --siloed for a fully siloed calculation: EVERY unselected category
(week or uncertain) is treated like 'uncertain' above -- its rows are
dropped from the data pool entirely, not just excluded from the output.
e.g. --categories week1,week1+week2 --siloed scores week1 and week1+week2
purely against each other, as if week2+week3/week3+week4/week4+later/
uncertain never existed. Without --siloed (default), only 'uncertain' gets
this pool-level exclusion when dropped; unselected week categories' rows
still count as candidate misses for whichever categories you kept.

--siloed interacts with the stop-after-hit rule in one of two ways, because
dropping a district's real (unselected-category) hit from the pool can let
LATER rows -- issued after that real hit, which would otherwise never be
scored -- "leak" into the siloed pool instead:
  - LEAK (default): the pool is siloed to the selected categories FIRST,
    and stop-after-hit truncation runs AFTER, on just the remaining rows.
    So if a district's real first hit was in an unselected category, that
    hit no longer stops its sequence for scoring purposes -- a later row in
    a selected category can still enter the pool. This maximizes n_issued
    for the categories you kept, at the cost of no longer matching the gap
    matrix's stop point when unselected categories were involved.
  - Pass --keep_real_stop_point to instead truncate FIRST, against each
    district's TRUE, full message history (any category), and only THEN
    drop unselected-category rows. This keeps every district's stop point
    identical to the gap matrix's regardless of which categories you silo
    to, at the cost of a selected category's real hit (or any row after it)
    sometimes being unscoreable if an unselected category's row came first
    chronologically and happened to hit.
Example (Abichugna Gne'a, ET040609): real sequence is 1-Jun=week4+later
(HIT), 9-Jun..30-Jun=uncertain, 7-Jul=week1, 14-Jul=week1 (HIT). With
--categories week1,week1+week2 --siloed (LEAK, default): siloing keeps only
the two week1 rows (7-Jul, 14-Jul) first, then truncation finds the hit at
14-Jul (the second of those two) -- both rows survive into the pool. With
--categories week1,week1+week2 --siloed --keep_real_stop_point: truncation
runs first against the full history and stops at 1-Jun (the district's real
first hit, in week4+later) -- so after siloing, zero rows survive, since
that real hit predates both week1 issuances.

CATEGORY -> CLAIMED WINDOW (relative to the forecast's issue date), assumed
from standard 7-day week bins (not stated explicitly in the file, so this is
this script's interpretation — adjust WEEK_WINDOWS below if a different
convention applies):
    week1        : day 0  .. day 7    (week 1)
    week1+week2  : day 0  .. day 14   (weeks 1-2)
    week2+week3  : day 8  .. day 21   (weeks 2-3)
    week3+week4  : day 15 .. day 28   (weeks 3-4)
    week4+later  : day 29 .. open-ended (week 4 onward, no upper bound)
    (week3+week4 and week4+later are adjacent, non-overlapping day ranges)

Pass --woredas_output PATH to additionally write a CSV (columns adm3_pcode,
adm3_name) listing every district with at least one row in the final data
pool for this run -- i.e. that actually contributed to the printed
hits/misses/false_alarms, after all filters, --categories/--siloed pool
selection, and stop-after-hit truncation. Off by default.
"""
import argparse

import numpy as np
import pandas as pd

INPUT_CSV = "onset_message_progression.csv"
# order here doesn't affect stop-after-hit truncation (load_long_format sorts
# by the actual parsed issue_date before truncating), but is kept
# chronological anyway for consistency with compute_gap_matrix.py, where
# order DOES matter -- see that file's own comment on ISSUE_COLUMNS.
ISSUE_COLUMNS = ["12-May", "19-May", "26-May", "1-Jun", "9-Jun", "16-Jun", "23-Jun", "30-Jun", "7-Jul", "14-Jul"]
YEAR = 2026

# category -> (days_min, days_max_or_None) relative to that forecast's issue date
WEEK_WINDOWS = {
    "week1":       (0, 7),
    "week1+week2": (0, 14),
    "week2+week3": (8, 21),
    "week3+week4": (15, 28),
    "week4+later": (29, None),
}
CATEGORIES = list(WEEK_WINDOWS.keys())

# full one-month forecast horizon (union of all 5 week categories' spans),
# used only for scoring an 'uncertain' issuance -- kept identical to
# compute_gap_matrix.GENERAL_WINDOW_DAYS
GENERAL_WINDOW_DAYS = 28


def forecast_window(category, issue_date):
    """Return (start, end) Timestamps for what `category` claims, given the
    issue date it was forecast on. dmax=None ('week4+later', no upper bound)
    is represented as pd.Timestamp.max directly rather than issue_date + a
    large Timedelta -- adding a large enough offset to overflow the funnel
    of realistic issue dates (e.g. 100000 days) can silently overflow
    pandas' underlying int64 nanosecond timestamp arithmetic on some pandas
    versions/platforms, raising OutOfBoundsDatetime or (worse) wrapping to a
    garbage date. Assigning Timestamp.max directly is exact and involves no
    arithmetic, so there's nothing to overflow. Kept consistent with
    compute_gap_matrix.forecast_window."""
    dmin, dmax = WEEK_WINDOWS[category]
    start = issue_date + pd.Timedelta(days=dmin)
    end = pd.Timestamp.max if dmax is None else issue_date + pd.Timedelta(days=dmax)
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


def parse_p25_p75_range_width(series):
    """p25_p75_chirps_minus_enacts holds strings like '-35 .. -1' or
    '-16 .. +2' (two signed integers separated by ' .. '). Returns the
    absolute width between the two numbers (e.g. '-35 .. -1' -> |-35 - (-1)|
    = 34). Blank cells and malformed values (e.g. the literal '#ERROR!' seen
    in this dataset) become NaN via str.extract's no-match behavior, same as
    a missing value -- rows with NaN width are excluded by <= comparisons
    downstream, same as the other filters exclude their missing rows. Kept
    consistent with compute_gap_matrix.py's own parse_p25_p75_range_width."""
    extracted = series.str.extract(r"^\s*([+-]?\d+)\s*\.\.\s*([+-]?\d+)\s*$")
    lo = pd.to_numeric(extracted[0], errors="coerce")
    hi = pd.to_numeric(extracted[1], errors="coerce")
    return (lo - hi).abs()


def load_long_format(path, chirps_after_may=False, enacts_after_may=False, include_uncertain=True,
                      chirps_after_may15=False, siloed_categories=None, stop_after_hit=True,
                      keep_real_stop_point=False, max_p25_p75_diff=None):
    df = pd.read_csv(path)
    df["observed_after_may"] = parse_bool_column(df["observed_after_may"])
    df["enacts_may"] = parse_bool_column(df["enacts_may"])

    keep_id = ["woreda_pcode", "woreda_name", "chirps_observed", "days_to_add_min",
               "days_to_add_max", "observed_after_may", "enacts_may", "p25_p75_chirps_minus_enacts"]
    long = df.melt(id_vars=keep_id, value_vars=ISSUE_COLUMNS, var_name="issue_col", value_name="forecast_label")

    long["issue_date"] = pd.to_datetime(long["issue_col"] + f"-{YEAR}", format="%d-%b-%Y")
    long["chirps_observed"] = pd.to_datetime(long["chirps_observed"], errors="coerce")

    # drop rows with no forecast issued at all ('uncertain' rows are KEPT --
    # see module docstring -- unless include_uncertain=False, in which case
    # they're dropped here just like a truly-blank forecast would be, so
    # they can't count as a candidate miss for any remaining category)
    long = long.dropna(subset=["forecast_label"])
    if not include_uncertain:
        long = long[long["forecast_label"] != "uncertain"]

    # can't build a reference range without an observed onset date -> exclude
    long = long.dropna(subset=["chirps_observed"])

    if chirps_after_may:
        long = long[long["observed_after_may"] == True].copy()  # noqa: E712
    if enacts_after_may:
        long = long[long["enacts_may"] == True].copy()  # noqa: E712
    if chirps_after_may15:
        # exclusive of May 15 -- keeps May 16 onward. Applied directly to the
        # parsed chirps_observed date (no precomputed boolean column for this
        # cutoff exists); a missing chirps_observed was already dropped above.
        long = long[long["chirps_observed"] > pd.Timestamp(year=YEAR, month=5, day=15)].copy()
    if max_p25_p75_diff is not None:
        width = parse_p25_p75_range_width(long["p25_p75_chirps_minus_enacts"])
        long = long[width <= max_p25_p75_diff].copy()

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

    def apply_truncate_after_hit(frame):
        """Drop every row strictly after each district's first own_hit,
        vectorized (no groupby().apply()) so woreda_pcode -- the grouping
        column -- doesn't get silently dropped from the result: pandas 2.2+
        excludes the grouping column from what a groupby().apply() callback
        sees (and therefore returns), with no opt-out as of pandas 3.0. This
        computes, per district and in issue_date order, a running count of
        hits strictly BEFORE each row (cumulative count of own_hit up to and
        excluding the row itself); keeping only rows where that count is 0
        reproduces the old per-group '.iloc[: hit_positions[0] + 1]' slice
        exactly -- verified byte-for-byte against it."""
        frame = frame.sort_values(["woreda_pcode", "issue_date"])
        hits_inclusive = frame.groupby("woreda_pcode")["own_hit"].cumsum()
        hits_before = hits_inclusive - frame["own_hit"].astype(int)
        return frame[hits_before == 0]

    # SILOED SCORING (see module docstring for the LEAK vs --keep_real_stop_point
    # tradeoff). LEAK (default, keep_real_stop_point=False): drop unselected
    # categories' rows FIRST, then truncate only what's left -- an unselected
    # category's real hit no longer stops a selected category's later rows
    # from being scored. --keep_real_stop_point: truncate FIRST against each
    # district's TRUE, full message history, THEN drop unselected categories
    # -- matches the gap matrix's stop point exactly, at the cost of losing
    # rows that came after a real hit in an unselected category.
    apply_silo_before_truncation = siloed_categories is not None and not keep_real_stop_point
    apply_silo_after_truncation = siloed_categories is not None and keep_real_stop_point

    if apply_silo_before_truncation:
        long = long[long["forecast_label"].isin(siloed_categories)]

    if stop_after_hit:
        # walk each district's remaining issue dates in chronological order
        # and drop everything after (and excluding) its first hit
        long = apply_truncate_after_hit(long)
    # else (DIAGNOSTIC): every evaluable issue-date row stays in the pool,
    # even ones chronologically after a district's real first hit -- lets a
    # category that never happens to be a district's FIRST forecast (e.g.
    # week3+week4 in this dataset) actually get scored. See module docstring.

    if apply_silo_after_truncation:
        long = long[long["forecast_label"].isin(siloed_categories)]

    return long


def compute_metrics(long, categories=None, include_uncertain=True):
    """categories: which WEEK categories (subset of the module-level
    CATEGORIES list) to compute/output a row for -- defaults to all 5.
    include_uncertain: whether to compute/output the 'uncertain' pseudo-row.
    Note this only controls the OUTPUT row for 'uncertain' -- whether
    uncertain-labeled rows are even present in `long` to begin with (and
    therefore able to count as a miss for the week categories below) is
    decided earlier, by load_long_format's own include_uncertain param."""
    if categories is None:
        categories = CATEGORIES
    rows = []
    for category in categories:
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
    if include_uncertain:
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
        "--chirps_after_may15", action="store_true",
        help="Restrict to rows where chirps_observed is after May 15 (May 16 onward). Combinable with the other filters.",
    )
    parser.add_argument(
        "--max_p25_p75_diff", type=float, default=None, metavar="N",
        help=(
            "Restrict to rows where the p25_p75_chirps_minus_enacts range "
            "(format '-35 .. -1') has absolute width <= N. E.g. with "
            "--max_p25_p75_diff 14: '-35 .. -1' has width |-35 - (-1)| = 34 "
            "> 14, so it's dropped; '-10 .. +2' has width |-10 - 2| = 12 <= "
            "14, so it's kept. Blank or unparseable cells (e.g. '#ERROR!') "
            "are excluded, same as a value that fails the threshold. Off by "
            "default (no filtering on this column). Kept consistent with "
            "compute_gap_matrix.py's own --max_p25_p75_diff."
        ),
    )
    parser.add_argument(
        "--no_stop_after_hit", action="store_true",
        help=(
            "DIAGNOSTIC: disable the stop-after-hit rule -- every evaluable "
            "issue-date row stays in the pool, even ones after a district's "
            "real first hit. Lets a category that's never a district's FIRST "
            "forecast (e.g. week3+week4, normally always n_issued=0) actually "
            "get scored. Kept consistent with compute_gap_matrix.py's own flag."
        ),
    )
    parser.add_argument(
        "--categories", default=",".join(CATEGORIES + ["uncertain"]),
        help=(
            "Comma-separated list of categories to compute/output, drawn from: "
            + ", ".join(CATEGORIES + ["uncertain"])
            + f". Default (all six): {','.join(CATEGORIES + ['uncertain'])}. "
            "Dropping a week category only removes its own output row (its rows "
            "still count as candidate misses for whichever categories you kept). "
            "Dropping 'uncertain' removes its row AND removes uncertain-labeled "
            "rows from the data entirely, so they stop counting as misses for "
            "the week categories you kept too -- see module docstring."
        ),
    )
    parser.add_argument(
        "--siloed", action="store_true",
        help=(
            "Fully siloed scoring: every unselected category (week or "
            "uncertain) is dropped from the data pool entirely, not just "
            "excluded from output -- e.g. --categories week1,week1+week2 "
            "--siloed scores those two purely against each other. By "
            "default (LEAK mode) this can let rows issued after an "
            "unselected category's real hit still enter the pool -- pass "
            "--keep_real_stop_point to disable that. See module docstring."
        ),
    )
    parser.add_argument(
        "--keep_real_stop_point", action="store_true",
        help=(
            "Only affects --siloed. Truncate each district's rows at its "
            "TRUE, full-history stop-after-hit point FIRST, before dropping "
            "unselected categories -- matches the gap matrix's stop point "
            "exactly, but a selected category's rows after a real hit in an "
            "unselected category will be excluded. Default (this flag off) "
            "is LEAK mode: silo first, so such rows can still be scored. "
            "See module docstring for a worked example."
        ),
    )
    parser.add_argument(
        "--input", default=INPUT_CSV,
        help=f"Path to the input CSV (default: {INPUT_CSV}).",
    )
    parser.add_argument(
        "--output", default="progression_category_metrics.csv",
        help="Path to write the metrics CSV (default: progression_category_metrics.csv).",
    )
    parser.add_argument(
        "--woredas_output", default=None, metavar="PATH",
        help=(
            "Optional: also write a CSV (columns adm3_pcode, adm3_name) listing "
            "every district with at least one row in the final data pool for "
            "THIS run -- i.e. that actually contributed to the printed "
            "hits/misses/false_alarms, after all filters, --categories/--siloed "
            "pool selection, and stop-after-hit truncation have been applied. "
            "Off by default."
        ),
    )
    return parser.parse_args()


def main():
    args = parse_args()

    valid_categories = CATEGORIES + ["uncertain"]
    requested = [c.strip() for c in args.categories.split(",") if c.strip()]
    unknown = [c for c in requested if c not in valid_categories]
    if unknown:
        raise SystemExit(
            f"Unknown categor{'y' if len(unknown) == 1 else 'ies'} in --categories: "
            f"{', '.join(unknown)}. Valid options: {', '.join(valid_categories)}"
        )
    if not requested:
        raise SystemExit("--categories must include at least one category.")

    selected_week_categories = [c for c in CATEGORIES if c in requested]
    include_uncertain = "uncertain" in requested

    long = load_long_format(args.input, chirps_after_may=args.chirps_after_may,
                            enacts_after_may=args.enacts_after_may,
                            include_uncertain=include_uncertain,
                            chirps_after_may15=args.chirps_after_may15,
                            siloed_categories=(requested if args.siloed else None),
                            stop_after_hit=not args.no_stop_after_hit,
                            keep_real_stop_point=args.keep_real_stop_point,
                            max_p25_p75_diff=args.max_p25_p75_diff)
    filters = []
    if args.chirps_after_may:
        filters.append("observed_after_may == TRUE")
    if args.enacts_after_may:
        filters.append("enacts_may == TRUE")
    if args.chirps_after_may15:
        filters.append("chirps_observed after May 15")
    if args.max_p25_p75_diff is not None:
        filters.append(f"|p25_p75_chirps_minus_enacts range width| <= {args.max_p25_p75_diff}")
    filter_note = f" ({' AND '.join(filters)} only)" if filters else ""
    if args.siloed:
        stop_mode = "keep real stop point" if args.keep_real_stop_point else "leak"
        pool_note = f" (siloed to: {', '.join(requested)}; {stop_mode} mode)"
    elif not include_uncertain:
        pool_note = " (uncertain rows excluded from the pool)"
    else:
        pool_note = ""
    stop_note = ", stop-after-hit DISABLED" if args.no_stop_after_hit else ""
    print(f"Evaluable (district, issue date) rows after dropping blanks/no-observed-onset/post-hit{filter_note}{pool_note}{stop_note}: {len(long)}")
    print(f"Categories: {', '.join(requested)}\n")

    metrics = compute_metrics(long, categories=selected_week_categories, include_uncertain=include_uncertain)
    display = metrics.copy()
    for col in ["containment_rate", "MR", "FAR", "CSI"]:
        display[col] = (display[col] * 100).round(1)
    print(display.to_string(index=False))

    metrics.to_csv(args.output, index=False)
    print(f"\nSaved: {args.output}")

    if args.woredas_output:
        woredas = (
            long[["woreda_pcode", "woreda_name"]]
            .drop_duplicates()
            .sort_values("woreda_pcode")
            .rename(columns={"woreda_pcode": "adm3_pcode", "woreda_name": "adm3_name"})
        )
        woredas.to_csv(args.woredas_output, index=False)
        print(f"Saved: {args.woredas_output} ({len(woredas)} districts included in this run's statistics)")


if __name__ == "__main__":
    main()
