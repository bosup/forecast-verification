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
| `week4+later` | 22 – open-ended |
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
- `1-Jun`, `9-Jun`, `16-Jun`, `23-Jun`, `30-Jun`, `7-Jul`, `14-Jul` — the
  forecast category string issued at each date (one of the 6 values above,
  or blank if none was issued)
- `chirps_observed` — observed onset date (blank/`#VALUE!` if none on file)
- `days_to_add_min`, `days_to_add_max` — offsets defining the reference band
  around `chirps_observed`
- `observed_after_may` — `TRUE`/`FALSE`/`#VALUE!`, used by `--chirps_after_may`
- `enacts_may` — `TRUE`/`FALSE`/`#VALUE!`, used by `--enacts_after_may`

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

## Should you upload `onset_message_progression.csv`?

That's a call only you can make, since it depends on things this repo
doesn't know about: whether the repo will be public or private, whether the
underlying woreda-level forecast/observation data has any
distribution restrictions from wherever it originated, and whether you want
the repo to be immediately runnable by anyone who clones it versus requiring
them to supply their own data file. A few options if you want a middle
ground: commit the real file only to a private repo; commit a small
anonymized/synthetic sample CSV (with the same columns) so the scripts are
runnable and testable without exposing real data; or omit the CSV entirely
and just describe the schema in this README (as above) so collaborators
know what to supply.

## Setup

```
pip install -r requirements.txt
```

Requires Python 3.9+.

## Script reference

### `compute_gap_matrix.py`

The shared module — defines the window/overlap math, the stop-after-hit
rule, and the `uncertain`-miss test that every other script here imports.
Run directly, it writes a plain CSV: one row per district, one column per
issue date, holding the signed gap (`0`/±N days) or blank, plus a row
`average` across whichever columns have a value.

```
python3 compute_gap_matrix.py [--chirps_after_may] [--enacts_after_may] \
    [--input onset_message_progression.csv] [--output progression_gap_matrix.csv]
```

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
  gap matrix exactly, that region is unevaluated by design

```
python3 build_gap_matrix_xlsx.py [--chirps_after_may] [--enacts_after_may] \
    [--input onset_message_progression.csv] [--output progression_gap_matrix.xlsx]
```

### `build_gap_matrix_by_category_xlsx.py`

Also imports directly from `compute_gap_matrix.py`. Same underlying numbers
as above, but colors each evaluated cell by **which category was actually
issued** (a 5-step, single-hue blue ordinal ramp — `week1` darkest, since
its window is closest to the issue date, down to `week4+later` lightest)
rather than by hit/early/late outcome.

```
python3 build_gap_matrix_by_category_xlsx.py [--chirps_after_may] [--enacts_after_may] \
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
python3 compute_metrics_progression.py [--chirps_after_may] [--enacts_after_may] \
    [--input onset_message_progression.csv] [--output progression_category_metrics.csv]
```

### `plot_metrics_by_category.py`

Reads a metrics CSV produced by `compute_metrics_progression.py` (no
hardcoded numbers) and draws a 4-bar-per-category chart (containment rate,
MR, FAR, CSI) for the 5 week categories. Does not currently plot the
`uncertain` row.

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
window/overlap definitions, identical stop-after-hit behavior), but nothing
enforces that automatically — if you ever edit the window definitions or the
stop-after-hit rule, make the same edit in both files, or the gap matrix and
the metrics table will silently start scoring the data differently.
