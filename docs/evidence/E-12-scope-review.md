# Evidence E-12: Scope review (FR-17, NFR-09)

Generated 2026-12-03T17:00:46+00:00 by `scripts/run_evidence.py` (Python 3.13.18, Linux). Synthetic data only.

Automated checks live in `tests/test_scope.py` and pass in E-01. Summary:

| Check | Result |
|---|---|
| Runtime dependency list | `fastapi>=0.110`, `uvicorn>=0.29`, `jinja2>=3.1`, `python-multipart>=0.0.9`, `httpx>=0.27`, `pydantic>=2.6`, `pypdf>=4.0`, `pypdfium2>=4.0`, `pillow>=10.0`; no mail, SMS or messaging library |
| Modules that import a network client | only `providers/anthropic.py` (the model adapter) |
| Full scenario run S1-S8 with `socket.connect` blocked | all checks pass; no egress attempted |
| Outbound message or draft-a-message feature | none exists in code, routes or templates |
| Screens or exports that state liability, validity, value or recommended action | none (pattern scan of templates and code) |
| Free-text matter summaries | none; the summary is assembled by fixed code from ledger records |
| Extraction prompt boundaries | prompt forbids assessing liability, value, settlement, recommending action, drafting messages |

## Interface review checklist

- Every list and item page shows lifecycle state, provenance label and source reference together (CT-08).
- AI candidates appear only under headings that say they are not confirmed; the matter view's question 1 excludes them.
- Every due date is shown as operational with the fixed notice that legal deadlines are not tracked (NFR-13).
- The model and prompt version are shown on every candidate and on the release banner (NFR-10).
