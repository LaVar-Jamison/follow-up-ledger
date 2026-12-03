"""Workbench over HTTP: sign-in, CSRF, security headers, 403 without data, and a full
paralegal path through the pages."""
import re

import pytest
from fastapi.testclient import TestClient

from conftest import PASSWORD
from followup_ledger.web.app import create_app


@pytest.fixture
def app(ledger):
    return create_app(ledger=ledger, settings=ledger.settings)


def client_for(app, user_id):
    c = TestClient(app)
    r = c.post("/login", data={"user_id": user_id, "password": PASSWORD}, follow_redirects=False)
    assert r.status_code == 303, r.text
    page = c.get("/")
    c.csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
    return c


def test_login_required(app):
    r = TestClient(app).get("/matters/M-1001", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_bad_password_refused_and_logged(app, ledger):
    r = TestClient(app).post("/login", data={"user_id": "u-paralegal", "password": "nope"})
    assert r.status_code == 403
    with ledger.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM audit_event WHERE event_type='login_failure'").fetchone()[0] == 1


def test_security_headers(app):
    r = TestClient(app).get("/login")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"


def test_csrf_required_on_post(app, ledger):
    c = client_for(app, "u-paralegal")
    with ledger.read() as conn:
        iid, ver = conn.execute("SELECT item_id, version FROM item WHERE subject='Store incident report request'").fetchone()
    r = c.post(f"/items/{iid}/actions", data={"action": "flag_escalation", "reason": "x", "expected_version": ver})
    assert r.status_code == 403


def test_unauthorized_matter_returns_403_without_item_data(app):
    c = client_for(app, "u-paralegal2")
    r = c.get("/matters/M-1002")
    assert r.status_code == 403 and "Store incident report" not in r.text and "Oyelaran" not in r.text
    assert c.get("/api/matters/M-1002/state").status_code == 403
    assert c.get("/matters/M-1002/summary").status_code == 403


def test_paralegal_path_through_pages(app, ledger):
    c = client_for(app, "u-paralegal")
    assert "What is missing or uncertain?" in c.get("/matters/M-1001").text
    path = ledger.settings.data_dir / "eval/E01-coastal-imaging-visit-summary.txt"
    r = c.post("/matters/M-1001/documents", data={"csrf": c.csrf, "kind": "medical_record", "received_date": "2026-12-03"},
               files={"file": (path.name, path.read_bytes(), "text/plain")}, follow_redirects=True)
    assert r.status_code == 200 and "EXTRACTED" in r.text and "Candidates from this run" in r.text
    iid = re.search(r'href="/items/(IT-[0-9a-f]+)">Conflicting', r.text)[1]
    page = c.get(f"/items/{iid}").text
    ver = re.search(r'name="expected_version" value="(\d+)"', page)[1]
    r = c.post(f"/items/{iid}/actions", data={"csrf": c.csrf, "action": "confirm", "expected_version": ver,
                                               "owner_id": "u-paralegal", "due_date": "2026-12-10", "due_basis": "5 days"},
               follow_redirects=True)
    assert "confirm recorded. State: OPEN" in r.text
    # a refused action re-renders the page with a named reason and a 409
    ver = re.search(r'name="expected_version" value="(\d+)"', r.text)[1]
    r = c.post(f"/items/{iid}/actions", data={"csrf": c.csrf, "action": "close", "expected_version": ver,
                                               "resolution_type": "conflict_resolved", "evidence_ref": "x"})
    assert r.status_code == 409 and "resolve conflict" in r.text
    src = c.get(f"/documents/{re.search(r'/documents/(DOC-[0-9a-f]+)/pages', page)[1]}/pages/1?hl=9-9")
    assert src.status_code == 200 and 'class="ln hl"' in src.text
    csv = c.get("/matters/M-1001/summary?format=csv")
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")


def test_attorney_and_admin_pages(app):
    a = client_for(app, "u-attorney")
    assert a.get("/queues/attorney").status_code == 200
    assert a.get("/admin").status_code == 403
    d = client_for(app, "u-admin")
    r = d.get("/admin")
    assert r.status_code == 200 and "Extraction releases" in r.text
    assert d.get("/audit").status_code == 200


def test_json_api_contract(app, ledger):
    c = TestClient(app)
    csrf = c.post("/api/login", json={"user_id": "u-paralegal", "password": PASSWORD}).json()["csrf"]
    r = c.post("/api/matters/M-1002/items", headers={"X-CSRF-Token": csrf},
               json={"trigger_type": "missing", "subject": "Ambulance run report",
                     "counterparty": "County EMS (synthetic)", "src_communication": "Phone call", "src_date": "2026-12-02"})
    assert r.status_code == 201 and r.json()["state"] == "UNASSIGNED"
    item = r.json()
    r = c.post(f"/api/items/{item['item_id']}/actions", headers={"X-CSRF-Token": csrf},
               json={"action": "close", "payload": {}, "expected_version": item["version"]})
    assert r.status_code == 409 and r.json()["error"].startswith("g6")
    r = c.post(f"/api/items/{item['item_id']}/actions", headers={"X-CSRF-Token": csrf},
               json={"action": "assign", "payload": {"owner_id": "u-paralegal"}, "expected_version": 99})
    assert r.status_code == 409 and r.json()["error"] == "stale_version"
    assert c.post("/api/matters/M-1002/items", json={}).status_code == 403   # no CSRF header


def test_templates_have_no_inline_style_attributes():
    """The Content-Security-Policy (style-src 'self') blocks inline style attributes, so none may exist."""
    from pathlib import Path

    import followup_ledger.web.app as web_app
    for p in (Path(web_app.__file__).parent / "templates").glob("*.html"):
        assert 'style="' not in p.read_text(), p.name
