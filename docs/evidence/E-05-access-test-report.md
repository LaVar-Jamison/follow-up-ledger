# Evidence E-05: Access test report (FR-15, NFR-05)

Generated 2026-12-03T20:32:56+00:00 by `scripts/run_evidence.py` (Python 3.13.18, Linux). Synthetic data only.

Test user: Noah Reyes (u-paralegal2, paralegal), authorized for M-1001 and M-1005 only. Target: M-1002.

| Path | Result |
|---|---|
| Direct navigation (matter view) | 403 You are not authorized for this matter. |
| Export (summary) | 403 You are not authorized for this matter. |
| Source document page | 403 You are not authorized for this matter. |
| Item action (close) | 403 You are not authorized for this matter. |
| Search 'request' | 3 results, matters ['M-1001'] |
| Queue 'review' | matters none |
| Queue 'unassigned' | matters none |
| Queue 'attorney' | matters none |
| Queue 'due_soon' | matters ['M-1001', 'M-1005'] |
| Queue 'overdue' | matters ['M-1001'] |
| Queue 'mine' | matters ['M-1005'] |

Access log: 4 denials recorded with person and time; authorized views logged, for example `u-paralegal` viewed `matter:M-1002:state` at 2026-12-03T20:32:56.

HTTP-level checks (403 with no item data in the body, CSRF, session required) are in `tests/test_web.py`.
