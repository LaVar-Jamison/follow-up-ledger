"""CFG: Configuration and Release Gate (I-13, NFR-11, NFR-12, NFR-15, CT-12).

Holds the four administrator settings (escalation list, lead time, label display
names, resolution types) and the extraction releases. Extraction is permitted only
under one active release whose evaluation report meets the NFR-11 thresholds and
carries an administrator approval. Changing the escalation list changes the rules
version, which retires the active release, so generation stops until a new release
is evaluated and approved (NFR-12).
"""
from __future__ import annotations

import hashlib
import json

from . import aud
from .core import Actor, Ledger, new_id
from .errors import Forbidden, GuardViolation, Invalid, NotFound

CHK_RULES_VERSION = "chk-1.0"

# NFR-11 thresholds
CONFLICT_RECALL_MIN = 0.90
ITEM_PRECISION_MIN = 0.80
UNGROUNDED_MAX = 0

DEFAULTS: dict[str, object] = {
    "escalation_list": {
        "terms": ["settlement", "offer", "demand", "liability", "valuation", "representation",
                  "client decision", "policy limits"],
        "fact_types": [],
    },
    "lead_time_days": 3,
    "label_names": {
        "client_allegation": "Client allegation",
        "extracted": "Extracted by AI (unverified)",
        "verified": "Verified against source",
        "conflicting": "Conflicting",
        "attorney_conclusion": "Attorney conclusion",
    },
    "resolution_types": {
        "missing": ["record_obtained", "item_withdrawn"],
        "incomplete": ["record_obtained", "request_confirmed", "item_withdrawn"],
        "overdue": ["record_obtained", "request_confirmed", "item_withdrawn"],
        "conflicting": ["conflict_resolved"],
        "superseding": ["record_obtained", "item_withdrawn"],
    },
}
SETTINGS_KEYS = tuple(DEFAULTS)


def get(ledger: Ledger, key: str):
    if key not in DEFAULTS:
        raise NotFound(f"No configuration setting named '{key}'.")
    with ledger.read() as conn:
        row = conn.execute("SELECT value_json FROM config WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else DEFAULTS[key]


def all_settings(ledger: Ledger) -> dict:
    return {k: get(ledger, k) for k in SETTINGS_KEYS}


def _validate(key: str, value) -> None:
    if key == "escalation_list":
        if not isinstance(value, dict) or not isinstance(value.get("terms"), list):
            raise Invalid("escalation_list must have a 'terms' list.")
        if not all(isinstance(t, str) and t.strip() for t in value["terms"]):
            raise Invalid("Every escalation term must be non-empty text.")
        value.setdefault("fact_types", [])
    elif key == "lead_time_days":
        if not isinstance(value, int) or not 0 <= value <= 60:
            raise Invalid("lead_time_days must be a whole number from 0 to 60.")
    elif key == "label_names":
        if set(value) != set(DEFAULTS["label_names"]):
            raise Invalid("label_names must give a display name for each of the five provenance labels.")
    elif key == "resolution_types":
        if set(value) != set(DEFAULTS["resolution_types"]) or not all(isinstance(v, list) and v for v in value.values()):
            raise Invalid("resolution_types must list at least one type for each trigger type.")


def set_value(ledger: Ledger, actor: Actor, key: str, value) -> dict:
    """I-13 PUT /config/{key}. Administrator only; every change logged (NFR-15)."""
    if actor.role != "administrator":
        raise Forbidden("Only the office administrator may change configuration.")
    if key not in DEFAULTS:
        raise NotFound(f"No configuration setting named '{key}'.")
    _validate(key, value)
    before = get(ledger, key)
    retired = None
    with ledger.tx() as conn:
        conn.execute("INSERT INTO config(key, value_json, updated_by, updated_at) VALUES (?,?,?,?)"
                     " ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,"
                     " updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                     (key, json.dumps(value), actor.actor_id, ledger.clock.now()))
        aud.append(ledger, actor, "config_change", object_ref=f"config:{key}", before=before, after=value)
        if key == "escalation_list":
            retired = _retire_active(ledger, actor, "escalation list changed; rules version is now "
                                     + rules_version(ledger))
    return {"key": key, "value": value, "retired_release": retired}


def rules_version(ledger: Ledger) -> str:
    esc = json.dumps(get(ledger, "escalation_list"), sort_keys=True)
    return f"{CHK_RULES_VERSION}+esc-{hashlib.sha256(esc.encode()).hexdigest()[:8]}"


def _retire_active(ledger: Ledger, actor: Actor, reason: str) -> str | None:
    row = ledger.conn.execute("SELECT release_id FROM release WHERE active=1").fetchone()
    if not row:
        return None
    ledger.conn.execute("UPDATE release SET active=0, retired_reason=? WHERE release_id=?", (reason, row[0]))
    aud.append(ledger, actor, "release_retired", object_ref=f"release:{row[0]}", after={"reason": reason})
    return row[0]


def meets_thresholds(conflict_recall: float, item_precision: float, ungrounded: int) -> bool:
    return (conflict_recall >= CONFLICT_RECALL_MIN and item_precision >= ITEM_PRECISION_MIN
            and ungrounded <= UNGROUNDED_MAX)


def create_release(ledger: Ledger, actor: Actor, provider: str, prompt_version: str) -> dict:
    """I-13 POST /releases. Builds the release record and runs the evaluation set against it."""
    if actor.role != "administrator":
        raise Forbidden("Only the office administrator may create a release.")
    prov = ledger.providers.get(provider)
    from .evaluation import evaluate  # evaluation harness scores the candidate pipeline
    report = evaluate(ledger.settings, provider=provider, prompt_version=prompt_version,
                      escalation_list=get(ledger, "escalation_list"), providers=ledger.providers)
    s = report["summary"]
    ok = meets_thresholds(s["conflict_recall"], s["item_precision"], s["ungrounded_count"])
    rid = new_id("REL")
    rec = dict(release_id=rid, provider=provider, model_version=prov.model_version,
               prompt_version=prompt_version, rules_version=rules_version(ledger),
               conflict_recall=s["conflict_recall"], item_precision=s["item_precision"],
               ungrounded_count=s["ungrounded_count"], meets_thresholds=int(ok))
    with ledger.tx() as conn:
        conn.execute(
            "INSERT INTO release(release_id, provider, model_version, prompt_version, rules_version,"
            " eval_report_json, conflict_recall, item_precision, ungrounded_count, meets_thresholds,"
            " created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, provider, prov.model_version, prompt_version, rec["rules_version"], json.dumps(report),
             rec["conflict_recall"], rec["item_precision"], rec["ungrounded_count"], int(ok),
             actor.actor_id, ledger.clock.now()))
        aud.append(ledger, actor, "release_created", object_ref=f"release:{rid}", after=rec,
                   model_version=prov.model_version, prompt_version=prompt_version)
    return rec | {"report": report}


def approve_release(ledger: Ledger, actor: Actor, release_id: str) -> dict:
    """I-13 POST /releases/{id}/approve. Refused below thresholds or for a stale rules version."""
    if actor.role != "administrator":
        raise Forbidden("Only the office administrator may approve a release.")
    with ledger.read() as conn:
        rel = conn.execute("SELECT * FROM release WHERE release_id=?", (release_id,)).fetchone()
    if not rel:
        raise NotFound("No such release.")
    if not rel["meets_thresholds"]:
        # The refusal is recorded in its own transaction so it survives the refusal.
        with ledger.tx():
            aud.append(ledger, actor, "release_approval_refused", object_ref=f"release:{release_id}",
                       after={"conflict_recall": rel["conflict_recall"], "item_precision": rel["item_precision"],
                              "ungrounded_count": rel["ungrounded_count"]})
        raise GuardViolation(
                f"Approval refused: evaluation is below the NFR-11 thresholds (conflict recall "
                f"{rel['conflict_recall']:.2f} vs {CONFLICT_RECALL_MIN}, item precision "
                f"{rel['item_precision']:.2f} vs {ITEM_PRECISION_MIN}, ungrounded "
                f"{rel['ungrounded_count']} vs {UNGROUNDED_MAX}).", code="below_threshold")
    current = rules_version(ledger)
    if rel["rules_version"] != current:
        raise GuardViolation(f"Approval refused: this release was evaluated under rules "
                             f"{rel['rules_version']} but the current rules are {current}. Re-run the evaluation.",
                             code="stale_rules")
    with ledger.tx() as conn:
        _retire_active(ledger, actor, f"superseded by {release_id}")
        conn.execute("UPDATE release SET active=1, approved_by=?, approved_at=?, retired_reason=NULL"
                     " WHERE release_id=?", (actor.actor_id, ledger.clock.now(), release_id))
        aud.append(ledger, actor, "release_approved", object_ref=f"release:{release_id}",
                   model_version=rel["model_version"], prompt_version=rel["prompt_version"],
                   after={"rules_version": rel["rules_version"]})
        return dict(conn.execute("SELECT * FROM release WHERE release_id=?", (release_id,)).fetchone())


def active_release(ledger: Ledger) -> dict | None:
    with ledger.read() as conn:
        row = conn.execute("SELECT * FROM release WHERE active=1").fetchone()
    if not row:
        return None
    rel = dict(row)
    if rel["rules_version"] != rules_version(ledger) or not rel["approved_by"]:
        return None
    return rel


def list_releases(ledger: Ledger) -> list[dict]:
    with ledger.read() as conn:
        rows = conn.execute("SELECT release_id, provider, model_version, prompt_version, rules_version,"
                            " conflict_recall, item_precision, ungrounded_count, meets_thresholds,"
                            " created_by, created_at, approved_by, approved_at, active, retired_reason"
                            " FROM release ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]


def release_report(ledger: Ledger, release_id: str) -> dict:
    with ledger.read() as conn:
        row = conn.execute("SELECT eval_report_json FROM release WHERE release_id=?", (release_id,)).fetchone()
    if not row:
        raise NotFound("No such release.")
    return json.loads(row[0])
