"""E-05 Access test report (FR-15, NFR-05, CT-01): an unauthorized user receives no items
through navigation, search, queue, export, source view or actions; authorized views are logged."""
import pytest

from conftest import seed_item
from followup_ledger import aud, doc, exp, que, wfc
from followup_ledger.errors import Forbidden


def test_navigation_denied(ledger, who):
    with pytest.raises(Forbidden):
        que.matter_state(ledger, who["N"], "M-1002")


def test_search_filters_to_authorized_matters(ledger, who):
    rows = que.search(ledger, who["N"], "request")
    assert rows and {r["matter_id"] for r in rows} <= {"M-1001", "M-1005"}


@pytest.mark.parametrize("name", ["review", "unassigned", "attorney", "due_soon", "overdue", "mine"])
def test_queues_filter_to_authorized_matters(ledger, who, name):
    assert all(r["matter_id"] in ("M-1001", "M-1005") for r in que.queue(ledger, who["N"], name))


def test_export_denied(ledger, who):
    with pytest.raises(Forbidden):
        exp.build(ledger, who["N"], "M-1002", "csv")


def test_source_view_denied(ledger, who):
    with ledger.read() as conn:
        did = conn.execute("SELECT document_id FROM source_document WHERE matter_id='M-1002'").fetchone()[0]
    with pytest.raises(Forbidden):
        doc.get_page(ledger, who["N"], did, 1)


def test_actions_denied(ledger, who):
    item = seed_item(ledger, "Store incident report request")
    with pytest.raises(Forbidden):
        wfc.act(ledger, who["N"], item["item_id"], "close", {"resolution_type": "record_obtained", "evidence_ref": "x"},
                item["version"])


def test_denials_and_views_are_logged(ledger, who):
    with pytest.raises(Forbidden):
        que.matter_state(ledger, who["N"], "M-1002")
    que.matter_state(ledger, who["P"], "M-1002")
    denied = aud.query(ledger, event_type="access_denied")
    views = aud.query(ledger, event_type="matter_view", matter_id="M-1002")
    assert denied[-1]["actor_id"] == "u-paralegal2" and denied[-1]["matter_id"] == "M-1002"
    assert views[-1]["actor_id"] == "u-paralegal" and views[-1]["at"]


def test_deactivated_user_loses_access_and_items_become_orphaned(ledger, who):
    with ledger.tx() as conn:
        conn.execute("UPDATE user SET active=0 WHERE user_id='u-paralegal2'")
    from followup_ledger.acc import is_authorized
    assert not is_authorized(ledger, who["N"], "M-1005")
    orphans = [r for r in que.queue(ledger, who["D"], "unassigned") if r["orphaned"]]
    assert any(r["subject"] == "Chiropractic billing ledger" for r in orphans)
