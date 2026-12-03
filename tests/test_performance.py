"""E-07 timing (NFR-01, NFR-02) on a synthetic 200-item matter. Marked perf; runs in CI."""
import statistics
import time

import pytest
from fastapi.testclient import TestClient

from conftest import PASSWORD
from followup_ledger import wfc
from followup_ledger.web.app import create_app

pytestmark = pytest.mark.perf


def p95(xs):
    xs = sorted(xs)
    return xs[max(0, int(round(0.95 * len(xs))) - 1)]


def test_matter_view_and_filters_with_200_items(ledger, who):
    for i in range(200 - 3):
        wfc.register_item(ledger, who["P"], "M-1001", {
            "trigger_type": ["missing", "incomplete", "overdue"][i % 3], "subject": f"Synthetic load item {i:03d}",
            "counterparty": f"Load Provider {i % 17} (synthetic)", "src_communication": "Load test", "src_date": "2026-12-01",
            "owner_id": "u-paralegal", "due_date": f"2026-12-{(i % 28) + 1:02d}", "due_basis": "load test"})
    app = create_app(ledger=ledger, settings=ledger.settings)
    c = TestClient(app)
    c.post("/login", data={"user_id": "u-paralegal", "password": PASSWORD})
    loads, filters = [], []
    for _ in range(20):
        t = time.perf_counter()
        assert c.get("/matters/M-1001").status_code == 200
        loads.append(time.perf_counter() - t)
        t = time.perf_counter()
        assert c.get("/queues/overdue").status_code == 200
        filters.append(time.perf_counter() - t)
    print(f"\nmatter view p95 {p95(loads):.3f}s median {statistics.median(loads):.3f}s; "
          f"overdue filter p95 {p95(filters):.3f}s")
    assert p95(loads) <= 3.0 and p95(filters) <= 1.0


def test_generation_time_per_document(ledger, who, submit):
    times = []
    for name in ("E01-coastal-imaging-visit-summary.txt", "E05-bayline-settlement-offer.txt", "H08-seaside-scanned-followup.pdf"):
        t = time.perf_counter()
        res = submit(who["P"], "M-1002" if name.startswith(("E05", "H08")) else "M-1001", f"eval/{name}")
        times.append(time.perf_counter() - t)
        assert res["run"]["status"] == "EXTRACTED"
    assert max(times) <= 90
