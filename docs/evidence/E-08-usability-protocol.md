# Evidence E-08: Five-question usability protocol (NFR-07, FR-09)

**Status: not yet run.** This protocol and sheet are ready for three testers (classmates stand in for staff, as
Assignment 2 Section 8.1 planned). Classmates measure layout clarity, not real paralegal performance. The automated
part of NFR-07 (all five sections visible at 1366x768 without scrolling) is verified by
`scripts/demo_walkthrough.py` (see `screenshots/index.json`, `nfr07_layout_check`).

## Setup

1. `ledger demo --reset --today 2026-12-03` then `ledger serve --today 2026-12-03`.
2. Browser window at 1366x768. Sign the tester in as `u-attorney` (sees all five matters, has not worked them).
3. Tester has not seen the ledger before. Give no explanation of labels.

## Procedure (per tester, five matters M-1001 to M-1005)

For each matter, open the matter page, start the timer, ask each question, and stop when the tester points at the answer.

| Matter | Q1 missing/uncertain (s) | Q2 owner (s) | Q3 due (s) | Q4 evidence (s) | Q5 awaiting review (s) | Used source link? | Label misunderstood? |
|---|---|---|---|---|---|---|---|
| M-1001 | | | | | | | |
| M-1002 | | | | | | | |
| M-1003 | | | | | | | |
| M-1004 | | | | | | | |
| M-1005 | | | | | | | |

**Pass condition:** every answer located within 30 seconds, and no label needs explanation.
**Baseline comparison (FR-09):** time and places consulted without the ledger, measured in the discovery session.
