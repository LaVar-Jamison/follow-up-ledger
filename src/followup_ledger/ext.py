"""EXT: Extraction Service (I-04, I-05, I-06; rules R2 to R5; FR-02, FR-18, NFR-02, NFR-10, NFR-16).

The only component that calls a model. It runs a stored document through the provider
named by the active, approved release, validates the output against the candidate
schema, discards anything outside it, and hands the candidate set to CHK. The model
call happens outside any database lock, so staff keep working while it runs (NFR-02).

Every failure ends in a named, visible run state (CT-11):
  HELD    "no approved release"                 (R3)
  FAILED  "unreadable"                          (R2)
  FAILED  "model timeout" / "model error"       (R4, after one retry)
  FAILED  "model error: output failed schema validation"  (R5)
  FAILED  "write error"                         (R11: nothing is written)
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from . import aud, cfg, chk, wfc
from .core import SYSTEM, Ledger, dumps, new_id
from .providers import ExtractionRequest, ProviderError, ProviderTimeout

TIMEOUT_SECONDS = 60
ATTEMPTS = 2  # one call plus one retry


class _Source(BaseModel):
    model_config = ConfigDict(extra="ignore")
    page: int
    line_start: int | None = None
    line_end: int | None = None
    passage: str


class _Fact(BaseModel):
    model_config = ConfigDict(extra="ignore")
    fact_type: Literal["date", "identity", "amount", "description"]
    subject_key: str
    value: str


class Candidate(BaseModel):
    model_config = ConfigDict(extra="ignore")   # any other field is discarded
    kind: Literal["item", "fact", "supersedes"]
    trigger_type: Literal["missing", "incomplete", "overdue", "conflicting", "superseding"] | None = None
    subject: str | None = None
    counterparty: str | None = ""
    fact: _Fact | None = None
    source: _Source
    identifying_facts: dict[str, str] | None = None
    confidence_band: Literal["high", "medium", "low"] | None = None

    @model_validator(mode="after")
    def _shape(self):
        if self.kind == "item" and not (self.trigger_type and self.subject and self.subject.strip()):
            raise ValueError("an item candidate needs trigger_type and subject")
        if self.kind in ("fact", "supersedes") and self.fact is None:
            raise ValueError("a fact or supersedes candidate needs a fact")
        return self


class CandidateSet(BaseModel):
    model_config = ConfigDict(extra="ignore")
    candidates: list[Candidate]


OUTPUT_SCHEMA = CandidateSet.model_json_schema()


def prompt_text(ledger: Ledger, prompt_version: str) -> str:
    path = ledger.settings.prompts_dir / f"{prompt_version}.md"
    return path.read_text() if path.exists() else ""


def parse_output(raw: str) -> list[dict]:
    """Keep only the first JSON object in the reply (text around it is discarded), then validate."""
    start = raw.find("{")
    if start < 0:
        raise ValueError("no JSON object in output")
    obj, _ = json.JSONDecoder().raw_decode(raw[start:])
    return [c.model_dump() for c in CandidateSet.model_validate(obj).candidates]


def _set_run(ledger: Ledger, run_id: str, matter_id: str, status: str, reason: str | None = None, **cols) -> None:
    with ledger.tx() as conn:
        sets = ", ".join(f"{k}=?" for k in cols)
        conn.execute(f"UPDATE extraction_run SET status=?, failure_reason=?{', ' + sets if sets else ''} WHERE run_id=?",
                     (status, reason, *cols.values(), run_id))
        aud.append(ledger, SYSTEM, f"run_{status.lower()}", matter_id=matter_id, object_ref=f"run:{run_id}",
                   after={"status": status, "reason": reason} | cols,
                   model_version=cols.get("model_version"), prompt_version=cols.get("prompt_version"))


def process_run(ledger: Ledger, run_id: str) -> dict:
    with ledger.read() as conn:
        run = conn.execute("SELECT * FROM extraction_run WHERE run_id=?", (run_id,)).fetchone()
        if not run or run["status"] not in ("RECEIVED", "HELD"):
            return dict(run) if run else {}
        run = dict(run)
        document = dict(conn.execute("SELECT document_id, matter_id, received_date, pages_json FROM source_document"
                                     " WHERE document_id=?", (run["document_id"],)).fetchone())
        matter_ref = conn.execute("SELECT opaque_ref FROM matter WHERE matter_id=?",
                                  (document["matter_id"],)).fetchone()[0]
    mid = document["matter_id"]
    pages = json.loads(document["pages_json"])

    release = cfg.active_release(ledger)                                             # R3
    if not release:
        _set_run(ledger, run_id, mid, "HELD", "no approved release")
        return _run(ledger, run_id)
    if not any(p["text"].strip() for p in pages):                                    # R2
        _set_run(ledger, run_id, mid, "FAILED", "unreadable", finished_at=ledger.clock.now())
        return _run(ledger, run_id)

    versions = {"release_id": release["release_id"], "provider": release["provider"],
                "model_version": release["model_version"], "prompt_version": release["prompt_version"]}
    _set_run(ledger, run_id, mid, "EXTRACTING", None, started_at=ledger.clock.now(), **versions)

    provider = ledger.providers.get(release["provider"])
    request = ExtractionRequest(run_id=run_id, matter_ref=matter_ref, prompt_version=release["prompt_version"],
                                prompt_text=prompt_text(ledger, release["prompt_version"]),
                                pages=pages, output_schema=OUTPUT_SCHEMA)
    raw, reason = None, None
    for attempt in range(1, ATTEMPTS + 1):                                           # R4
        outcome = "ok"
        try:
            raw = provider.complete(request, TIMEOUT_SECONDS)
            reason = None
        except ProviderTimeout:
            outcome, reason = "timeout", "model timeout"
        except ProviderError as e:
            outcome, reason = "error", "model error" + (f": {e}" if str(e) and "model" not in str(e) else "")
        _log_request(ledger, run_id, provider, request, raw if outcome == "ok" else None, f"{outcome} (attempt {attempt})")
        if outcome == "ok":
            break
    if reason:
        _set_run(ledger, run_id, mid, "FAILED", reason, finished_at=ledger.clock.now())
        return _run(ledger, run_id)

    try:                                                                             # R5 schema
        candidates = parse_output(raw or "")
    except (ValueError, ValidationError):
        _set_run(ledger, run_id, mid, "FAILED", "model error: output failed schema validation",
                 finished_at=ledger.clock.now())
        return _run(ledger, run_id)

    result = chk.check(ledger, mid, document, candidates, cfg.get(ledger, "escalation_list"))
    try:                                                                             # R11
        with ledger.tx() as conn:
            conn.execute("UPDATE extraction_run SET proposed_count=?, dropped_count=? WHERE run_id=?",
                         (len(candidates), len(result.dropped), run_id))
            wfc.create_candidates(ledger, run, document, result, release)
    except Exception as e:  # noqa: BLE001 - any failure leaves zero partial effect
        _set_run(ledger, run_id, mid, "FAILED", "write error", finished_at=ledger.clock.now())
        with ledger.tx():
            aud.append(ledger, SYSTEM, "run_write_error", matter_id=mid, object_ref=f"run:{run_id}",
                       after={"error": type(e).__name__})
        return _run(ledger, run_id)
    return _run(ledger, run_id)


def _log_request(ledger: Ledger, run_id: str, provider, request: ExtractionRequest, response: str | None,
                 outcome: str) -> None:
    with ledger.tx() as conn:
        conn.execute("INSERT INTO model_request_log VALUES (?,?,?,?,?,?,?,?)",
                     (new_id("REQ"), run_id, ledger.clock.now(), provider.name, provider.endpoint,
                      dumps(provider.captured_request(request)), response, outcome))


def _run(ledger: Ledger, run_id: str) -> dict:
    with ledger.read() as conn:
        return dict(conn.execute("SELECT * FROM extraction_run WHERE run_id=?", (run_id,)).fetchone())


def resume_held(ledger: Ledger) -> list[str]:
    """After a release is approved, HELD runs continue (R3)."""
    with ledger.read() as conn:
        held = [r[0] for r in conn.execute("SELECT run_id FROM extraction_run WHERE status='HELD' ORDER BY created_at")]
    for rid in held:
        process_run(ledger, rid)
    return held


def request_log(ledger: Ledger, run_id: str | None = None) -> list[dict]:
    with ledger.read() as conn:
        q = "SELECT * FROM model_request_log" + (" WHERE run_id=?" if run_id else "") + " ORDER BY at"
        return [dict(r) for r in conn.execute(q, (run_id,) if run_id else ())]


_ = re  # re kept for future passage normalization helpers
