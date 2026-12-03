.PHONY: install demo serve test lint scenarios evaluate evidence screenshots clean
TODAY ?= 2026-12-03

install:
	pip install -e ".[dev]"

demo:
	ledger demo --reset --today $(TODAY)

serve:
	ledger serve --today $(TODAY)

test:
	pytest

lint:
	ruff check src tests

scenarios:
	ledger scenarios

evaluate:
	ledger evaluate

evidence:
	python scripts/run_evidence.py

screenshots:
	python scripts/demo_walkthrough.py

clean:
	rm -rf var .pytest_cache .ruff_cache
