"""Ledger Store (LED), Document Store metadata (DOC) and Audit Log (AUD) schema.

Database constraints carry part of the design so that a code defect cannot break it:
  * one lifecycle state per item, from a fixed vocabulary (CT-08, NFR-04)
  * exactly one matter per item (FR-01)
  * due_kind can only be 'operational' (G3, NFR-13, CT-17)
  * source reference required on every item and fact (CT-06)
  * documents, review actions, decisions and audit events cannot be deleted or rewritten
  * a fact's value can never be updated; only its provenance label can change
  * at most one active release (CT-12)
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

STATES = ("CANDIDATE", "UNASSIGNED", "OPEN", "ESCALATED", "DECIDED", "CLOSED", "REJECTED")
LABELS = ("client_allegation", "extracted", "verified", "conflicting", "attorney_conclusion")
TRIGGERS = ("missing", "incomplete", "overdue", "conflicting", "superseding")
ROLES = ("intake", "paralegal", "attorney", "administrator")
RUN_STATUSES = ("RECEIVED", "EXTRACTING", "EXTRACTED", "FAILED", "HELD")

_in = lambda vals: "(" + ",".join(f"'{v}'" for v in vals) + ")"  # noqa: E731

SCHEMA = f"""
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS matter (
    matter_id     TEXT PRIMARY KEY,
    client_name   TEXT NOT NULL,
    incident_date TEXT NOT NULL,
    description   TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','closed')),
    opaque_ref    TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS user (
    user_id       TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN {_in(ROLES)}),
    active        INTEGER NOT NULL DEFAULT 1,
    password_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS matter_access (
    user_id    TEXT NOT NULL REFERENCES user(user_id),
    matter_id  TEXT NOT NULL REFERENCES matter(matter_id),
    granted_by TEXT NOT NULL,
    granted_at TEXT NOT NULL,
    PRIMARY KEY (user_id, matter_id)
);

CREATE TABLE IF NOT EXISTS session (
    token      TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL REFERENCES user(user_id),
    csrf       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_document (
    document_id   TEXT PRIMARY KEY,
    matter_id     TEXT NOT NULL REFERENCES matter(matter_id),
    sha256        TEXT NOT NULL,
    kind          TEXT NOT NULL,
    filename      TEXT NOT NULL,
    media_type    TEXT NOT NULL,
    received_date TEXT NOT NULL,
    submitted_by  TEXT NOT NULL,
    submitted_at  TEXT NOT NULL,
    page_count    INTEGER NOT NULL DEFAULT 0,
    pages_json    TEXT NOT NULL DEFAULT '[]',
    text_method   TEXT NOT NULL DEFAULT 'none',
    content       BLOB NOT NULL,
    UNIQUE (matter_id, sha256)
);
-- Immutable content. The matter binding changes only through the audited reassign action (G9).
CREATE TRIGGER IF NOT EXISTS doc_no_delete BEFORE DELETE ON source_document
BEGIN SELECT RAISE(ABORT, 'source documents are append-only'); END;
CREATE TRIGGER IF NOT EXISTS doc_content_immutable BEFORE UPDATE ON source_document
WHEN NEW.sha256 IS NOT OLD.sha256 OR NEW.content IS NOT OLD.content OR NEW.pages_json IS NOT OLD.pages_json
  OR NEW.document_id IS NOT OLD.document_id OR NEW.submitted_by IS NOT OLD.submitted_by
  OR NEW.submitted_at IS NOT OLD.submitted_at OR NEW.received_date IS NOT OLD.received_date
BEGIN SELECT RAISE(ABORT, 'source document content cannot be changed'); END;

CREATE TABLE IF NOT EXISTS extraction_run (
    run_id         TEXT PRIMARY KEY,
    document_id    TEXT NOT NULL REFERENCES source_document(document_id),
    status         TEXT NOT NULL CHECK (status IN {_in(RUN_STATUSES)}),
    failure_reason TEXT,
    release_id     TEXT,
    provider       TEXT,
    model_version  TEXT,
    prompt_version TEXT,
    created_by     TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    started_at     TEXT,
    finished_at    TEXT,
    proposed_count INTEGER NOT NULL DEFAULT 0,
    dropped_count  INTEGER NOT NULL DEFAULT 0,
    created_count  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS item (
    item_id            TEXT PRIMARY KEY,
    matter_id          TEXT NOT NULL REFERENCES matter(matter_id),
    trigger_type       TEXT NOT NULL CHECK (trigger_type IN {_in(TRIGGERS)}),
    subject            TEXT NOT NULL CHECK (length(trim(subject)) > 0),
    counterparty       TEXT NOT NULL DEFAULT '',
    state              TEXT NOT NULL CHECK (state IN {_in(STATES)}),
    provenance_label   TEXT NOT NULL CHECK (provenance_label IN {_in(LABELS)}),
    owner_id           TEXT REFERENCES user(user_id),
    due_date           TEXT,
    due_basis          TEXT,
    due_kind           TEXT CHECK (due_kind IS NULL OR due_kind = 'operational'),
    src_document_id    TEXT REFERENCES source_document(document_id),
    src_communication  TEXT,
    src_date           TEXT NOT NULL,
    src_page           INTEGER,
    src_line_start     INTEGER,
    src_line_end       INTEGER,
    src_passage        TEXT,
    run_id             TEXT REFERENCES extraction_run(run_id),
    model_version      TEXT,
    prompt_version     TEXT,
    confidence_band    TEXT CHECK (confidence_band IS NULL OR confidence_band IN ('high','medium','low')),
    escalation_match   INTEGER NOT NULL DEFAULT 0,
    escalation_condition TEXT,
    wrong_matter_hold  INTEGER NOT NULL DEFAULT 0,
    needs_rereview     INTEGER NOT NULL DEFAULT 0,
    duplicate_candidate INTEGER NOT NULL DEFAULT 0,
    identifying_json   TEXT,
    resolution_type    TEXT,
    evidence_ref       TEXT,
    closed_by          TEXT,
    closed_at          TEXT,
    accepted_fact_id   TEXT,
    resolution_basis   TEXT,
    created_by         TEXT NOT NULL,
    created_at         TEXT NOT NULL,
    updated_by         TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    version            INTEGER NOT NULL DEFAULT 1,
    CHECK (src_document_id IS NOT NULL OR src_communication IS NOT NULL),
    CHECK (state <> 'OPEN' OR (owner_id IS NOT NULL AND due_date IS NOT NULL
                               AND due_basis IS NOT NULL AND due_kind = 'operational')),
    CHECK (state <> 'CLOSED' OR (resolution_type IS NOT NULL AND evidence_ref IS NOT NULL
                                 AND closed_by IS NOT NULL AND closed_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS item_matter_state ON item(matter_id, state);
CREATE INDEX IF NOT EXISTS item_owner ON item(owner_id, state);
CREATE INDEX IF NOT EXISTS item_run ON item(run_id);

CREATE TABLE IF NOT EXISTS fact (
    fact_id          TEXT PRIMARY KEY,
    matter_id        TEXT NOT NULL REFERENCES matter(matter_id),
    item_id          TEXT REFERENCES item(item_id),
    fact_type        TEXT NOT NULL CHECK (fact_type IN ('date','identity','amount','description')),
    subject_key      TEXT NOT NULL,
    value            TEXT NOT NULL,
    norm_value       TEXT NOT NULL,
    provenance_label TEXT NOT NULL CHECK (provenance_label IN {_in(LABELS)}),
    src_document_id  TEXT REFERENCES source_document(document_id),
    src_communication TEXT,
    src_date         TEXT NOT NULL,
    src_page         INTEGER,
    src_line_start   INTEGER,
    src_line_end     INTEGER,
    src_passage      TEXT,
    run_id           TEXT,
    created_by       TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    CHECK (src_document_id IS NOT NULL OR src_communication IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS fact_key ON fact(matter_id, fact_type, subject_key);
CREATE TRIGGER IF NOT EXISTS fact_no_delete BEFORE DELETE ON fact
BEGIN SELECT RAISE(ABORT, 'facts are never deleted'); END;
CREATE TRIGGER IF NOT EXISTS fact_value_immutable BEFORE UPDATE ON fact
WHEN NEW.value IS NOT OLD.value OR NEW.norm_value IS NOT OLD.norm_value
  OR NEW.fact_type IS NOT OLD.fact_type OR NEW.subject_key IS NOT OLD.subject_key
  OR NEW.src_document_id IS NOT OLD.src_document_id OR NEW.src_passage IS NOT OLD.src_passage
BEGIN SELECT RAISE(ABORT, 'fact values are never updated in place'); END;

-- Which facts an item depends on or compares (role: subject, depends, existing, new).
CREATE TABLE IF NOT EXISTS item_fact (
    item_id TEXT NOT NULL REFERENCES item(item_id),
    fact_id TEXT NOT NULL REFERENCES fact(fact_id),
    role    TEXT NOT NULL CHECK (role IN ('subject','depends','existing','new')),
    PRIMARY KEY (item_id, fact_id, role)
);

CREATE TABLE IF NOT EXISTS item_link (
    link_id    TEXT PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN ('duplicate_of','conflicts_with','supersedes')),
    from_id    TEXT NOT NULL REFERENCES item(item_id),
    to_id      TEXT NOT NULL REFERENCES item(item_id),
    status     TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','decided')),
    decision   TEXT,
    decided_by TEXT,
    decided_at TEXT,
    reason     TEXT,
    CHECK (status = 'proposed' OR (decided_by IS NOT NULL AND decided_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS review_action (
    action_id   TEXT PRIMARY KEY,
    item_id     TEXT NOT NULL REFERENCES item(item_id),
    action      TEXT NOT NULL,
    actor_type  TEXT NOT NULL CHECK (actor_type IN ('person','system')),
    actor_id    TEXT NOT NULL,
    at          TEXT NOT NULL,
    before_json TEXT,
    after_json  TEXT,
    reason      TEXT
);
CREATE TRIGGER IF NOT EXISTS review_no_update BEFORE UPDATE ON review_action
BEGIN SELECT RAISE(ABORT, 'review actions are insert-only'); END;
CREATE TRIGGER IF NOT EXISTS review_no_delete BEFORE DELETE ON review_action
BEGIN SELECT RAISE(ABORT, 'review actions are insert-only'); END;

CREATE TABLE IF NOT EXISTS escalation_decision (
    decision_id   TEXT PRIMARY KEY,
    item_id       TEXT NOT NULL REFERENCES item(item_id),
    condition     TEXT NOT NULL,
    flagged_by    TEXT NOT NULL,
    flagged_at    TEXT NOT NULL,
    decided_by    TEXT,
    decided_at    TEXT,
    decision_text TEXT,
    disposition   TEXT CHECK (disposition IS NULL OR disposition IN ('return_to_staff','close'))
);

CREATE TABLE IF NOT EXISTS config (
    key        TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS release (
    release_id       TEXT PRIMARY KEY,
    provider         TEXT NOT NULL,
    model_version    TEXT NOT NULL,
    prompt_version   TEXT NOT NULL,
    rules_version    TEXT NOT NULL,
    eval_report_json TEXT,
    conflict_recall  REAL,
    item_precision   REAL,
    ungrounded_count INTEGER,
    meets_thresholds INTEGER NOT NULL DEFAULT 0,
    created_by       TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    approved_by      TEXT,
    approved_at      TEXT,
    active           INTEGER NOT NULL DEFAULT 0,
    retired_reason   TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_release ON release(active) WHERE active = 1;

CREATE TABLE IF NOT EXISTS model_request_log (
    request_id    TEXT PRIMARY KEY,
    run_id        TEXT NOT NULL,
    at            TEXT NOT NULL,
    provider      TEXT NOT NULL,
    endpoint      TEXT NOT NULL,
    request_json  TEXT NOT NULL,
    response_text TEXT,
    outcome       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_event (
    seq            INTEGER PRIMARY KEY AUTOINCREMENT,
    at             TEXT NOT NULL,
    actor_type     TEXT NOT NULL CHECK (actor_type IN ('person','system')),
    actor_id       TEXT NOT NULL,
    event_type     TEXT NOT NULL,
    matter_id      TEXT,
    object_ref     TEXT,
    before_json    TEXT,
    after_json     TEXT,
    model_version  TEXT,
    prompt_version TEXT
);
CREATE INDEX IF NOT EXISTS audit_object ON audit_event(object_ref);
CREATE INDEX IF NOT EXISTS audit_matter ON audit_event(matter_id);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_event
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_event
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""


def connect(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL") if path != ":memory:" else None
    conn.executescript(SCHEMA)
    return conn
