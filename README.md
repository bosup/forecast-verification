# Onset Forecast Verification

Scripts for evaluating how well a probabilistic rainy-season onset forecast
(issued weekly, as of a running set of "issue dates") performs against
observed onset from rain-gauge / CHIRPS / ENACTS data, at the district
(woreda) level.

Each forecast message, for a given district and a given issue date, is one
of five committed week-windows or "uncertain":

| Category      | Claimed window (days from issue date) |
|---------------|----------------------------------------|
| `week1`       | 0 – 7   |
| `week1+week2` | 0 – 14  |
| `week2+week3` | 8 – 21  |
| `week3+week4` | 15 – 28 |
| `week4+later` | 29 – open-ended |
| `uncertain`   | no committed window |

Ground truth for a district is a **reference band**: `[chirps_observed +
days_to_add_min, chirps_observed + days_to_add_max]`, read straight from the
input CSV. A forecast is a **hit** if its claimed window overlaps that band
by at least one day; otherwise it is **too early** (window entirely before
the band) or **too late** (window entirely after it), reported as a signed
day gap (negative = early, positive = late, `0` = hit).

**Stop-after-hit rule:** for each district, issue dates are walked in
chronological order (1-Jun → 9-Jun → … → 14-Jul). Once one of them hits,
every later issue date for that district is dropped from evaluation — once
the onset has been correctly bracketed, there's nothing left to re-forecast.
This rule is applied identically everywhere in this repo; see
[Keeping the two calculations in sync](#keeping-the-two-calculations-in-sync)
below for why that matters.

**Two distinct notions of "miss":**

- **Category-miss** — for one specific week category, tests whether *that
  category's own claimed window* would have overlapped the reference band,
  regardless of what was actually forecast. This is the standard
  hit/miss/false-alarm contingency-table concept, computed independently for
  all 5 categories on every evaluable row (one row can be a hit for one
  category and a miss for another).
- **Uncertain-miss** — specific to `uncertain` issuances. True if the label
  issued was literally `uncertain` *and* the reference band overlaps the full
  4-week horizon (`issue_date … issue_date+28`, the union of all 5 category
  windows) — i.e. the message declined to commit, but the onset really was
  capturable somewhere in that window. This has no natural false-alarm
  counterpart (there's no committed window to be "falsely alarmed" about),
  so it's tracked as its own hit/miss pair rather than folded into the 2×2
  table above.

From category-miss counts, each category gets:

```
containment_rate = hits / n_issued                        (of the times this
                                                             category was
                                                             issued, how often
                                                             did its own
                                                             window actually
                                                             contain the
                                                             truth?)
MR  (miss rate)          = misses / (hits + misses)
FAR (false alarm ratio)  = false_alarms / (hits + false_alarms)
CSI (critical success index) = hits / (hits + misses + false_alarms)
```

`uncertain` gets its own row using `containment_rate = hits / n_issued` and
`CSI = containment_rate` (false_alarms/FAR aren't meaningful for an
abstention, so they're always `0`/`NaN`).

## Input data

All scripts read a single CSV (default name `onset_message_progression.csv`,
override with `--input`). Required columns:

- `woreda_pcode`, `woreda_name` — district identifiers
- `12-May`, `19-May`, `26-May`, `1-Jun`, `9-Jun`, `16-Jun`, `23-Jun`,
  `30-Jun`, `7-Jul`, `14-Jul` — the forecast category string issued at each
  date, **in this exact chronological order** (one of the 6 values above, or
  blank if none was issued). Order matters: `compute_gap_matrix.py` (and the
  two `.xlsx` builders that import it) apply the stop-after-hit rule by
  walking this column list in sequence, not by re-sorting on the parsed
  date, so a new issue-date column must be inserted in its correct calendar
  position — not just appended at the end — or the stop-after-hit
  truncation will silently walk dates out of order.
- `chirps_observed` — observed onset date (blank/`#VALUE!` if none on file)
- `days_to_add_min`, `days_to_add_max` — offsets defining the reference band
  around `chirps_observed`. A handful of districts (~27 in the current data)
  have `chirps_observed` present but these two blank — those rows are simply
  left unevaluated (treated the same as a missing `chirps_observed`) rather
  than erroring, in every script.
- `observed_after_may` — `TRUE`/`FALSE`/`#VALUE!`, used by `--chirps_after_may`
- `enacts_may` — `TRUE`/`FALSE`/`#VALUE!`, used by `--enacts_after_may`
- `p25_p75_chirps_minus_enacts` — a range string like `-35 .. -1`, used by
  `--max_p25_p75_diff`. Blank or malformed (e.g. `#ERROR!`) cells are
  excluded whenever that flag is used.

**Note:** the source spreadsheet has two different blocks of columns both
literally named `1-Jun`, `9-Jun`, etc. (the forecast-category block used
here, and a second numeric block used for something else). When pandas reads
the CSV it keeps the first occurrence of each name and renames the
duplicates (`1-Jun.1`, …) — the scripts all reference the plain names, i.e.
the first (forecast-category) block, which is correct, but keep this in mind
if you ever restructure the CSV upstream.

## Repository layout

The five scripts are tightly coupled by **plain Python imports**, not by
reading each other's output files — `build_gap_matrix_xlsx.py` and
`build_gap_matrix_by_category_xlsx.py` both do `from compute_gap_matrix
import ...` at the top. That only works if all five `.py` files stay
**siblings in the same directory** (Python adds a script's own folder to its
import path automatically, so this works whether that folder is the repo
root or a subfolder — it just can't be split across folders). A layout like
this works well:

```
onset-verification/
├── README.md
├── requirements.txt
├── onset_message_progression.csv     (see note below on whether to commit this)
├── compute_gap_matrix.py
├── compute_metrics_progression.py
├── build_gap_matrix_xlsx.py
├── build_gap_matrix_by_category_xlsx.py
└── plot_metrics_by_category.py
```

Every script also defaults to reading its input CSV, and writing its output,
from the **current working directory** — there's no `data/`, `output/`, or
`scripts/` convention baked in. If you'd rather organize into subfolders
(e.g. `scripts/` for the `.py` files, `data/` for the CSV, `output/` for
generated `.csv`/`.xlsx`/`.png`), that's fine, but you'll need to always pass
explicit `--input`/`--output` paths rather than relying on the defaults —
e.g. `python3 scripts/compute_gap_matrix.py --input data/onset_message_progression.csv --output output/progression_gap_matrix.csv`.

Generated artifacts (`progression_*.csv`, `progression_*.xlsx`,
`metrics_by_category_*.png`) are all reproducible from the input CSV plus
these scripts — consider a `.gitignore` for them (or a separate `output/`
folder) unless you specifically want worked examples checked into the repo
for people without a Python environment to look at directly.


## Setup

```
pip install -r requirements.txt
```

Requires Python 3.9+.

## Optional flags shared across scripts

All four analysis scripts (everything except `plot_metrics_by_category.py`)
accept the same five filtering/diagnostic flags, all off by default and all
combinable:

| Flag | Effect |
|------|--------|
| `--chirps_after_may` | Keep only rows where `observed_after_may == TRUE` (drops `FALSE` and `#VALUE!` rows). |
| `--enacts_after_may` | Keep only rows where `enacts_may == TRUE` (same TRUE/FALSE/`#VALUE!` format). Independent of, and combinable with, `--chirps_after_may`. |
| `--chirps_after_may15` | Keep only rows where `chirps_observed` is after May 15 (May 16 onward) — a finer-grained, date-based cutoff than `--chirps_after_may`'s precomputed boolean column. |
| `--max_p25_p75_diff N` | Keep only rows where `p25_p75_chirps_minus_enacts` (format `-35 .. -1`, two signed integers separated by ` .. `) has absolute width `<= N`. E.g. with `--max_p25_p75_diff 14`: `-35 .. -1` has width `\|-35 - (-1)\| = 34 > 14` → dropped; `-10 .. +2` has width `\|-10 - 2\| = 12 <= 14` → kept. Blank or unparseable cells (e.g. the literal `#ERROR!` seen in this dataset) are excluded, same as a value over the threshold. |
| `--no_stop_after_hit` | **Diagnostic.** Disables the stop-after-hit rule: every issue-date row/column is evaluated independently, even ones chronologically after a district's real first hit. Off by default so nothing already generated changes. Useful for seeing a category that, in this dataset, never happens to be any district's *first* forecast (e.g. `week3+week4`, which otherwise always shows `n_issued=0`) actually get scored. |

`compute_metrics_progression.py` additionally accepts three flags of its own
(see its section below for the full explanation): `--categories`, `--siloed`,
and `--keep_real_stop_point`.

**Careful: `--categories` means two different things in this repo.** Both
`.xlsx` builders also accept a `--categories` flag (see their sections
below), but it is a **display-only** filter over the 5 week categories —
it never touches the stop-after-hit point or any underlying number, it just
blanks out (no value, no fill) cells whose own committed category wasn't
selected, same treatment as a post-hit/unevaluated cell. `compute_metrics_progression.py`'s `--categories` is a **pool-composition**
flag — a 6-value set that includes `uncertain`, and (especially combined
with `--siloed`) can change which rows count as hits/misses/false-alarms for
the categories you keep. Don't assume a `--categories` value or behavior
from one script carries over to the other.

## Script reference

### `compute_gap_matrix.py`

The shared module — defines the window/overlap math, the stop-after-hit
rule, and the `uncertain`-miss test that every other script here imports.
Run directly, it writes a plain CSV: one row per district, one column per
issue date, holding the signed gap (`0`/±N days) or blank, plus a row
`average` across whichever columns have a value.

```
python3 compute_gap_matrix.py [--chirps_after_may] [--enacts_after_may] [--chirps_after_may15] \
    [--max_p25_p75_diff N] [--no_stop_after_hit] [--woredas_output PATH] \
    [--input onset_message_progression.csv] [--output progression_gap_matrix.csv]
```

Pass `--woredas_output PATH` to additionally write a CSV (`adm3_pcode`,
`adm3_name`) listing every district that had at least one non-blank
(evaluated) cell under the current filters — i.e. excluding districts that
are in the input CSV but never got scored at all (no forecast issued, no
`chirps_observed` on file, or filtered out by the flags above). Off by
default.

### `build_gap_matrix_xlsx.py`

Imports directly from `compute_gap_matrix.py` (no intermediate file needed —
you do **not** have to run `compute_gap_matrix.py` first). Builds a
color-coded `.xlsx` of the same matrix:

- green / blue / red = hit / too-early / too-late, up to and including each
  district's first hit
- yellow = `uncertain` was issued but the truth overlapped the 4-week
  horizon anyway (an uncertain-miss) — pre-hit only, no numeric value
- grey = everything else blank pre-hit (uncertain that stayed outside the
  4-week horizon, or no forecast issued) — no numeric value
- nothing (no fill, no value) after a district's first hit — matches the
  gap matrix exactly, that region is unevaluated by design (unless
  `--no_stop_after_hit` is passed, in which case every cell is evaluated
  and colored independently)

Pass `--categories` to restrict which of the 5 week categories get
highlighted (comma-separated, e.g. `--categories week1,week1+week2`).
Default is all 5 (unchanged behavior). A cell whose own committed category
isn't in the selected set is blanked out exactly like a post-hit cell — no
value, no fill — regardless of whether it would otherwise have been
green/blue/red. `uncertain` and no-forecast (yellow/grey) cells are
untouched by this flag; it only ever affects the 5 week categories. Because
Excel's `AVERAGE()` skips blank cells automatically, the "average" column
then reflects only the selected categories' gaps, with no other change
needed. **This does not move the stop-after-hit point** — that's still
computed from each district's full message history regardless of
`--categories`, so the matrix stays visually consistent with the unfiltered
one; only which cells are *shown* changes. (This is a different flag from
`compute_metrics_progression.py`'s same-named `--categories` — see the
callout above.)

```
python3 build_gap_matrix_xlsx.py [--chirps_after_may] [--enacts_after_may] [--chirps_after_may15] \
    [--max_p25_p75_diff N] [--no_stop_after_hit] [--categories LIST] \
    [--input onset_message_progression.csv] [--output progression_gap_matrix.xlsx]
```

### `build_gap_matrix_by_category_xlsx.py`

Also imports directly from `compute_gap_matrix.py`. Same underlying numbers
as above, but colors each evaluated cell by **which category was actually
issued** (a 5-step, single-hue blue ordinal ramp — `week1` darkest, since
its window is closest to the issue date, down to `week4+later` lightest)
rather than by hit/early/late outcome.

Pass `--categories` to restrict which of the 5 week categories get
highlighted (comma-separated, e.g. `--categories week1,week1+week2`).
Default is all 5 (unchanged behavior). A cell whose own committed category
isn't in the selected set is blanked out exactly like an unevaluated cell —
no value, no fill — and the legend below the matrix only lists the
categories actually selected. Because Excel's `AVERAGE()` skips blank cells
automatically, the "average" column then reflects only the selected
categories' gaps, with no other change needed. **This does not move the
stop-after-hit point** — that's still computed from each district's full
message history regardless of `--categories`, so the matrix stays visually
consistent with the unfiltered one; only which cells are *shown* changes.
(This is a different flag from `compute_metrics_progression.py`'s
same-named `--categories` — see the callout above.)

```
python3 build_gap_matrix_by_category_xlsx.py [--chirps_after_may] [--enacts_after_may] [--chirps_after_may15] \
    [--max_p25_p75_diff N] [--no_stop_after_hit] [--categories LIST] \
    [--input onset_message_progression.csv] [--output progression_gap_matrix_by_category.xlsx]
```

### `compute_metrics_progression.py`

A separate, self-contained implementation (see note below) that pools every
district and issue date together and outputs one row per category —
`n_issued`, `hits`, `misses`, `false_alarms`, `containment_rate`, `MR`,
`FAR`, `CSI` — plus a final `uncertain` row using the uncertain-miss
definition. This is the summary/aggregate view; `compute_gap_matrix.py`'s
output is the per-cell detail view.

```
python3 compute_metrics_progression.py [--chirps_after_may] [--enacts_after_may] [--chirps_after_may15] \
    [--max_p25_p75_diff N] [--no_stop_after_hit] [--categories LIST] [--siloed] [--keep_real_stop_point] \
    [--woredas_output PATH] \
    [--input onset_message_progression.csv] [--output progression_category_metrics.csv]
```

Pass `--woredas_output PATH` to additionally write a CSV (`adm3_pcode`,
`adm3_name`) listing every district that has at least one row in the final
data pool for that run — i.e. that actually contributed to the printed
hits/misses/false_alarms, after all filters, `--categories`/`--siloed` pool
selection, and stop-after-hit truncation. This tracks whatever combination
of flags you passed, so e.g. adding `--chirps_after_may` or `--siloed` to a
run shrinks this list accordingly. Off by default.

Three extra flags control exactly which categories get scored, and against
what pool of data:

- **`--categories`** — comma-separated subset of `week1, week1+week2,
  week2+week3, week3+week4, week4+later, uncertain` to compute/output a row
  for. Default is all six (unchanged behavior). Two different things happen
  depending on what you drop:
  - Dropping a **week** category only removes its own output row — its rows
    still stay in the data pool as candidate misses for whichever categories
    you kept (e.g. `--categories week1,week4+later` still tests `week1`'s
    window against every row, including ones that got `week2+week3` or
    `uncertain`).
  - Dropping **`uncertain`** removes its own output row *and* removes every
    `uncertain`-labeled row from the data pool entirely, so those issuances
    can no longer count as a miss for whichever week categories you kept.
    This matters: `uncertain` rows currently make up roughly half of most
    week categories' "misses", so MR/CSI for the remaining categories will
    look meaningfully better without it.
    Example: `--categories week1,week1+week2,week2+week3,week3+week4,week4+later`
    (all 5 week categories, no `uncertain`) scores the committed categories
    against each other only.
- **`--siloed`** — fully siloed scoring: *every* unselected category (week
  or `uncertain`) is dropped from the data pool entirely, not just excluded
  from output. E.g. `--categories week1,week1+week2 --siloed` scores
  `week1` and `week1+week2` purely against each other, as if
  `week2+week3`/`week3+week4`/`week4+later`/`uncertain` never existed.
- **`--keep_real_stop_point`** — only matters together with `--siloed`.
  Dropping a district's real first hit from the pool (because it was in an
  unselected category) can let later rows that would otherwise never be
  scored "leak" into the siloed pool instead. There are two ways to handle
  this:
  - **LEAK (default)** — the pool is siloed to the selected categories
    *first*, and the stop-after-hit truncation runs *after*, on just what's
    left. If a district's real first hit was in an unselected category, that
    hit no longer stops its sequence for scoring purposes — a later row in a
    selected category can still enter the pool. Maximizes `n_issued` for the
    categories you kept, at the cost of no longer matching the gap matrix's
    stop point when unselected categories were involved.
  - **`--keep_real_stop_point`** — truncates *first*, against each
    district's true, full message history (any category), and only *then*
    drops unselected-category rows. This keeps every district's stop point
    identical to the gap matrix's regardless of which categories you silo
    to, at the cost of sometimes losing a selected category's row if an
    unselected category's row came first chronologically and happened to
    hit.

  Worked example (Abichugna Gne'a, `ET040609`): its real sequence is
  1-Jun = `week4+later` (**hit**), 9-Jun…30-Jun = `uncertain`, 7-Jul =
  `week1`, 14-Jul = `week1` (**hit**). With
  `--categories week1,week1+week2 --siloed` (LEAK, default): siloing keeps
  only the two `week1` rows (7-Jul, 14-Jul) first, then truncation finds the
  hit at 14-Jul — both rows survive into the pool. With
  `--categories week1,week1+week2 --siloed --keep_real_stop_point`:
  truncation runs first against the full history and stops at 1-Jun (the
  district's real first hit, in `week4+later`) — so after siloing, zero rows
  survive, since that real hit predates both `week1` issuances.

### `plot_metrics_by_category.py`

Reads a metrics CSV produced by `compute_metrics_progression.py` (no
hardcoded numbers) and draws a 4-bar-per-category chart (containment rate,
MR, FAR, CSI). Plots whichever of the 5 week categories are actually present
as rows in the CSV — this now handles a category subset gracefully (e.g. a
CSV generated with `--categories week1,week1+week2`), printing a note
listing anything missing rather than erroring. Never plots the `uncertain`
row even when present.

```
python3 plot_metrics_by_category.py --input progression_category_metrics.csv \
    --output metrics_by_category.png --title "All woredas"
```

## Suggested regeneration order

There's no required pipeline order — each script reads the input CSV
directly and none of the four analysis scripts depend on another script's
*output file* (only on shared *code*, via Python import, from
`compute_gap_matrix.py`). A natural order for regenerating everything after
an input CSV update is simply: run whichever gap-matrix / xlsx script you
need, and separately run `compute_metrics_progression.py` then
`plot_metrics_by_category.py` for the summary charts. For example, to
regenerate the "excluding CHIRPS onset before June 1" scope end to end:

```
python3 build_gap_matrix_xlsx.py --chirps_after_may --output progression_gap_matrix_after_may.xlsx
python3 compute_metrics_progression.py --chirps_after_may --output progression_metrics_after_may.csv
python3 plot_metrics_by_category.py --input progression_metrics_after_may.csv \
    --output metrics_by_category_excl_before_june1.png \
    --title "woredas excluding CHIRPS onset before June 1"
```

## Keeping the two calculations in sync

`compute_gap_matrix.py` is the one shared module — both `.xlsx` builders
import their window definitions, data loader, and stop-after-hit logic
straight from it, so a change there propagates automatically.
`compute_metrics_progression.py`, however, is a **separate, independent
implementation** — it redefines its own `WEEK_WINDOWS`,
`GENERAL_WINDOW_DAYS`, `forecast_window`, `ranges_overlap`, and its own
stop-after-hit truncation, rather than importing any of it. The two are
currently kept manually consistent (matching issue-date columns, identical
window/overlap definitions, identical stop-after-hit behavior, and identical
handling of `week4+later`'s open-ended upper bound — represented as
`pd.Timestamp.max` in both files rather than a huge `Timedelta`, to avoid an
int64-nanosecond overflow that a large-enough offset can trigger on some
pandas versions), but nothing enforces that automatically — if you ever edit
the window definitions or the stop-after-hit rule, make the same edit in
both files, or the gap matrix and the metrics table will silently start
scoring the data differently.

`compute_metrics_progression.py`'s stop-after-hit truncation is implemented
without a `groupby(...).apply(...)` call, on purpose: pandas 2.2+ excludes
the grouping column from what an `.apply()` callback sees (and therefore
returns), with no opt-out as of pandas 3.0 — grouping by `woreda_pcode` and
applying a per-group slicing function would have silently dropped
`woreda_pcode` from the result. Instead it computes, per district and in
`issue_date` order, a running count of hits strictly before each row via
`groupby(...).cumsum()`, then keeps only rows where that count is zero —
mathematically identical to "keep everything up to and including the first
hit," verified row-for-row against the old `.apply()`-based version, but
vectorized so every original column (including `woreda_pcode`, needed for
`--woredas_output`'s `adm3_pcode` column) survives intact.

**`--siloed` and `--keep_real_stop_point` are intentionally unique to
`compute_metrics_progression.py`** — they don't have (and aren't meant to
have) an equivalent in `compute_gap_matrix.py` or either `.xlsx` builder,
because those three scripts evaluate every issue-date column independently
per district rather than pooling rows across categories into MR/FAR/CSI;
there's no "which categories are in the pool" question to control there.
`--chirps_after_may`, `--enacts_after_may`, `--chirps_after_may15`, and
`--no_stop_after_hit`, by contrast, apply to all four analysis scripts
identically and are kept in sync the same way the window/stop-after-hit
logic is.

**`--categories` exists on three scripts but is not the same flag.**
`compute_metrics_progression.py`'s `--categories` controls the pooled
MR/FAR/CSI computation itself — a 6-value set (5 week categories plus
`uncertain`) that changes which output rows are produced and, combined with
`--siloed`, can change the underlying data pool. The two `.xlsx` builders'
`--categories` (added later, and independent of the above) is purely a
display filter over the 5 week categories — it never changes `n_issued`-style
pool composition or the stop-after-hit point, it only blanks out cells (and,
for `build_gap_matrix_by_category_xlsx.py`, legend rows) for categories not
selected. The two were kept deliberately separate rather than unified
behind one shared flag, since the `.xlsx` builders have no pooling step for
a `--siloed`-equivalent to act on in the first place.
