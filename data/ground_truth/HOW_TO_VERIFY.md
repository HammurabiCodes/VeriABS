# How to verify the answer key

`answer_key_draft.csv` has 120 rows: 12 fields for each of the 10 deals. Each row has a value, the printed page number in the prospectus, and the exact sentence or table row it came from.

**These values were located with an automated text search and must be checked by a person before they count as ground truth.** The answer key is the yardstick for the whole study, so it cannot come from an AI without a human check. That is the same reason the study exists.

## For each row (about 1 minute per row)

1. Open the prospectus (EDGAR link from `config/deals.csv`, or the file in `data/raw/`).
2. Press Ctrl+F / Cmd+F and search for a few words from `source_quote`.
3. Check three things:
   - The **value** matches the filing.
   - It answers the **field's definition** in `config/data_dictionary.csv` (for example, *initial* reserve, not *required* reserve; balance-based share of new vehicles, not count-based).
   - The **page** is right (the printed number at the bottom of the page).
4. Type `yes` in `verified_by_zaina`, or correct the row and write what you changed in `notes`.

## Rows that need a decision from you

- **Ambiguous rows** (`ambiguous = yes`, 8 rows). Decide now, before any model output exists, whether each really is ambiguous. That rule protects the study from "explaining away" model errors later.
- **Honda overcollateralization** (2 rows marked `NOT_FOUND`). Search the Honda prospectus for "overcollateralization" to confirm it really isn't there.
- **Exeter column headers.** Confirm the first column of the composition table on page 58 is "New".

## When you finish

Save it as `answer_key.csv` (without `_draft`). From then on, it's frozen: any change has to be written in `notes` and applied to every deal.
