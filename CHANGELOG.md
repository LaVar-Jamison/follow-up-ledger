# Changelog

## 1.0.0 (2026-12-03): Final Project prototype

- First capability end to end on synthetic data: intake, document store with OCR, extraction through an approved
  release, deterministic checks (R5-R10), workflow controller with guards G1-G11, queues and the five-question
  matter view, deadline monitor, attorney queue and decisions, reconciled summary export, append-only audit.
- Administrator console: settings, release evaluation and approval, unassigned and orphaned items.
- Providers: local-rules (default), anthropic (adapter), null (negative control).
- 122 tests; evidence pack E-01 to E-13; design changes CH-9 to CH-20 recorded in `docs/architecture.md`.
