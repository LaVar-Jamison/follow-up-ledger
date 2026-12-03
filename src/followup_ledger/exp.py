"""EXP: Summary Export (I-11, FR-14, NFR-09, CT-08, CT-10).

Assembles the review-status summary for one matter by fixed code from ledger records.
No generated free text. Confirmed items and candidates are separate sections. Before a
file is released its counts are recomputed here, independently of QUE, and compared
with the matter view; on any difference no file is produced and the failure is logged
for the administrator.
"""
from __future__ import annotations

import csv
import html
import io

from . import acc, aud, cfg, dlm, que
from .core import Actor, Ledger
from .errors import LedgerError


class ReconciliationError(LedgerError):
    status = 500
    code = "export_not_reconciled"


def _independent_counts(ledger: Ledger, matter_id: str, closed_since: str | None) -> dict:
    lead = int(cfg.get(ledger, "lead_time_days"))
    today = ledger.clock.today()
    with ledger.read() as conn:
        def n(sql: str, *a) -> int:
            return conn.execute(sql, (matter_id, *a)).fetchone()[0]
        c = {
            "candidate": n("SELECT COUNT(*) FROM item WHERE matter_id=? AND state='CANDIDATE'"),
            "unassigned": n("SELECT COUNT(*) FROM item WHERE matter_id=? AND state='UNASSIGNED'"),
            "open": n("SELECT COUNT(*) FROM item WHERE matter_id=? AND state='OPEN'"),
            "escalated": n("SELECT COUNT(*) FROM item WHERE matter_id=? AND state='ESCALATED'"),
            "decided": n("SELECT COUNT(*) FROM item WHERE matter_id=? AND state='DECIDED'"),
            "conflicting": n("SELECT COUNT(*) FROM item WHERE matter_id=? AND trigger_type='conflicting'"
                             " AND state IN ('UNASSIGNED','OPEN','ESCALATED','DECIDED')"),
            "needs_rereview": n("SELECT COUNT(*) FROM item WHERE matter_id=? AND needs_rereview=1"
                                " AND state IN ('UNASSIGNED','OPEN','ESCALATED','DECIDED')"),
            "rejected": n("SELECT COUNT(*) FROM item WHERE matter_id=? AND state='REJECTED'"),
            "closed_since": n("SELECT COUNT(*) FROM item WHERE matter_id=? AND state='CLOSED' AND substr(closed_at,1,10) >= ?",
                              closed_since or "0000-00-00"),
        }
        opens = conn.execute("SELECT state, due_date FROM item WHERE matter_id=? AND state='OPEN'", (matter_id,)).fetchall()
    c["overdue"] = sum(dlm.due_status(dict(r), today, lead) == "overdue" for r in opens)
    c["due_soon"] = sum(dlm.due_status(dict(r), today, lead) == "due_soon" for r in opens)
    return c


COLUMNS = ["section", "item_id", "state", "trigger_type", "subject", "counterparty", "owner", "due_date",
           "due_kind", "due_basis", "provenance_label", "source"]


def build(ledger: Ledger, actor: Actor, matter_id: str, fmt: str = "csv", closed_since: str | None = None) -> tuple[str, str]:
    """Returns (content, media_type). Raises ReconciliationError when counts disagree."""
    view = que.matter_state(ledger, actor, matter_id, closed_since)   # authorization + logged view
    mine = _independent_counts(ledger, matter_id, closed_since)
    if mine != view["counts"]:
        with ledger.tx():
            aud.append(ledger, actor, "export_reconciliation_failed", matter_id=matter_id,
                       object_ref=f"matter:{matter_id}:summary", before=view["counts"], after=mine)
        raise ReconciliationError("Summary could not be produced. The administrator has been notified in the queue.")
    labels = view["label_names"]
    rows = []
    for section, items in (("confirmed", view["q1_missing_or_uncertain"]),
                           ("candidate (not confirmed)", view["q5_review"]["staff_review"])):
        for r in items:
            rows.append({"section": section, "item_id": r["item_id"], "state": r["state"],
                         "trigger_type": r["trigger_type"], "subject": r["subject"], "counterparty": r["counterparty"],
                         "owner": r.get("owner_name") or ("Attorney queue" if r["state"] == "ESCALATED" else "Unassigned"),
                         "due_date": r["due_date"] or "", "due_kind": r["due_kind"] or "", "due_basis": r["due_basis"] or "",
                         "provenance_label": labels.get(r["provenance_label"], r["provenance_label"]),
                         "source": r["source_label"]})
    with ledger.tx():
        aud.append(ledger, actor, "summary_exported", matter_id=matter_id, object_ref=f"matter:{matter_id}:summary",
                   after={"format": fmt, "counts": mine, "rows": len(rows)})
    m = view["matter"]
    if fmt == "csv":
        buf = io.StringIO()
        buf.write(f"# Review-status summary,{m['matter_id']},{m['client_name']},as of {view['today']}\n")
        buf.write("# Counts," + ",".join(f"{k}={v}" for k, v in mine.items()) + "\n")
        buf.write(f"# {dlm.NOTICE}\n")
        w = csv.DictWriter(buf, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
        return buf.getvalue(), "text/csv"
    e = html.escape
    parts = [f"<h1>Review-status summary: {e(m['matter_id'])} ({e(m['client_name'])})</h1>",
             f"<p>As of {e(view['today'])}. {e(dlm.NOTICE)}</p><table><tr>",
             "".join(f"<th>{e(k)}</th>" for k in mine), "</tr><tr>",
             "".join(f"<td>{v}</td>" for v in mine.values()), "</tr></table>"]
    for section in ("confirmed", "candidate (not confirmed)"):
        parts.append(f"<h2>{e(section.capitalize())}</h2><table><tr>"
                     + "".join(f"<th>{e(c)}</th>" for c in COLUMNS[1:]) + "</tr>")
        parts += ["<tr>" + "".join(f"<td>{e(str(r[c]))}</td>" for c in COLUMNS[1:]) + "</tr>"
                  for r in rows if r["section"] == section]
        parts.append("</table>")
    return "<!doctype html><meta charset=utf-8><title>Summary</title>" + "".join(parts), "text/html"


_ = acc
