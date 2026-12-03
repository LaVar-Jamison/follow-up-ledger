# Contributing

Thanks for your interest. This is a course prototype, so contributions are welcome as issues and small pull requests.

## Ground rules

1. **Synthetic data only.** Never add real client, medical, insurance or legal material. New documents go through
   `scripts/make_synthetic_data.py` and must be in `data/synthetic/MANIFEST.json`, or the app refuses to start.
2. **Human authority is not negotiable.** A change that lets the system confirm, merge, resolve, relabel or close
   anything, or lets an escalated item leave the attorney queue without an attorney decision, will not be merged.
3. **Only `wfc.py` changes item state; only `ext.py` calls a model.** Keep component boundaries as in `docs/architecture.md`.
4. **Changes to the prompt, extraction rules or escalation list** need a new release that passes `ledger evaluate`.

## Development setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest && ruff check src tests
```

## Pull requests

- One logical change per PR, with tests. Guard changes need an accepted and a refused test.
- Update `docs/traceability.md` if a requirement's implementation or evidence changes.
- If AI assistance produced material parts of the change, say what and how you verified it (see `docs/ai-development-log.md`).
- Commit messages: imperative subject line under 72 characters, body explaining why.
