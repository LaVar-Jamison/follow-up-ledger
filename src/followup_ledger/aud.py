"""AUD: append-only audit log (I-12, FR-16, CT-05).

Every registration, generation, review action, escalation, decision, closure,
reassignment, configuration change and matter view is appended here with the actor,
the time, and before/after values. The table rejects UPDATE and DELETE by trigger,
and `seq` is checked for gaps by `verify_sequence`.
"""
from __future__ import annotations

import json

from .core import Actor, Ledger, dumps


def append(ledger: Ledger, actor: Actor, event_type: str, *, matter_id: str | None = None,
           object_ref: str | None = None, before=None, after=None,
           model_version: str | None = None, prompt_version: str | None = None) -> int:
    """Append one event. Must be called inside the caller's transaction so that a failed
    append rolls back the change it describes (G11)."""
    cur = ledger.conn.execute(
        "INSERT INTO audit_event(at, actor_type, actor_id, event_type, matter_id, object_ref,"
        " before_json, after_json, model_version, prompt_version) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (ledger.clock.now(), actor.kind, actor.actor_id, event_type, matter_id, object_ref,
         dumps(before), dumps(after), model_version, prompt_version),
    )
    return int(cur.lastrowid)


def query(ledger: Ledger, *, item_id: str | None = None, matter_id: str | None = None,
          event_type: str | None = None, limit: int = 1000) -> list[dict]:
    clauses, args = [], []
    if item_id:
        clauses.append("object_ref = ?")
        args.append(f"item:{item_id}")
    if matter_id:
        clauses.append("matter_id = ?")
        args.append(matter_id)
    if event_type:
        clauses.append("event_type = ?")
        args.append(event_type)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    with ledger.read() as conn:
        rows = conn.execute(f"SELECT * FROM audit_event {where} ORDER BY seq LIMIT ?", (*args, limit)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["before"] = json.loads(d.pop("before_json")) if d["before_json"] else None
        d["after"] = json.loads(d.pop("after_json")) if d["after_json"] else None
        out.append(d)
    return out


def verify_sequence(ledger: Ledger) -> dict:
    """Integrity check: sequence has no gaps, and every event names an actor and a time."""
    with ledger.read() as conn:
        seqs = [r[0] for r in conn.execute("SELECT seq FROM audit_event ORDER BY seq")]
        missing_actor = conn.execute(
            "SELECT COUNT(*) FROM audit_event WHERE actor_id IS NULL OR actor_id = '' OR at IS NULL"
        ).fetchone()[0]
    gaps = [b for a, b in zip(seqs, seqs[1:]) if b != a + 1]
    return {"events": len(seqs), "gaps": gaps, "missing_actor_or_time": missing_actor,
            "ok": not gaps and missing_actor == 0}
