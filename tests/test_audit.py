"""E-04 Audit reconstruction (FR-16, NFR-08, CT-05)."""
import sqlite3

import pytest

from followup_ledger import aud, scenarios


@pytest.fixture
def after_scenarios(ledger):
    scenarios.run_all(ledger)
    return ledger


def test_audit_log_is_append_only(after_scenarios):
    with pytest.raises(sqlite3.IntegrityError):
        with after_scenarios.tx() as conn:
            conn.execute("UPDATE audit_event SET actor_id='someone' WHERE seq=1")
    with pytest.raises(sqlite3.IntegrityError):
        with after_scenarios.tx() as conn:
            conn.execute("DELETE FROM audit_event WHERE seq=1")
    with pytest.raises(sqlite3.IntegrityError):
        with after_scenarios.tx() as conn:
            conn.execute("DELETE FROM review_action")


def test_sequence_has_no_gaps_and_every_event_has_actor_and_time(after_scenarios):
    assert aud.verify_sequence(after_scenarios)["ok"]


def test_ten_sampled_items_reconstruct_in_order(after_scenarios):
    with after_scenarios.read() as conn:
        ids = [r[0] for r in conn.execute("SELECT item_id FROM item ORDER BY created_at LIMIT 10")]
    assert len(ids) == 10
    for iid in ids:
        events = aud.query(after_scenarios, item_id=iid)
        assert events, iid
        assert [e["seq"] for e in events] == sorted(e["seq"] for e in events)
        assert all(e["actor_id"] and e["at"] for e in events)
        assert events[0]["event_type"] in ("candidate_created", "item_registered")
        with after_scenarios.read() as conn:
            trail = conn.execute("SELECT COUNT(*) FROM review_action WHERE item_id=?", (iid,)).fetchone()[0]
        assert len(events) >= trail > 0, "every trail entry has a matching audit event"


def test_no_consequential_change_attributed_to_system(after_scenarios):
    with after_scenarios.read() as conn:
        bad = conn.execute("SELECT COUNT(*) FROM review_action WHERE actor_type='system'"
                           " AND action NOT IN ('created','flag_needs_rereview')").fetchone()[0]
        relabels = conn.execute("SELECT COUNT(*) FROM audit_event WHERE event_type='fact_relabel'"
                                " AND actor_type='system'").fetchone()[0]
        closed_by_system = conn.execute("SELECT COUNT(*) FROM item WHERE closed_by='system'").fetchone()[0]
    assert bad == 0 and relabels == 0 and closed_by_system == 0


def test_zero_escalated_items_closed_without_attorney_decision(after_scenarios):
    with after_scenarios.read() as conn:
        n = conn.execute(
            "SELECT COUNT(*) FROM item i WHERE i.state IN ('CLOSED','DECIDED','OPEN') AND EXISTS"
            " (SELECT 1 FROM escalation_decision e WHERE e.item_id=i.item_id) AND EXISTS"
            " (SELECT 1 FROM escalation_decision e WHERE e.item_id=i.item_id AND e.decided_by IS NULL)").fetchone()[0]
        attorney = conn.execute("SELECT COUNT(*) FROM escalation_decision e JOIN user u ON u.user_id=e.decided_by"
                                " WHERE u.role<>'attorney'").fetchone()[0]
    assert n == 0 and attorney == 0


def test_backup_and_restore_drill_keeps_audit_log_intact(after_scenarios, tmp_path):
    """NFR-14 stand-in: back up the database file, restore it, and confirm nothing in the audit log is lost."""
    import time

    from followup_ledger.core import Ledger
    from followup_ledger.settings import Settings

    backup = tmp_path / "backup.db"
    t = time.perf_counter()
    dest = sqlite3.connect(backup)
    after_scenarios.conn.backup(dest)
    dest.close()
    restored = Ledger(Settings(db_path=str(backup), today="2026-12-03"))
    elapsed = time.perf_counter() - t
    tables = ("audit_event", "item", "fact", "review_action", "source_document", "escalation_decision")
    with after_scenarios.read() as a, restored.read() as b:
        for t_ in tables:
            assert a.execute(f"SELECT COUNT(*) FROM {t_}").fetchone() == b.execute(f"SELECT COUNT(*) FROM {t_}").fetchone()
        assert a.execute("SELECT MAX(seq) FROM audit_event").fetchone() == b.execute("SELECT MAX(seq) FROM audit_event").fetchone()
    assert aud.verify_sequence(restored)["ok"] and elapsed < 4 * 3600
    restored.close()
