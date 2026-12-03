# Evidence pack (Assignment 2 Section 8.4)

Regenerate E-01 to E-12 with `python scripts/run_evidence.py`; screenshots with `python scripts/demo_walkthrough.py`
against a fresh `ledger demo`. All runs use synthetic data.

| ID | File | Shows | Does not show |
|---|---|---|---|
| E-01 | [E-01-test-report.md](E-01-test-report.md) | Full test suite result; every guard accepted and refused | |
| E-02 | [E-02-scenario-run-log.md](E-02-scenario-run-log.md) | S1-S8 in order with checks and before/after row counts | |
| E-03 | [E-03-evaluation-report.md](E-03-evaluation-report.md), `.json` | NFR-11 metrics for local-rules, dev and holdout, per document | Generalization to real documents or a hosted model |
| E-04 | [E-04-audit-reconstruction.md](E-04-audit-reconstruction.md) | Ordered history of 10 items; zero system-made consequential changes | |
| E-05 | [E-05-access-test-report.md](E-05-access-test-report.md) | Unauthorized user denied on every path; views logged | |
| E-06 | [E-06-model-request-log.md](E-06-model-request-log.md) | Exact fields sent to the provider | A live call to a hosted API |
| E-07 | [E-07-timing-log.md](E-07-timing-log.md) | View and filter times at 200 items; generation times | Network latency; hosted-model latency |
| E-08 | [E-08-usability-protocol.md](E-08-usability-protocol.md) | Protocol and sheet | **Not run yet** |
| E-09 | [E-09-export-reconciliation.md](E-09-export-reconciliation.md) | Counts reconciled on all five matters | |
| E-10 | [E-10-change-control.md](E-10-change-control.md) | Refused release, rule change, retirement, new approval | |
| E-11 | [E-11-synthetic-data-manifest.md](E-11-synthetic-data-manifest.md) | Hash of every data file; manifest enforcement | |
| E-12 | [E-12-scope-review.md](E-12-scope-review.md) | No messaging, egress only via the adapter, no judgment features | |
| E-13 | [../ai-development-log.md](../ai-development-log.md) | AI assistance, defects found, rejected outputs | |
| Screens | [screenshots/](screenshots/) | 18 screens of the demonstration path; `index.json` has captions and the NFR-07 layout check | |
