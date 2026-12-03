"""DLM: Deadline Monitor (I-10, FR-10, NFR-13, CT-17).

Derives due-soon and overdue from OPEN items, their operational due dates, the
configured lead time and the injectable clock. It never changes an owner, a state or
a value: overdue is computed at read time, so an overdue item keeps its named owner.
"""
from __future__ import annotations

from datetime import date, timedelta

from . import cfg
from .core import Ledger

NOTICE = ("Due dates here are operational follow-up dates only. Statutes of limitation and court "
          "deadlines are not tracked in the ledger; they stay in the system and with the person the "
          "office already assigns them to.")


def due_status(item: dict, today: date, lead_days: int) -> str | None:
    if item.get("state") != "OPEN" or not item.get("due_date"):
        return None
    due = date.fromisoformat(item["due_date"])
    if today > due:
        return "overdue"
    if today >= due - timedelta(days=lead_days):
        return "due_soon"
    return None


def scan(ledger: Ledger, matter_ids: list[str] | None = None, owner_id: str | None = None) -> dict:
    """Scheduled daily and on demand. Read only."""
    lead = int(cfg.get(ledger, "lead_time_days"))
    today = ledger.clock.today()
    q = "SELECT * FROM item WHERE state='OPEN' AND due_date IS NOT NULL"
    args: list = []
    if matter_ids is not None:
        if not matter_ids:
            return {"today": today.isoformat(), "lead_time_days": lead, "due_soon": [], "overdue": []}
        q += f" AND matter_id IN ({','.join('?' * len(matter_ids))})"
        args += matter_ids
    if owner_id:
        q += " AND owner_id=?"
        args.append(owner_id)
    with ledger.read() as conn:
        rows = [dict(r) for r in conn.execute(q + " ORDER BY due_date", args)]
    out = {"today": today.isoformat(), "lead_time_days": lead, "due_soon": [], "overdue": []}
    for r in rows:
        s = due_status(r, today, lead)
        if s:
            r["due_status"] = s
            out[s].append(r)
    return out
