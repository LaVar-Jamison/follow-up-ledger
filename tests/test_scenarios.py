"""E-02: scenarios S1-S8 from Section 2.6, each as an executable end-to-end check."""
import pytest

from followup_ledger import scenarios


@pytest.mark.parametrize("fn", scenarios.ALL, ids=[f.__name__.upper() for f in scenarios.ALL])
def test_scenario(ledger, fn):
    run = fn(ledger)
    failed = [d for d, ok in run.checks if not ok]
    assert not failed, f"{run.scenario} failed checks: {failed}\nlog: {run.log}"


def test_all_scenarios_in_sequence_on_one_ledger(ledger):
    runs = scenarios.run_all(ledger)
    assert all(r.passed for r in runs)
    assert "S1" in scenarios.render_markdown(runs)
