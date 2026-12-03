"""Load the synthetic seed (five matters, one user per role plus a second paralegal,
intake forms with client-allegation facts, and existing follow-up items).

Before loading, every file under data/synthetic is checked against MANIFEST.json so a
run cannot silently use a file that is not part of the synthetic set (CT-03, NFR-05).
"""
from __future__ import annotations

import hashlib
import json
import secrets
from pathlib import Path

from . import acc, aud, intake, wfc
from .core import Actor, Ledger
from .errors import LedgerError


class ManifestError(LedgerError):
    status = 500
    code = "manifest_mismatch"


def verify_manifest(data_dir: Path) -> dict:
    manifest = json.loads((data_dir / "MANIFEST.json").read_text())["files"]
    problems = []
    for rel, digest in manifest.items():
        p = data_dir / rel
        if not p.exists():
            problems.append(f"missing: {rel}")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            problems.append(f"hash mismatch: {rel}")
    for p in data_dir.rglob("*"):
        if p.is_file() and p.name != "MANIFEST.json" and str(p.relative_to(data_dir)) not in manifest:
            problems.append(f"not in manifest: {p.relative_to(data_dir)}")
    return {"files": len(manifest), "problems": problems, "ok": not problems}


def require_manifest(data_dir: Path) -> None:
    result = verify_manifest(data_dir)
    if not result["ok"]:
        raise ManifestError("Synthetic-data manifest check failed; refusing to run: " + "; ".join(result["problems"][:5]))


def load(ledger: Ledger, passwords: dict[str, str] | None = None, password: str | None = None) -> dict[str, str]:
    """Seed an empty ledger. Returns the user passwords that were set (to print once)."""
    data_dir = ledger.settings.data_dir
    if ledger.settings.enforce_manifest:
        require_manifest(data_dir)
    seed = json.loads((data_dir / "seed.json").read_text())
    with ledger.read() as conn:
        if conn.execute("SELECT COUNT(*) FROM matter").fetchone()[0]:
            raise LedgerError("The ledger already has data. Use a fresh database file to seed.")
    out: dict[str, str] = {}
    now = ledger.clock.now()
    with ledger.tx() as conn:
        for m in seed["matters"]:
            conn.execute("INSERT INTO matter(matter_id, client_name, incident_date, description, status, opaque_ref)"
                         " VALUES (?,?,?,?, 'active', ?)",
                         (m["matter_id"], m["client_name"], m["incident_date"], m["description"],
                          "MREF-" + secrets.token_hex(6)))
        for u in seed["users"]:
            pw = (passwords or {}).get(u["user_id"]) or password or secrets.token_urlsafe(9)
            out[u["user_id"]] = pw
            conn.execute("INSERT INTO user(user_id, name, role, active, password_hash) VALUES (?,?,?,1,?)",
                         (u["user_id"], u["name"], u["role"], acc.hash_password(pw)))
        for uid, mids in seed["access"].items():
            for mid in mids:
                conn.execute("INSERT INTO matter_access VALUES (?,?,?,?)", (uid, mid, "u-admin", now))
        aud.append(ledger, Actor("seed", "system", kind="system"), "seed_loaded",
                   after={"matters": len(seed["matters"]), "users": len(seed["users"])})

    intake_user = acc.actor_for(ledger, "u-intake")
    fact_ids: dict[tuple[str, str], str] = {}
    for mid, form in seed["intake_forms"].items():
        path = data_dir / "intake" / f"INTAKE-{mid}.txt"
        res = intake.submit_document(ledger, intake_user, mid, path.name, path.read_bytes(),
                                     received_date="2026-10-01", kind="intake_form", create_run=False)
        lines = path.read_text().split("\n")
        for ftype, key, value, line in form["facts"]:
            n = lines.index(f"- {line}") + 1
            fact_ids[(mid, key)] = wfc.register_fact(ledger, intake_user, mid, {
                "fact_type": ftype, "subject_key": key, "value": value, "provenance_label": "client_allegation",
                "src_document_id": res["document_id"], "src_page": 1, "src_line_start": n, "src_line_end": n,
                "src_passage": f"- {line}"})

    for it in seed["items"]:
        actor = acc.actor_for(ledger, it["registered_by"])
        sent = it["due_basis"].split("sent on ")[-1] if it.get("due_basis") and "sent on" in it["due_basis"] else "2026-11-01"
        fields = {k: it.get(k) for k in ("trigger_type", "subject", "counterparty", "owner_id", "due_date", "due_basis")}
        fields |= {"src_communication": f"Request letter to {it['counterparty']}", "src_date": sent,
                   "provenance_label": "verified"}
        if it.get("depends_on_fact"):
            fields["depends_on_facts"] = [fact_ids[(it["matter_id"], it["depends_on_fact"])]]
        wfc.register_item(ledger, actor, it["matter_id"], fields)
    return out
