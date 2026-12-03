"""INT: Intake Service (I-01, I-04, rule R1, FR-18).

Binds a submission to exactly one active matter the user is authorized for, stores
the document before any processing, and creates the extraction run. Resubmitting the
same file to the same matter returns the existing document and creates no new run
(NFR-16, CT-09).
"""
from __future__ import annotations

import hashlib
import json

from . import acc, aud, doc
from .core import Actor, Ledger, new_id
from .errors import Forbidden, GuardViolation, Invalid, NotFound, TooLarge
from .norm import is_iso_date

DOC_KINDS = ("medical_record", "bill", "correspondence", "insurer_letter", "intake_form", "other")
SUBMIT_ROLES = {"paralegal", "intake"}


def submit_document(ledger: Ledger, actor: Actor, matter_id: str, filename: str, content: bytes,
                    received_date: str, kind: str, create_run: bool = True) -> dict:
    """I-01 POST /matters/{id}/documents -> {document_id, run_id, status, duplicate}."""
    if actor.is_system or actor.role not in SUBMIT_ROLES:
        raise Forbidden("Only paralegals and intake specialists submit documents.")
    with ledger.read() as conn:
        m = conn.execute("SELECT status FROM matter WHERE matter_id=?", (matter_id,)).fetchone()
    if not m:
        raise NotFound("No such matter.")
    acc.require(ledger, actor, matter_id, "submit")                       # R1
    if m["status"] != "active":
        raise Invalid("Documents can only be submitted to an active matter.")
    if kind not in DOC_KINDS:
        raise Invalid(f"Document kind must be one of: {', '.join(DOC_KINDS)}.")
    if not is_iso_date(received_date):
        raise Invalid("Received date must be a calendar date (YYYY-MM-DD).")
    if len(content) > ledger.settings.max_upload_bytes:
        raise TooLarge("The file is larger than the upload limit.")
    if not content:
        raise Invalid("The file is empty.")
    media = doc.media_type_for(filename, content)
    sha = hashlib.sha256(content).hexdigest()

    with ledger.read() as conn:
        existing = conn.execute("SELECT document_id FROM source_document WHERE matter_id=? AND sha256=?",
                                (matter_id, sha)).fetchone()
    if existing:
        with ledger.read() as conn:
            run = conn.execute("SELECT run_id, status FROM extraction_run WHERE document_id=?"
                               " ORDER BY created_at DESC LIMIT 1", (existing[0],)).fetchone()
        return {"document_id": existing[0], "run_id": run["run_id"] if run else None,
                "status": run["status"] if run else None, "duplicate": True}

    pages, method = doc.prepare_pages(content, media, ledger.settings.max_pages)
    did = new_id("DOC")
    now = ledger.clock.now()
    with ledger.tx() as conn:
        conn.execute(
            "INSERT INTO source_document(document_id, matter_id, sha256, kind, filename, media_type, received_date,"
            " submitted_by, submitted_at, page_count, pages_json, text_method, content)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (did, matter_id, sha, kind, filename[:200], media, received_date, actor.actor_id, now,
             len(pages), json.dumps(pages), method, content))
        aud.append(ledger, actor, "document_submitted", matter_id=matter_id, object_ref=f"document:{did}",
                   after={"filename": filename, "sha256": sha, "pages": len(pages), "kind": kind, "text": method})
        run_id = _new_run(ledger, actor, did, matter_id) if create_run else None
    return {"document_id": did, "run_id": run_id, "status": "RECEIVED" if run_id else None, "duplicate": False}


def _new_run(ledger: Ledger, actor: Actor, document_id: str, matter_id: str) -> str:
    rid = new_id("RUN")
    ledger.conn.execute("INSERT INTO extraction_run(run_id, document_id, status, created_by, created_at)"
                        " VALUES (?,?,?,?,?)", (rid, document_id, "RECEIVED", actor.actor_id, ledger.clock.now()))
    aud.append(ledger, actor, "run_created", matter_id=matter_id, object_ref=f"run:{rid}",
               after={"document_id": document_id, "status": "RECEIVED"})
    return rid


def retry_run(ledger: Ledger, actor: Actor, run_id: str) -> str:
    """FR-18 retry: a retry is a new run on the same stored document."""
    with ledger.read() as conn:
        run = conn.execute("SELECT r.*, d.matter_id FROM extraction_run r JOIN source_document d USING(document_id)"
                           " WHERE r.run_id=?", (run_id,)).fetchone()
    if not run:
        raise NotFound("No such run.")
    acc.require(ledger, actor, run["matter_id"], "retry")
    if actor.role not in SUBMIT_ROLES:
        raise Forbidden("Only paralegals and intake specialists retry extraction.")
    with ledger.read() as conn:
        latest = conn.execute("SELECT run_id, status FROM extraction_run WHERE document_id=? ORDER BY created_at DESC"
                              " LIMIT 1", (run["document_id"],)).fetchone()
    if latest["run_id"] != run_id or latest["status"] not in ("FAILED", "HELD"):
        raise GuardViolation("Only the latest run of a document, when FAILED or HELD, can be retried.", code="retry")
    with ledger.tx():
        return _new_run(ledger, actor, run["document_id"], run["matter_id"])


def run_status(ledger: Ledger, actor: Actor, run_id: str) -> dict:
    with ledger.read() as conn:
        row = conn.execute("SELECT r.*, d.matter_id, d.filename, d.page_count, d.text_method FROM extraction_run r"
                           " JOIN source_document d USING(document_id) WHERE r.run_id=?", (run_id,)).fetchone()
    if not row:
        raise NotFound("No such run.")
    acc.require(ledger, actor, row["matter_id"], "view")
    return dict(row)
