# Evidence E-09: Export reconciliation

Generated 2026-12-03T20:32:54+00:00 by `scripts/run_evidence.py` (Python 3.13.18, Linux). Synthetic data only.

Each summary's counts are recomputed by EXP independently of the matter view and compared before the file is released (CT-10). Run after scenarios S1-S8.

| Matter | View counts | Export counts | Match | Confirmed rows | Candidate rows |
|---|---|---|---|---:|---:|
| M-1001 | candidate 1, open 4, overdue 1, due_soon 1, closed_since 2 | candidate 1, unassigned 0, open 4, escalated 0, decided 0, conflicting 0, needs_rereview 0, rejected 0, closed_since 2, overdue 1, due_soon 1 | yes | 4 | 1 |
| M-1002 | candidate 2, unassigned 2, open 2, closed_since 1 | candidate 2, unassigned 2, open 2, escalated 0, decided 0, conflicting 0, needs_rereview 0, rejected 0, closed_since 1, overdue 0, due_soon 0 | yes | 4 | 2 |
| M-1003 | candidate 1, open 1, needs_rereview 1, closed_since 1 | candidate 1, unassigned 0, open 1, escalated 0, decided 0, conflicting 0, needs_rereview 1, rejected 0, closed_since 1, overdue 0, due_soon 0 | yes | 1 | 1 |
| M-1004 | open 2 | candidate 0, unassigned 0, open 2, escalated 0, decided 0, conflicting 0, needs_rereview 0, rejected 0, closed_since 0, overdue 0, due_soon 0 | yes | 2 | 0 |
| M-1005 | candidate 1, open 1, due_soon 1 | candidate 1, unassigned 0, open 1, escalated 0, decided 0, conflicting 0, needs_rereview 0, rejected 0, closed_since 0, overdue 0, due_soon 1 | yes | 1 | 1 |
