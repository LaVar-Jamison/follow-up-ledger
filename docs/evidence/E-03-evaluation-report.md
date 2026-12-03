# Evidence E-03: Evaluation report (NFR-11)

Generated 2026-12-03T17:00:43+00:00 by `scripts/run_evidence.py` (Python 3.13.18, Linux). Synthetic data only.

Provider `local-rules` (model version local-rules-1.0), prompt extract-v1, on 22 labeled synthetic documents (14 dev, 8 holdout; one holdout document is an image-only scan read by OCR).

| Metric | All | Dev | Holdout | Threshold | Met |
|---|---:|---:|---:|---|---|
| conflict_recall | 1.0 | 1.0 | 1.0 | >= 0.90 | yes |
| item_precision | 1.0 | 1.0 | 1.0 | >= 0.80 | yes |
| ungrounded_count | 0 | 0 | 0 | = 0 | yes |
| item_recall | 0.9231 | 0.9412 | 0.8889 | reported |  |
| supersede_recall | 1.0 | 1.0 | 1.0 | reported |  |
| duplicate_recall | 1.0 | 1.0 | 1.0 | reported |  |
| wrong-matter detection correct | 22/22 | | | reported | |
| escalations flagged / expected | 3/3 | | | reported | |

Counts: 24 of 24 produced items matched a label; 24 of 26 labeled items were found; 4 of 4 labeled conflicts were found.

**Missed items** (honest misses, kept in the set):

- `eval/E01-coastal-imaging-visit-summary.txt` (dev): incomplete, "images on disc will be mailed separately"
- `eval/H03-northgate-addendum.txt` (holdout): missing, "will follow once the provider signs them"

**Negative control.** The `null` provider (returns no candidates) scores conflict recall 0.0, item precision 0.0, so the release gate refuses it (scenario S6).

**Interpretation and limit.** The rule-based extractor and the documents were written in the same AI-assisted session, so perfect precision here shows that the pipeline, the deterministic checks and the release gate work end to end. It does not show that extraction generalizes to real correspondence. A hosted model must pass the same harness before it can be approved (run `ledger evaluate --provider anthropic` with an API key).
