# Revised slides (8 December 2026)

Replacements for ten slides of the 14-slide deck (the Slides artifact "VeriABS: Verified AI for Asset-Backed Securities",
also in the project files under `presentation-deck/project/slides/`), with the numbers from the revised strict scoring.
Same markup and classes as the originals. These ten files are now live in that deck; the other four slides
(cover, problem, question, versions) did not change. Layout was checked at 1920×1080 with the deck's stylesheet and
fonts: every slide's content ends inside the bottom margin.

| Slide | What changed |
|---|---|
| headline.html | Revised strict counts (315, 315, V3 315 before and 309 after the gate, of 317); derived-credit V1 316 and original numbers in the footer; marked post-hoc |
| cost.html | Total tokens incl. thinking and verifier calls; grouping caveat (one 12-field call vs 8 collateral + 4 structural) |
| verify.html | Before/after the gate; accept/flag/withhold rates; the one stitched quote; shorter so the big numbers fit |
| fields.html | Revised field accuracy: structural terms no longer the weak spot |
| errors.html | 12 remaining errors under strict scoring (11 with derived credit) by type |
| takeaways.html | Sample caveat; time savings marked as untested |
| limits.html | Issuer overlap, two changes per comparison, audit, measurement |
| data.html | Footnote and notes: key frozen before the holdout run, 7 labels corrected afterwards (was "frozen before any model output") |
| design.html | Outcome table updated to the revised outcomes; scoring rules and labels marked as revised after the run |
| thanks.html | Repository marked "access on request"; "everything is reproducible" narrowed to recomputing scores from saved responses |
