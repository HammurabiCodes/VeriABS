# How to verify the answer key

**Work in `answer_key_review.xlsx`, not the CSV.** Excel changes numbers when it saves a CSV (for example 82495 becomes "82,495.00" and 0 becomes "-"). The review sheet stores every cell as text, sorts the rows you must check to the top, colors them by type, and has a clickable EDGAR link per row. When you're done, run `python scripts/make_review_sheet.py import` to write `answer_key.csv`.

The answer key has 360 rows: 12 fields for each of the 30 deals. Each row has a value, the printed page number in the prospectus, and the exact sentence or table row it came from.

**These values were located with an automated text search and must be checked by a person before they count as ground truth.** The answer key is the yardstick for the whole study, so it cannot come from an AI without a human check. That is the same reason the study exists.

## Which rows to check: the `check_type` column

| check_type | Rows | What to do |
|---|---|---|
| `full_check` | 120 | The first 10 deals. Check every row. |
| `must_find` | 34 | The search could not find the value. Find it yourself, fill in `value`, `page` and `source_quote` (or write `NOT_FOUND` if the filing does not state it). |
| `random_sample` | 52 | A random 25% of the located rows on the 20 new deals (fixed random seed, so the sample can be reproduced). Check every one. |
| `not_sampled` | 154 | Not checked by hand. Their accuracy is estimated from the random sample. |

**Why a random sample is acceptable:** checking a random subset and reporting its error rate is standard audit practice. If the sample finds **more than 2 wrong rows out of 52**, the search is not reliable enough: check the `not_sampled` rows too. Report the sample result in your paper either way ("a random 25% audit of the extra deals found X errors").

## For each row (about 1 minute per row)

1. Open the prospectus (EDGAR link built from `config/deals.csv`, or the file in `data/raw/`).
2. Press Cmd+F and search for a few words from `source_quote`.
3. Check three things:
   - The **value** matches the filing.
   - It answers the **field's definition** in `config/data_dictionary.csv` (for example, *initial* reserve, not *required* reserve; balance-based share of new vehicles, not count-based).
   - The **page** is right (the printed number at the bottom of the page; `cover` means the cover page).
4. Pick `yes` in `verified_by_zaina`, or correct the row, pick `corrected`, and write what you changed in `notes`.

## Rows that need a decision from you

- **Ambiguous rows** (`ambiguous = yes`, 23 rows, mostly target overcollateralization stated as a formula). Decide now, before any model output exists, whether each really is ambiguous. That rule protects the study from "explaining away" model errors later.
- **NOT_FOUND rows** (Honda overcollateralization). Search for "overcollateralization" to confirm it really isn't there.
- **Column headers** in Exeter, GM Financial and Santander tables: confirm the first column is "New".

## When you finish

Run `python scripts/make_review_sheet.py import`. It writes `answer_key.csv` and tells you how many required rows are still unchecked. From then on, it's frozen: any change has to be written in `notes` and applied to every deal.
