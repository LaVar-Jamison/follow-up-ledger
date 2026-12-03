"""WFC: Workflow Controller. The only component that changes item state (Section 7.6).

Every change validates against guards G1 to G11, then writes the item change, the
review action (the item's trail) and the audit event in one transaction (G11).
The system actor may create candidates (G1) and set flags; every other action by
the system is refused (G10). Role permissions live here, not in the interface (CT-04).
"""
from __future__ import annotations

import json

from . import acc, aud, cfg
from .chk import CheckResult, escalation_match, find_duplicates
from .core import SYSTEM, Actor, Ledger, dumps, new_id
from .db import LABELS, TRIGGERS
from .errors import Forbidden, GuardViolation, Invalid, NotFound, StaleVersion
from .norm import is_iso_date, normalize_value

ACTIONS = ("confirm", "correct", "reject", "assign", "flag_escalation", "unescalate", "merge", "keep_both",
           "resolve_conflict", "decide", "close", "reassign_matter", "clear_rereview")

# Which roles may perform which action (CT-04). "intake" is further limited to intake-stage items.
ROLE_PERMISSIONS = {
    "confirm": {"paralegal", "intake"},
    "correct": {"paralegal", "intake"},
    "reject": {"paralegal", "intake"},
    "assign": {"paralegal", "intake", "administrator"},
    "flag_escalation": {"paralegal", "intake", "attorney"},
    "unescalate": set(),
    "merge": {"paralegal"},
    "keep_both": {"paralegal"},
    "resolve_conflict": {"paralegal"},
    "decide": {"attorney"},
    "close": {"paralegal", "intake", "attorney"},
    "reassign_matter": {"paralegal", "administrator"},
    "clear_rereview": {"paralegal", "intake"},
}
REGISTER_ROLES = {"paralegal", "intake"}
PERSON_LABELS = {"client_allegation", "verified", "attorney_conclusion"}
TRACKED = ("trigger_type", "subject", "counterparty", "state", "provenance_label", "owner_id", "due_date",
           "due_basis", "due_kind", "escalation_match", "escalation_condition", "wrong_matter_hold",
           "needs_rereview", "duplicate_candidate", "resolution_type", "evidence_ref", "closed_by", "closed_at",
           "accepted_fact_id", "resolution_basis", "matter_id")


# --------------------------------------------------------------------------- helpers

def get_item(ledger: Ledger, item_id: str) -> dict:
    row = ledger.conn.execute("SELECT * FROM item WHERE item_id=?", (item_id,)).fetchone()
    if not row:
        raise NotFound("No such item.")
    return dict(row)


def _source_cols(src: dict) -> dict:
    return {"src_document_id": src.get("document_id"), "src_communication": src.get("communication"),
            "src_date": src.get("date"), "src_page": src.get("page"), "src_line_start": src.get("line_start"),
            "src_line_end": src.get("line_end"), "src_passage": src.get("passage")}


def _insert(conn, table: str, row: dict) -> None:
    cols = ", ".join(row)
    conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))


def _trail(ledger: Ledger, actor: Actor, item: dict, action: str, before: dict | None, after: dict | None,
           reason: str | None = None, extra_event: str | None = None) -> None:
    ledger.conn.execute(
        "INSERT INTO review_action(action_id, item_id, action, actor_type, actor_id, at, before_json, after_json, reason)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (new_id("RA"), item["item_id"], action, actor.kind, actor.actor_id, ledger.clock.now(),
         dumps(before), dumps(after), reason))
    aud.append(ledger, actor, extra_event or f"item_{action}", matter_id=item["matter_id"],
               object_ref=f"item:{item['item_id']}", before=before,
               after=(after or {}) | ({"reason": reason} if reason else {}),
               model_version=item.get("model_version"), prompt_version=item.get("prompt_version"))


def _apply(ledger: Ledger, actor: Actor, item: dict, changes: dict, action: str,
           reason: str | None = None, note: dict | None = None) -> dict:
    """Update an item (optimistic version check), then write its trail entry and audit event."""
    before = {k: item[k] for k in changes if k in TRACKED and item.get(k) != changes[k]}
    after = {k: changes[k] for k in before}
    sets = ", ".join(f"{k}=?" for k in changes)
    cur = ledger.conn.execute(
        f"UPDATE item SET {sets}, version=version+1, updated_by=?, updated_at=? WHERE item_id=? AND version=?",
        (*changes.values(), actor.actor_id, ledger.clock.now(), item["item_id"], item["version"]))
    if cur.rowcount != 1:
        raise StaleVersion("This item changed while you were working on it. Reload to see the current version.")
    _trail(ledger, actor, item, action, before, after | (note or {}), reason)
    return get_item(ledger, item["item_id"])


def _require_person(actor: Actor) -> None:
    if actor.is_system:
        raise GuardViolation("G10: the system actor may only create candidates and set flags.", code="g10")


def _is_intake_stage(ledger: Ledger, item: dict, actor: Actor) -> bool:
    if item["created_by"] == actor.actor_id:
        return True
    if item["src_document_id"]:
        row = ledger.conn.execute("SELECT kind FROM source_document WHERE document_id=?",
                                  (item["src_document_id"],)).fetchone()
        return bool(row and row["kind"] == "intake_form")
    return False


def _check_role(ledger: Ledger, actor: Actor, action: str, item: dict) -> None:
    allowed = ROLE_PERMISSIONS[action]
    if actor.role not in allowed:
        raise Forbidden(f"Your role ({actor.role}) may not perform '{action}'.")
    if actor.role == "intake" and action not in ("flag_escalation",) and not _is_intake_stage(ledger, item, actor):
        raise Forbidden("Intake specialists act only on intake-stage items.")


def _validate_owner(ledger: Ledger, owner_id: str, matter_id: str) -> None:
    row = ledger.conn.execute("SELECT active FROM user WHERE user_id=?", (owner_id,)).fetchone()
    if not row or not row["active"]:
        raise Invalid("The owner must be an active user.")
    if not ledger.conn.execute("SELECT 1 FROM matter_access WHERE user_id=? AND matter_id=?",
                               (owner_id, matter_id)).fetchone():
        raise Invalid("The owner must be authorized for this matter.")


def _ownership(ledger: Ledger, payload: dict, matter_id: str, require_all: bool = False) -> tuple[dict, bool]:
    """G3: returns (ownership fields, complete). due_kind can only be 'operational' (NFR-13)."""
    owner, due, basis = payload.get("owner_id") or None, payload.get("due_date") or None, payload.get("due_basis") or None
    kind = payload.get("due_kind") or "operational"
    if kind != "operational":
        raise Invalid("Only operational due dates exist here. Statutes of limitation and court deadlines are not tracked in the ledger.")
    if due and not is_iso_date(due):
        raise Invalid("Due date must be a calendar date (YYYY-MM-DD).")
    if owner:
        _validate_owner(ledger, owner, matter_id)
    complete = bool(owner and due and basis and basis.strip())
    if require_all and not complete:
        raise Invalid("Owner, due date and due-date basis are all required to open an item (G3).")
    fields = {"owner_id": owner, "due_date": due, "due_basis": basis.strip() if basis else None,
              "due_kind": "operational" if (due or basis) else None}
    return fields, complete


def _relabel_fact(ledger: Ledger, actor: Actor, fact_id: str, label: str, matter_id: str) -> None:
    row = ledger.conn.execute("SELECT provenance_label FROM fact WHERE fact_id=?", (fact_id,)).fetchone()
    if row and row[0] != label:
        ledger.conn.execute("UPDATE fact SET provenance_label=? WHERE fact_id=?", (label, fact_id))
        aud.append(ledger, actor, "fact_relabel", matter_id=matter_id, object_ref=f"fact:{fact_id}",
                   before={"provenance_label": row[0]}, after={"provenance_label": label})


def _item_facts(ledger: Ledger, item_id: str) -> list[dict]:
    return [dict(r) for r in ledger.conn.execute(
        "SELECT f.*, x.role FROM item_fact x JOIN fact f ON f.fact_id=x.fact_id WHERE x.item_id=?"
        " ORDER BY x.role, f.created_at", (item_id,))]


def _open_escalation(ledger: Ledger, actor: Actor, item: dict, condition: str, flagged_by: str, flagged_at: str) -> str:
    did = new_id("ESC")
    _insert(ledger.conn, "escalation_decision", {"decision_id": did, "item_id": item["item_id"], "condition": condition,
                                                 "flagged_by": flagged_by, "flagged_at": flagged_at})
    aud.append(ledger, actor, "escalation_routed", matter_id=item["matter_id"], object_ref=f"item:{item['item_id']}",
               after={"condition": condition, "flagged_by": flagged_by, "decision_id": did})
    return did


def _resolution_types(ledger: Ledger, trigger: str) -> list[str]:
    return cfg.get(ledger, "resolution_types").get(trigger, [])


# ---------------------------------------------------------------- G1: candidates

def create_candidates(ledger: Ledger, run: dict, document: dict, result: CheckResult, release: dict) -> list[str]:
    """I-07 createCandidates. All or nothing in one transaction; actor is the system (G1, R11).

    Every created item is CANDIDATE with label 'extracted', carries a grounded passage, a source
    reference, and the model and prompt version. Flags set here are the only system state changes.
    """
    created: list[str] = []
    now = ledger.clock.now()
    with ledger.tx() as conn:
        fact_ids: dict[str, str] = {}
        for f in result.facts:
            fid = new_id("FA")
            fact_ids[f.key] = fid
            _insert(conn, "fact", {"fact_id": fid, "matter_id": document["matter_id"], "item_id": None,
                                   "fact_type": f.fact_type, "subject_key": f.subject_key, "value": f.value,
                                   "norm_value": f.norm_value, "provenance_label": "extracted",
                                   **_source_cols(f.source | {"document_id": document["document_id"],
                                                              "date": document["received_date"]}),
                                   "run_id": run["run_id"], "created_by": SYSTEM.actor_id, "created_at": now})
            aud.append(ledger, SYSTEM, "fact_extracted", matter_id=document["matter_id"], object_ref=f"fact:{fid}",
                       after={"fact_type": f.fact_type, "subject_key": f.subject_key, "value": f.value},
                       model_version=release["model_version"], prompt_version=release["prompt_version"])

        for p in result.items:
            src = p.source
            if not (src.get("passage") and src.get("page")):
                raise GuardViolation("G1: a candidate must carry a grounded source passage.", code="g1")
            if p.trigger_type not in TRIGGERS:
                raise GuardViolation(f"G1: unknown trigger type '{p.trigger_type}'.", code="g1")
            iid = new_id("IT")
            row = {"item_id": iid, "matter_id": document["matter_id"], "trigger_type": p.trigger_type,
                   "subject": p.subject[:300], "counterparty": p.counterparty, "state": "CANDIDATE",
                   "provenance_label": "extracted",
                   **_source_cols(src | {"document_id": document["document_id"], "date": document["received_date"]}),
                   "run_id": run["run_id"], "model_version": release["model_version"],
                   "prompt_version": release["prompt_version"], "confidence_band": p.confidence_band,
                   "escalation_match": int(bool(p.escalation_condition)),
                   "escalation_condition": p.escalation_condition, "wrong_matter_hold": int(p.wrong_matter_hold),
                   "duplicate_candidate": int(bool(p.duplicate_of)),
                   "identifying_json": json.dumps(p.identifying) if p.identifying else None,
                   "created_by": SYSTEM.actor_id, "created_at": now, "updated_by": SYSTEM.actor_id, "updated_at": now}
            _insert(conn, "item", row)
            for ref, role in p.fact_refs:
                fid = fact_ids[ref[4:]] if ref.startswith("new:") else ref[5:]
                conn.execute("INSERT OR IGNORE INTO item_fact VALUES (?,?,?)", (iid, fid, role))
                if ref.startswith("new:") and role == "subject":
                    conn.execute("UPDATE fact SET item_id=? WHERE fact_id=? AND item_id IS NULL", (iid, fid))
            for target in p.duplicate_of:
                _insert(conn, "item_link", {"link_id": new_id("LK"), "kind": "duplicate_of", "from_id": iid, "to_id": target})
            for target in p.supersedes_items:
                _insert(conn, "item_link", {"link_id": new_id("LK"), "kind": "supersedes", "from_id": iid, "to_id": target})
            for target in p.conflict_with_items:
                _insert(conn, "item_link", {"link_id": new_id("LK"), "kind": "conflicts_with", "from_id": iid, "to_id": target})
            item = get_item(ledger, iid)
            flags = {k: row[k] for k in ("escalation_match", "wrong_matter_hold", "duplicate_candidate") if row[k]}
            _trail(ledger, SYSTEM, item, "created", None,
                   {"state": "CANDIDATE", "provenance_label": "extracted", "kind": p.kind, **flags,
                    "escalation_condition": p.escalation_condition, "duplicate_of": p.duplicate_of,
                    "supersedes": p.supersedes_items, "conflicts_with": p.conflict_with_items},
                   extra_event="candidate_created")
            created.append(iid)

        # R9: flag dependents for re-review. Values are not changed.
        new_by_kind = [i for i, p in zip(created, result.items) if p.kind == "supersede"]
        for target in result.rereview_targets:
            item = get_item(ledger, target)
            if not item["needs_rereview"]:
                _apply(ledger, SYSTEM, item, {"needs_rereview": 1}, "flag_needs_rereview",
                       note={"new_source": document["document_id"], "superseding_items": new_by_kind})

        conn.execute("UPDATE extraction_run SET status='EXTRACTED', finished_at=?, created_count=? WHERE run_id=?",
                     (ledger.clock.now(), len(created), run["run_id"]))
        aud.append(ledger, SYSTEM, "run_extracted", matter_id=document["matter_id"], object_ref=f"run:{run['run_id']}",
                   after={"created": len(created), "facts": len(result.facts), "dropped": len(result.dropped),
                          "wrong_matter": result.wrong_matter},
                   model_version=release["model_version"], prompt_version=release["prompt_version"])
    return created


# ------------------------------------------------------------- I-02 registration

def register_item(ledger: Ledger, actor: Actor, matter_id: str, fields: dict) -> dict:
    """I-02: hand registration by staff. Lands OPEN when owner, due date and basis are given,
    otherwise UNASSIGNED; ESCALATED if it matches the escalation list (R10 applied to manual items)."""
    _require_person(actor)
    if actor.role not in REGISTER_ROLES:
        raise Forbidden("Only paralegals and intake specialists register items.")
    acc.require(ledger, actor, matter_id, "register")
    with ledger.tx() as conn:
        m = conn.execute("SELECT status FROM matter WHERE matter_id=?", (matter_id,)).fetchone()
        if not m:
            raise Invalid("Every item must be bound to an existing matter.")
        if m["status"] != "active":
            raise Invalid("Items can only be registered on an active matter.")
        trigger = fields.get("trigger_type")
        if trigger not in TRIGGERS or trigger == "conflicting":
            raise Invalid("Trigger type must be missing, incomplete, overdue or superseding. Conflicts are created by the checking rules.")
        subject = (fields.get("subject") or "").strip()
        if not subject:
            raise Invalid("A subject is required.")
        label = fields.get("provenance_label") or "client_allegation"
        if label == "extracted":
            raise Invalid("The label 'extracted (candidate)' is not accepted from a person.")
        if label not in PERSON_LABELS or (label == "attorney_conclusion" and actor.role != "attorney"):
            raise Invalid(f"Label '{label}' cannot be set when registering an item.")
        src = _manual_source(ledger, matter_id, fields)
        own, complete = _ownership(ledger, fields, matter_id)
        esc = escalation_match([subject, src.get("passage") or src.get("communication") or ""], [],
                               cfg.get(ledger, "escalation_list"))
        state = "ESCALATED" if esc else ("OPEN" if complete else "UNASSIGNED")
        now = ledger.clock.now()
        iid = new_id("IT")
        dups = find_duplicates(conn, matter_id, trigger, subject, fields.get("counterparty") or "")
        row = {"item_id": iid, "matter_id": matter_id, "trigger_type": trigger, "subject": subject[:300],
               "counterparty": (fields.get("counterparty") or "").strip(), "state": state, "provenance_label": label,
               **own, **_source_cols(src), "escalation_match": int(bool(esc)), "escalation_condition": esc,
               "duplicate_candidate": int(bool(dups)), "created_by": actor.actor_id, "created_at": now,
               "updated_by": actor.actor_id, "updated_at": now}
        _insert(conn, "item", row)
        for target in dups:
            _insert(conn, "item_link", {"link_id": new_id("LK"), "kind": "duplicate_of", "from_id": iid, "to_id": target})
        for fid in fields.get("depends_on_facts") or []:
            conn.execute("INSERT OR IGNORE INTO item_fact VALUES (?,?,'depends')", (iid, fid))
        item = get_item(ledger, iid)
        _trail(ledger, actor, item, "registered", None,
               {k: row[k] for k in ("state", "trigger_type", "subject", "counterparty", "provenance_label",
                                    "owner_id", "due_date", "due_basis")} | {"duplicate_of": dups, "escalation": esc})
        if esc:
            _open_escalation(ledger, actor, item, f"R10 match on {esc}", "system (R10)", now)
    return get_item(ledger, iid)


def _manual_source(ledger: Ledger, matter_id: str, fields: dict) -> dict:
    doc_id = fields.get("src_document_id") or None
    comm = (fields.get("src_communication") or "").strip() or None
    if not doc_id and not comm:
        raise Invalid("A source reference is required: choose a document or describe the communication.")
    src = {"document_id": doc_id, "communication": comm, "page": None, "line_start": None,
           "line_end": None, "passage": (fields.get("src_passage") or "").strip() or None}
    if doc_id:
        doc = ledger.conn.execute("SELECT matter_id, received_date, page_count FROM source_document WHERE document_id=?",
                                  (doc_id,)).fetchone()
        if not doc or doc["matter_id"] != matter_id:
            raise Invalid("The source document must belong to this matter.")
        src["date"] = fields.get("src_date") or doc["received_date"]
        page = fields.get("src_page")
        if page not in (None, ""):
            page = int(page)
            if not 1 <= page <= doc["page_count"]:
                raise Invalid("The source page is outside the document.")
            src["page"] = page
            for k in ("src_line_start", "src_line_end"):
                if fields.get(k) not in (None, ""):
                    src[k[4:]] = int(fields[k])
    else:
        src["date"] = fields.get("src_date")
    if not is_iso_date(src.get("date")):
        raise Invalid("The source reference needs a date (YYYY-MM-DD).")
    return src


def register_fact(ledger: Ledger, actor: Actor, matter_id: str, fields: dict) -> str:
    """Staff registration of a matter fact (for example from the intake form)."""
    _require_person(actor)
    if actor.role not in REGISTER_ROLES:
        raise Forbidden("Only paralegals and intake specialists register facts.")
    acc.require(ledger, actor, matter_id, "register")
    label = fields.get("provenance_label") or "client_allegation"
    if label not in ("client_allegation", "verified"):
        raise Invalid("Facts registered by staff are client allegations or verified facts.")
    if fields.get("fact_type") not in ("date", "identity", "amount", "description"):
        raise Invalid("Unknown fact type.")
    if not fields.get("subject_key") or not fields.get("value"):
        raise Invalid("A fact needs a subject key and a value.")
    src = _manual_source(ledger, matter_id, fields)
    fid = new_id("FA")
    with ledger.tx() as conn:
        _insert(conn, "fact", {"fact_id": fid, "matter_id": matter_id, "item_id": None,
                               "fact_type": fields["fact_type"], "subject_key": fields["subject_key"],
                               "value": fields["value"], "norm_value": normalize_value(fields["fact_type"], fields["value"]),
                               "provenance_label": label, **_source_cols(src), "run_id": None,
                               "created_by": actor.actor_id, "created_at": ledger.clock.now()})
        aud.append(ledger, actor, "fact_registered", matter_id=matter_id, object_ref=f"fact:{fid}",
                   after={k: fields[k] for k in ("fact_type", "subject_key", "value")} | {"label": label})
    return fid


# ------------------------------------------------------------------ I-08 actions

def act(ledger: Ledger, actor: Actor, item_id: str, action: str, payload: dict | None,
        expected_version: int | None) -> dict:
    """I-08 POST /items/{id}/actions. Returns the updated item; raises a named error otherwise."""
    payload = payload or {}
    _require_person(actor)                                                     # G10
    if action not in ACTIONS:
        raise Invalid(f"Unknown action '{action}'.")
    with ledger.read():
        item = get_item(ledger, item_id)
    acc.require(ledger, actor, item["matter_id"], action)                      # CT-01
    with ledger.tx():
        item = get_item(ledger, item_id)
        if expected_version is None:
            raise Invalid("expected_version is required (stale-edit check, G11).")
        if int(expected_version) != item["version"]:                           # G11
            raise StaleVersion("This item changed while you were working on it. Reload to see the current version.")
        if item["state"] == "ESCALATED" and action != "decide":                # G4
            raise GuardViolation("G4: an escalated item leaves the attorney queue only through a recorded "
                                 "attorney decision. Staff cannot close, clear or un-escalate it.", code="g4")
        if item["state"] in ("CLOSED", "REJECTED"):
            raise GuardViolation(f"This item is {item['state']} and cannot change.", code="terminal")
        _check_role(ledger, actor, action, item)                               # CT-04
        handler = globals()[f"_do_{action}"]
        return handler(ledger, actor, item, payload)


def _need_reason(payload: dict, what: str) -> str:
    reason = (payload.get("reason") or "").strip()
    if not reason:
        raise Invalid(f"A reason is required to {what}.")
    return reason


def _hold_check(item: dict, action: str) -> None:
    if item["wrong_matter_hold"]:                                              # G2, FR-13
        raise GuardViolation(f"G2: {action} is blocked while the wrong-matter hold is set. Reassign the document "
                             "to the right matter or reject the candidate.", code="g2_hold")


def _confirm_target(ledger: Ledger, actor: Actor, item: dict, payload: dict) -> tuple[dict, str | None]:
    own, complete = _ownership(ledger, payload, item["matter_id"])
    if item["escalation_match"]:
        return own | {"state": "ESCALATED"}, "escalate"
    return own | {"state": "OPEN" if complete else "UNASSIGNED"}, None


def _do_confirm(ledger, actor, item, payload):
    if item["state"] != "CANDIDATE":
        raise GuardViolation(f"Only a CANDIDATE can be confirmed; this item is {item['state']}.", code="g2_state")
    _hold_check(item, "Confirming")
    changes, then = _confirm_target(ledger, actor, item, payload)
    label = payload.get("provenance_label") or item["provenance_label"]
    if item["trigger_type"] == "conflicting":
        label = "conflicting"
    elif label not in ("extracted", "verified"):
        raise Invalid("On confirmation the label is 'extracted' or 'verified against source'.")
    changes["provenance_label"] = label
    updated = _apply(ledger, actor, item, changes, "confirm", payload.get("reason"))
    for f in _item_facts(ledger, item["item_id"]):
        if label == "conflicting" or (f["role"] == "subject" and label == "verified"):
            _relabel_fact(ledger, actor, f["fact_id"], label, item["matter_id"])
    if then == "escalate":
        _open_escalation(ledger, actor, updated, f"R10 match on {item['escalation_condition']}",
                         "system (R10)", item["created_at"])
    return get_item(ledger, item["item_id"])


def _do_correct(ledger, actor, item, payload):
    if item["state"] not in ("CANDIDATE", "UNASSIGNED", "OPEN", "DECIDED"):
        raise GuardViolation(f"A {item['state']} item cannot be corrected.", code="g2_state")
    _hold_check(item, "Correcting")
    changes = {}
    for k in ("subject", "counterparty"):
        if payload.get(k) is not None and payload[k].strip() != item[k]:
            changes[k] = payload[k].strip()
    if payload.get("trigger_type") and payload["trigger_type"] != item["trigger_type"]:
        if payload["trigger_type"] not in TRIGGERS or "conflicting" in (payload["trigger_type"], item["trigger_type"]):
            raise Invalid("That trigger type change is not allowed.")
        changes["trigger_type"] = payload["trigger_type"]
    note = {}
    new_value = (payload.get("fact_value") or "").strip()
    subject_fact = next((f for f in _item_facts(ledger, item["item_id"]) if f["role"] == "subject"), None)
    if new_value and subject_fact and new_value != subject_fact["value"]:
        fid = new_id("FA")
        _insert(ledger.conn, "fact", {
            "fact_id": fid, "matter_id": item["matter_id"], "item_id": item["item_id"],
            "fact_type": subject_fact["fact_type"], "subject_key": subject_fact["subject_key"], "value": new_value,
            "norm_value": normalize_value(subject_fact["fact_type"], new_value), "provenance_label": "verified",
            "src_document_id": subject_fact["src_document_id"], "src_communication": subject_fact["src_communication"],
            "src_date": subject_fact["src_date"], "src_page": subject_fact["src_page"],
            "src_line_start": subject_fact["src_line_start"], "src_line_end": subject_fact["src_line_end"],
            "src_passage": subject_fact["src_passage"], "run_id": None, "created_by": actor.actor_id,
            "created_at": ledger.clock.now()})
        ledger.conn.execute("DELETE FROM item_fact WHERE item_id=? AND fact_id=? AND role='subject'",
                            (item["item_id"], subject_fact["fact_id"]))
        ledger.conn.execute("INSERT INTO item_fact VALUES (?,?,'subject')", (item["item_id"], fid))
        note = {"fact_corrected": {"old_fact": subject_fact["fact_id"], "old_value": subject_fact["value"],
                                   "new_fact": fid, "new_value": new_value}}
    if item["state"] == "CANDIDATE":
        target, then = _confirm_target(ledger, actor, item, payload)
        changes |= target
        label = payload.get("provenance_label") or ("conflicting" if item["trigger_type"] == "conflicting" else "verified")
        changes["provenance_label"] = label
    else:
        then = None
        if any(payload.get(k) for k in ("owner_id", "due_date", "due_basis")):
            raise Invalid("Use 'assign' to change the owner or due date of a confirmed item.")
    if not changes and not note:
        raise Invalid("Nothing to correct: no field differs from the current value.")
    updated = _apply(ledger, actor, item, changes, "correct", payload.get("reason"), note=note)
    if item["trigger_type"] == "conflicting" and item["state"] == "CANDIDATE":
        for f in _item_facts(ledger, item["item_id"]):
            _relabel_fact(ledger, actor, f["fact_id"], "conflicting", item["matter_id"])
    if then == "escalate":
        _open_escalation(ledger, actor, updated, f"R10 match on {item['escalation_condition']}",
                         "system (R10)", item["created_at"])
    return get_item(ledger, item["item_id"])


def _do_reject(ledger, actor, item, payload):
    if item["state"] != "CANDIDATE":
        raise GuardViolation(f"Only a CANDIDATE can be rejected; this item is {item['state']}.", code="g2_state")
    reason = _need_reason(payload, "reject a candidate")
    return _apply(ledger, actor, item, {"state": "REJECTED", "wrong_matter_hold": 0}, "reject", reason)


def _do_assign(ledger, actor, item, payload):
    if item["state"] not in ("UNASSIGNED", "OPEN", "DECIDED"):
        raise GuardViolation(f"A {item['state']} item cannot be assigned.", code="g3_state")
    if item["state"] == "DECIDED":
        d = ledger.conn.execute("SELECT disposition FROM escalation_decision WHERE item_id=? AND decided_at IS NOT NULL"
                                " ORDER BY decided_at DESC LIMIT 1", (item["item_id"],)).fetchone()
        if not d or d["disposition"] != "return_to_staff":
            raise GuardViolation("Only items the attorney returned to staff can be reassigned.", code="g3_state")
    own, _ = _ownership(ledger, payload, item["matter_id"], require_all=True)  # G3
    return _apply(ledger, actor, item, own | {"state": "OPEN"}, "assign", payload.get("reason"))


def _do_flag_escalation(ledger, actor, item, payload):
    if item["state"] not in ("UNASSIGNED", "OPEN"):
        raise GuardViolation("Staff flag UNASSIGNED or OPEN items. Candidates are routed when confirmed.", code="g4_state")
    reason = _need_reason(payload, "flag an item for attorney review")
    updated = _apply(ledger, actor, item, {"state": "ESCALATED"}, "flag_escalation", reason)
    _open_escalation(ledger, actor, updated, f"Flagged by staff: {reason}", actor.actor_id, ledger.clock.now())
    return get_item(ledger, item["item_id"])


def _do_unescalate(ledger, actor, item, payload):
    raise GuardViolation("G4: only a recorded attorney decision moves an item out of the attorney queue.", code="g4")


def _do_decide(ledger, actor, item, payload):
    if item["state"] != "ESCALATED":
        raise GuardViolation("Only an ESCALATED item can be decided.", code="g5_state")
    text = (payload.get("decision_text") or "").strip()
    disposition = payload.get("disposition")
    if not text or disposition not in ("return_to_staff", "close"):
        raise Invalid("A decision needs decision text and a disposition (return to staff, or close).")
    esc = ledger.conn.execute("SELECT * FROM escalation_decision WHERE item_id=? AND decided_at IS NULL"
                              " ORDER BY flagged_at DESC LIMIT 1", (item["item_id"],)).fetchone()
    now = ledger.clock.now()
    if not esc:  # defensive: an escalated item always has an open decision row
        did = _open_escalation(ledger, actor, item, "escalated", "unknown", now)
    else:
        did = esc["decision_id"]
    ledger.conn.execute("UPDATE escalation_decision SET decided_by=?, decided_at=?, decision_text=?, disposition=?"
                        " WHERE decision_id=?", (actor.actor_id, now, text, disposition, did))
    changes = {"state": "DECIDED", "provenance_label": "attorney_conclusion"}
    if disposition == "close":
        changes = {"state": "CLOSED", "provenance_label": "attorney_conclusion", "resolution_type": "attorney_decision",
                   "evidence_ref": (payload.get("evidence_ref") or "").strip() or f"decision:{did}",
                   "closed_by": actor.actor_id, "closed_at": now}
    return _apply(ledger, actor, item, changes, "decide", text,
                  note={"decision_id": did, "disposition": disposition})


def _undecided_duplicate(ledger, item_id: str) -> bool:
    return ledger.conn.execute("SELECT 1 FROM item_link WHERE kind='duplicate_of' AND status='proposed'"
                               " AND (from_id=? OR to_id=?)", (item_id, item_id)).fetchone() is not None


def _do_close(ledger, actor, item, payload):
    if item["state"] != "OPEN":
        raise GuardViolation(f"G6: only an OPEN item can be closed; this item is {item['state']}.", code="g6_state")
    rtype = payload.get("resolution_type")
    if rtype not in _resolution_types(ledger, item["trigger_type"]):
        raise Invalid(f"G6: resolution type must be one of {', '.join(_resolution_types(ledger, item['trigger_type']))} "
                      f"for a '{item['trigger_type']}' item.")
    evidence = (payload.get("evidence_ref") or "").strip()
    if not evidence:
        raise Invalid("G6: an evidence reference is required to close an item.")
    if item["needs_rereview"]:
        raise GuardViolation("G6: this item needs re-review because a newer source superseded a fact it uses.",
                             code="g6_rereview")
    if _undecided_duplicate(ledger, item["item_id"]):
        raise GuardViolation("G6: a proposed duplicate link is undecided. Merge or keep both first.", code="g6_duplicate")
    if item["trigger_type"] == "conflicting" and not item["accepted_fact_id"]:
        raise GuardViolation("G6: record which fact is accepted (resolve conflict) before closing.", code="g6_conflict")
    return _apply(ledger, actor, item, {"state": "CLOSED", "resolution_type": rtype, "evidence_ref": evidence,
                                        "closed_by": actor.actor_id, "closed_at": ledger.clock.now()},
                  "close", payload.get("reason"))


def _duplicate_link(ledger, item, payload) -> dict:
    q = "SELECT * FROM item_link WHERE kind='duplicate_of' AND status='proposed' AND from_id=?"
    args = [item["item_id"]]
    if payload.get("link_id"):
        q += " AND link_id=?"
        args.append(payload["link_id"])
    link = ledger.conn.execute(q, args).fetchone()
    if not link:
        raise GuardViolation("G7: this item has no undecided duplicate proposal. Act on the later item of the pair.",
                             code="g7")
    return dict(link)


def _decide_link(ledger, actor, link: dict, decision: str, reason: str) -> None:
    ledger.conn.execute("UPDATE item_link SET status='decided', decision=?, decided_by=?, decided_at=?, reason=?"
                        " WHERE link_id=?", (decision, actor.actor_id, ledger.clock.now(), reason, link["link_id"]))


def _do_merge(ledger, actor, item, payload):
    if item["state"] not in ("CANDIDATE", "UNASSIGNED", "OPEN"):
        raise GuardViolation(f"G7: a {item['state']} item cannot be merged.", code="g7")
    _hold_check(item, "Merging")
    reason = _need_reason(payload, "merge duplicates")
    link = _duplicate_link(ledger, item, payload)
    _decide_link(ledger, actor, link, "merge", reason)
    still = ledger.conn.execute("SELECT 1 FROM item_link WHERE kind='duplicate_of' AND status='proposed' AND from_id=?",
                                (item["item_id"],)).fetchone()
    return _apply(ledger, actor, item, {"state": "CLOSED", "resolution_type": "merged",
                                        "evidence_ref": f"item:{link['to_id']}", "closed_by": actor.actor_id,
                                        "closed_at": ledger.clock.now(), "duplicate_candidate": int(bool(still))},
                  "merge", reason, note={"survivor": link["to_id"], "link_id": link["link_id"]})


def _do_keep_both(ledger, actor, item, payload):
    reason = _need_reason(payload, "keep both items")
    link = _duplicate_link(ledger, item, payload)
    _decide_link(ledger, actor, link, "keep_both", reason)
    still = ledger.conn.execute("SELECT 1 FROM item_link WHERE kind='duplicate_of' AND status='proposed' AND from_id=?",
                                (item["item_id"],)).fetchone()
    return _apply(ledger, actor, item, {"duplicate_candidate": int(bool(still))}, "keep_both", reason,
                  note={"other": link["to_id"], "link_id": link["link_id"]})


def _do_resolve_conflict(ledger, actor, item, payload):
    if item["trigger_type"] != "conflicting" or item["state"] != "OPEN":
        raise GuardViolation("G8: only an OPEN conflict item can be resolved.", code="g8")
    facts = {f["fact_id"]: f for f in _item_facts(ledger, item["item_id"])}
    accepted = payload.get("accepted_fact_id")
    if accepted not in facts:
        raise Invalid("G8: choose which of the conflicting facts is accepted.")
    basis = (payload.get("basis") or "").strip()
    if not basis:
        raise Invalid("G8: record the basis for accepting that fact.")
    _relabel_fact(ledger, actor, accepted, "verified", item["matter_id"])
    for link in ledger.conn.execute("SELECT * FROM item_link WHERE kind='conflicts_with' AND status='proposed'"
                                    " AND from_id=?", (item["item_id"],)).fetchall():
        _decide_link(ledger, actor, dict(link), "resolved", basis)
    return _apply(ledger, actor, item, {"accepted_fact_id": accepted, "resolution_basis": basis},
                  "resolve_conflict", basis,
                  note={"accepted_value": facts[accepted]["value"],
                        "not_accepted": [f["value"] for k, f in facts.items() if k != accepted]})


def _do_reassign_matter(ledger, actor, item, payload):
    if not item["wrong_matter_hold"] or not item["src_document_id"]:
        raise GuardViolation("G9: only candidates under a wrong-matter hold are reassigned.", code="g9")
    target = payload.get("target_matter_id")
    trow = ledger.conn.execute("SELECT status FROM matter WHERE matter_id=?", (target,)).fetchone()
    if not trow or trow["status"] != "active" or target == item["matter_id"]:
        raise Invalid("G9: choose a different, active matter.")
    if not acc.is_authorized(ledger, actor, target):
        raise Forbidden("G9: you must be authorized for both matters to move a document.")
    doc = dict(ledger.conn.execute("SELECT document_id, sha256, matter_id FROM source_document WHERE document_id=?",
                                   (item["src_document_id"],)).fetchone())
    if ledger.conn.execute("SELECT 1 FROM source_document WHERE matter_id=? AND sha256=?", (target, doc["sha256"])).fetchone():
        raise GuardViolation("G9: this document is already on the target matter.", code="g9_duplicate")
    reason = (payload.get("reason") or "").strip() or None
    source_matter = doc["matter_id"]
    ledger.conn.execute("UPDATE source_document SET matter_id=? WHERE document_id=?", (target, doc["document_id"]))
    ledger.conn.execute("UPDATE fact SET matter_id=? WHERE src_document_id=? AND run_id IS NOT NULL",
                        (target, doc["document_id"]))
    for side in (source_matter, target):
        aud.append(ledger, actor, "document_reassigned", matter_id=side, object_ref=f"document:{doc['document_id']}",
                   before={"matter_id": source_matter}, after={"matter_id": target, "reason": reason})
    moved = ledger.conn.execute("SELECT * FROM item WHERE src_document_id=? AND state='CANDIDATE'",
                                (doc["document_id"],)).fetchall()
    for m in moved:
        _apply(ledger, actor, dict(m), {"matter_id": target, "wrong_matter_hold": 0}, "reassign_matter", reason,
               note={"from_matter": source_matter, "to_matter": target})
    return get_item(ledger, item["item_id"])


def _do_clear_rereview(ledger, actor, item, payload):
    if not item["needs_rereview"]:
        raise GuardViolation("This item is not flagged for re-review.", code="rereview")
    reason = _need_reason(payload, "clear the re-review flag")
    return _apply(ledger, actor, item, {"needs_rereview": 0}, "clear_rereview", reason)


# --------------------------------------------------------------------- reads

def item_detail(ledger: Ledger, item_id: str) -> dict:
    with ledger.read() as conn:
        item = get_item(ledger, item_id)
        item["facts"] = _item_facts(ledger, item_id)
        item["links"] = [dict(r) for r in conn.execute(
            "SELECT l.*, a.subject AS from_subject, b.subject AS to_subject, a.state AS from_state, b.state AS to_state"
            " FROM item_link l JOIN item a ON a.item_id=l.from_id JOIN item b ON b.item_id=l.to_id"
            " WHERE l.from_id=? OR l.to_id=? ORDER BY l.link_id", (item_id, item_id))]
        item["trail"] = [dict(r) | {"before": json.loads(r["before_json"]) if r["before_json"] else None,
                                    "after": json.loads(r["after_json"]) if r["after_json"] else None}
                         for r in conn.execute("SELECT * FROM review_action WHERE item_id=? ORDER BY at, rowid",
                                               (item_id,))]
        item["decisions"] = [dict(r) for r in conn.execute(
            "SELECT * FROM escalation_decision WHERE item_id=? ORDER BY flagged_at", (item_id,))]
        item["identifying"] = json.loads(item["identifying_json"]) if item["identifying_json"] else {}
        m = conn.execute("SELECT client_name, incident_date FROM matter WHERE matter_id=?", (item["matter_id"],)).fetchone()
        item["matter_client_name"], item["matter_incident_date"] = m["client_name"], m["incident_date"]
        if item["src_document_id"]:
            item["src_filename"] = conn.execute("SELECT filename FROM source_document WHERE document_id=?",
                                                (item["src_document_id"],)).fetchone()[0]
    return item


def allowed_labels() -> tuple[str, ...]:
    return LABELS
