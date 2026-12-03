"""QUE: Queues and Views (I-09, FR-09, NFR-01, NFR-04, NFR-07, CT-08). Read only.

Every row shows lifecycle state, provenance label and source reference together.
Candidates are always listed in their own, labeled section. Every matter view is logged.
"""
from __future__ import annotations

from . import acc, cfg, dlm
from .core import Actor, Ledger
from .errors import Invalid, NotFound

ACTIVE = ("UNASSIGNED", "OPEN", "ESCALATED", "DECIDED")
QUEUES = {
    "review": "Candidates awaiting staff review",
    "unassigned": "Unassigned and orphaned items",
    "attorney": "Escalated items awaiting an attorney decision",
    "due_soon": "Due soon",
    "overdue": "Overdue",
    "mine": "My open items",
}
BAND_ORDER = "CASE confidence_band WHEN 'high' THEN 0 WHEN 'medium' THEN 1 WHEN 'low' THEN 2 ELSE 3 END"


def _rows(ledger: Ledger, where: str, args: tuple, order: str = "i.created_at") -> list[dict]:
    q = ("SELECT i.*, m.client_name, u.name AS owner_name, u.active AS owner_active, d.filename AS src_filename,"
         " lu.name AS updated_by_name"
         " FROM item i JOIN matter m ON m.matter_id=i.matter_id LEFT JOIN user u ON u.user_id=i.owner_id"
         " LEFT JOIN source_document d ON d.document_id=i.src_document_id"
         " LEFT JOIN user lu ON lu.user_id=i.updated_by"
         f" WHERE {where} ORDER BY {order}")
    with ledger.read() as conn:
        return [dict(r) for r in conn.execute(q, args)]


def _in(ids: list[str]) -> str:
    return "(" + ",".join("?" * len(ids)) + ")"


def queue(ledger: Ledger, actor: Actor, name: str) -> list[dict]:
    if name not in QUEUES:
        raise NotFound("No such queue.")
    mids = acc.authorized_matters(ledger, actor)
    if not mids:
        return []
    scope = f"i.matter_id IN {_in(mids)}"
    if name == "review":
        rows = _rows(ledger, f"{scope} AND i.state='CANDIDATE'", tuple(mids), f"{BAND_ORDER}, i.created_at")
    elif name == "unassigned":
        rows = _rows(ledger, f"{scope} AND (i.state='UNASSIGNED' OR (i.state='OPEN' AND u.active=0))", tuple(mids))
        for r in rows:
            r["orphaned"] = r["state"] == "OPEN"
    elif name == "attorney":
        rows = _rows(ledger, f"{scope} AND i.state='ESCALATED'", tuple(mids))
    elif name in ("due_soon", "overdue"):
        ids = [r["item_id"] for r in dlm.scan(ledger, mids)[name]]
        rows = _rows(ledger, f"i.item_id IN {_in(ids)}", tuple(ids), "i.due_date") if ids else []
    else:
        rows = _rows(ledger, f"{scope} AND i.owner_id=? AND i.state='OPEN'", (*mids, actor.actor_id), "i.due_date")
    return decorate(ledger, rows)


def decorate(ledger: Ledger, rows: list[dict]) -> list[dict]:
    lead = int(cfg.get(ledger, "lead_time_days"))
    today = ledger.clock.today()
    for r in rows:
        r["due_status"] = dlm.due_status(r, today, lead)
        r["orphaned"] = r.get("orphaned") or (r["state"] == "OPEN" and r.get("owner_active") == 0)
        r["source_label"] = source_label(r)
    return rows


def source_label(r: dict) -> str:
    if r.get("src_document_id"):
        s = f"{r.get('src_filename') or r['src_document_id']}"
        if r.get("src_page"):
            s += f", p.{r['src_page']}"
            if r.get("src_line_start"):
                s += f" lines {r['src_line_start']}-{r.get('src_line_end') or r['src_line_start']}"
        return s + f" ({r['src_date']})"
    return f"{r.get('src_communication')} ({r['src_date']})"


def counts(ledger: Ledger, matter_id: str, closed_since: str | None = None) -> dict:
    """The matter view's counts. EXP recomputes these independently and compares (CT-10)."""
    rows = _rows(ledger, "i.matter_id=?", (matter_id,))
    rows = decorate(ledger, rows)
    c = {"candidate": 0, "unassigned": 0, "open": 0, "overdue": 0, "due_soon": 0, "escalated": 0,
         "decided": 0, "conflicting": 0, "needs_rereview": 0, "closed_since": 0, "rejected": 0}
    for r in rows:
        st = r["state"]
        if st == "CANDIDATE":
            c["candidate"] += 1
        elif st == "REJECTED":
            c["rejected"] += 1
        elif st == "CLOSED":
            if r["closed_at"] and (not closed_since or r["closed_at"][:10] >= closed_since):
                c["closed_since"] += 1
        else:
            c[st.lower()] += 1
            if r["trigger_type"] == "conflicting":
                c["conflicting"] += 1
            if r["needs_rereview"]:
                c["needs_rereview"] += 1
        if r.get("due_status"):
            c[r["due_status"]] += 1
    return c


def matter_state(ledger: Ledger, actor: Actor, matter_id: str, closed_since: str | None = None) -> dict:
    """I-09 GET /matters/{id}/state: the five questions as five labeled sections (FR-09, NFR-07)."""
    with ledger.read() as conn:
        m = conn.execute("SELECT * FROM matter WHERE matter_id=?", (matter_id,)).fetchone()
    if not m:
        raise NotFound("No such matter.")
    acc.require(ledger, actor, matter_id, "view")
    acc.log_view(ledger, actor, matter_id, f"matter:{matter_id}:state")
    rows = decorate(ledger, _rows(ledger, "i.matter_id=?", (matter_id,), "i.due_date IS NULL, i.due_date, i.created_at"))
    active = [r for r in rows if r["state"] in ACTIVE]
    candidates = [r for r in rows if r["state"] == "CANDIDATE"]
    order = {"conflicting": 0, "missing": 1, "incomplete": 2, "overdue": 3, "superseding": 4}
    return {
        "matter": dict(m),
        "today": ledger.clock.today().isoformat(),
        "counts": counts(ledger, matter_id, closed_since),
        "deadline_notice": dlm.NOTICE,
        "label_names": cfg.get(ledger, "label_names"),
        "q1_missing_or_uncertain": sorted(active, key=lambda r: (order[r["trigger_type"]], r["created_at"])),
        "q2_owner": active,
        "q3_due": [r for r in active if r["due_date"]] + [r for r in active if not r["due_date"]],
        "q4_evidence": active,
        "q5_review": {
            "staff_review": candidates,
            "attorney_review": [r for r in active if r["state"] == "ESCALATED"],
            "holds": [r for r in rows if r["wrong_matter_hold"] and r["state"] == "CANDIDATE"],
            "rereview": [r for r in active if r["needs_rereview"]],
            "duplicates": [r for r in rows if r["duplicate_candidate"] and r["state"] not in ("CLOSED", "REJECTED")],
        },
        "closed": [r for r in rows if r["state"] in ("CLOSED", "REJECTED")],
    }


def matters_for(ledger: Ledger, actor: Actor) -> list[dict]:
    mids = acc.authorized_matters(ledger, actor)
    if not mids:
        return []
    with ledger.read() as conn:
        ms = [dict(r) for r in conn.execute(f"SELECT * FROM matter WHERE matter_id IN {_in(mids)} ORDER BY matter_id", mids)]
    for m in ms:
        m["counts"] = counts(ledger, m["matter_id"])
    return ms


def search(ledger: Ledger, actor: Actor, text: str) -> list[dict]:
    """Search path for FR-15: results only from authorized matters."""
    if not text or len(text) > 100:
        raise Invalid("Enter 1 to 100 characters to search.")
    mids = acc.authorized_matters(ledger, actor)
    if not mids:
        return []
    like = f"%{text.lower()}%"
    rows = _rows(ledger, f"i.matter_id IN {_in(mids)} AND (lower(i.subject) LIKE ? OR lower(i.counterparty) LIKE ?)",
                 (*mids, like, like))
    return decorate(ledger, rows)
