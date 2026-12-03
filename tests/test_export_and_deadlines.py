"""EXP reconciliation (FR-14, CT-10, E-09) and DLM (FR-10, NFR-13)."""
import csv
import io

import pytest

from followup_ledger import aud, dlm, exp, que, scenarios


@pytest.mark.parametrize("mid", ["M-1001", "M-1002", "M-1003", "M-1004", "M-1005"])
def test_export_counts_match_view_on_every_matter(ledger, who, mid):
    scenarios.run_all(ledger)
    content, media = exp.build(ledger, who["D"], mid, "csv")
    counts_line = content.splitlines()[1]
    view = que.matter_state(ledger, who["D"], mid)["counts"]
    assert all(f"{k}={v}" in counts_line for k, v in view.items())
    rows = list(csv.DictReader(io.StringIO("\n".join(content.splitlines()[3:]))))
    confirmed = [r for r in rows if r["section"] == "confirmed"]
    cand = [r for r in rows if r["section"].startswith("candidate")]
    assert all(r["state"] != "CANDIDATE" for r in confirmed) and all(r["state"] == "CANDIDATE" for r in cand)
    assert all(r["provenance_label"] and r["source"] for r in rows)


def test_mismatch_produces_no_file_and_notifies(ledger, who, monkeypatch):
    real = que.counts
    monkeypatch.setattr(que, "counts", lambda *a, **k: real(*a, **k) | {"open": 999})
    with pytest.raises(exp.ReconciliationError):
        exp.build(ledger, who["D"], "M-1001", "csv")
    assert aud.query(ledger, event_type="export_reconciliation_failed")


def test_html_summary_is_fixed_code(ledger, who):
    content, media = exp.build(ledger, who["P"], "M-1001", "html")
    assert media == "text/html" and "Candidate (not confirmed)" in content and dlm.NOTICE in content


def test_due_status_boundaries():
    item = {"state": "OPEN", "due_date": "2026-12-10"}
    from datetime import date
    assert dlm.due_status(item, date(2026, 12, 6), 3) is None
    assert dlm.due_status(item, date(2026, 12, 7), 3) == "due_soon"
    assert dlm.due_status(item, date(2026, 12, 10), 3) == "due_soon"
    assert dlm.due_status(item, date(2026, 12, 11), 3) == "overdue"
    assert dlm.due_status(item | {"state": "CLOSED"}, date(2026, 12, 11), 3) is None


def test_seed_due_lists_on_demo_date(ledger, who):
    scan = dlm.scan(ledger)
    assert {r["subject"] for r in scan["overdue"]} == {"Crash report request"}
    assert {"Medical records request", "Chiropractic billing ledger"} <= {r["subject"] for r in scan["due_soon"]}
