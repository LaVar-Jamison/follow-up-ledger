"""Shared fixtures. A seeded ledger with an approved local-rules release is built once per
session, then copied into a fresh in-memory database for each test (fast and isolated)."""
from __future__ import annotations

import pytest

from followup_ledger import acc, demo, scenarios
from followup_ledger.core import Ledger
from followup_ledger.settings import Settings

PASSWORD = "test-password-1"
TODAY = "2026-12-03"


@pytest.fixture(scope="session")
def template_ledger():
    s = Settings(db_path=":memory:", today=TODAY, sync_extraction=True)
    ledger, _, release = demo.build(s, password=PASSWORD)
    yield ledger
    ledger.close()


@pytest.fixture
def ledger(template_ledger):
    s = Settings(db_path=":memory:", today=TODAY, sync_extraction=True)
    fresh = Ledger(s)
    template_ledger.conn.backup(fresh.conn)
    yield fresh
    fresh.close()


@pytest.fixture
def who(ledger):
    """Actors: P paralegal, N second paralegal, I intake, A attorney, D administrator."""
    return scenarios.actors(ledger)


@pytest.fixture
def submit(ledger):
    def _submit(actor, matter_id, rel_path, kind="other"):
        return scenarios.submit(ledger, actor, matter_id, rel_path, kind)
    return _submit


def act(ledger, actor, item_id, action, **payload):
    return scenarios.do(ledger, actor, item_id, action, **payload)


def candidates(ledger, run_id):
    return scenarios.items_of_run(ledger, run_id)


def seed_item(ledger, subject):
    with ledger.read() as conn:
        return dict(conn.execute("SELECT * FROM item WHERE subject=?", (subject,)).fetchone())


__all__ = ["act", "candidates", "seed_item", "acc", "PASSWORD"]
