# Evidence E-07: Timing log (NFR-01, NFR-02)

Generated 2026-12-03T20:32:58+00:00 by `scripts/run_evidence.py` (Python 3.13.18, Linux). Synthetic data only.

Matter M-1001 loaded with 200 items. 20 loads of the matter view and 20 overdue-queue filters through the web stack (FastAPI test client, in-process, no network latency).

| Measure | p95 | Median | Limit | Met |
|---|---:|---:|---|---|
| Matter view, 200 items | 0.037 s | 0.023 s | 3 s | yes |
| Overdue filter | 0.010 s | 0.008 s | 1 s | yes |

| Document | Submit + extract + check + create (s) | Limit |
|---|---:|---|
| E01-coastal-imaging-visit-summary.txt | 0.00 | 90 s |
| E05-bayline-settlement-offer.txt | 0.00 | 90 s |
| E08-northgate-visit-note.txt | 0.00 | 90 s |
| H08-seaside-scanned-followup.pdf | 0.46 | 90 s |

Limit of this evidence: in-process timing on one machine with the local-rules provider. It does not include office network latency or a hosted model's response time; NFR-02 with a hosted model is untested.
