"""Extraction path: R1-R5, FR-02, FR-18, NFR-10, NFR-16 and the model request log (E-06)."""
import json

import httpx
import pytest

from conftest import candidates
from followup_ledger import ext, intake
from followup_ledger.errors import Forbidden, TooLarge, Unsupported
from followup_ledger.providers.anthropic import AnthropicProvider
from followup_ledger.providers.base import ExtractionRequest, Provider


def test_document_stored_before_processing_with_hash(ledger, who, submit):
    res = submit(who["P"], "M-1002", "eval/E03-gulfway-incident-report-response.txt")
    with ledger.read() as conn:
        d = conn.execute("SELECT sha256, page_count, text_method FROM source_document WHERE document_id=?",
                         (res["document_id"],)).fetchone()
    assert len(d["sha256"]) == 64 and d["page_count"] == 1 and d["text_method"] == "text"


def test_idempotent_resubmission(ledger, who, submit):
    a = submit(who["P"], "M-1002", "eval/E03-gulfway-incident-report-response.txt")
    n = len(candidates(ledger, a["run_id"]))
    b = submit(who["P"], "M-1002", "eval/E03-gulfway-incident-report-response.txt")
    assert b["duplicate"] and b["document_id"] == a["document_id"] and b["run_id"] == a["run_id"]
    with ledger.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM item WHERE src_document_id=?", (a["document_id"],)).fetchone()[0] == n


def test_unauthorized_or_wrong_role_submission_refused(ledger, who):
    with pytest.raises(Forbidden):
        intake.submit_document(ledger, who["N"], "M-1002", "a.txt", b"hello", "2026-12-01", "other")
    with pytest.raises(Forbidden):
        intake.submit_document(ledger, who["A"], "M-1002", "a.txt", b"hello", "2026-12-01", "other")


def test_media_type_and_size_limits(ledger, who):
    with pytest.raises(Unsupported):
        intake.submit_document(ledger, who["P"], "M-1002", "a.exe", b"MZ\x90", "2026-12-01", "other")
    with pytest.raises(TooLarge):
        intake.submit_document(ledger, who["P"], "M-1002", "big.txt", "\f".join(["p"] * 21).encode(), "2026-12-01", "other")


def test_ocr_scan_is_read(ledger, who, submit):
    res = submit(who["P"], "M-1002", "eval/H08-seaside-scanned-followup.pdf")
    with ledger.read() as conn:
        assert conn.execute("SELECT text_method FROM source_document WHERE document_id=?",
                            (res["document_id"],)).fetchone()[0] == "ocr"
    assert res["run"]["status"] == "EXTRACTED" and candidates(ledger, res["run_id"])


class _Sequence(Provider):
    name, model_version, endpoint = "local-rules", "local-rules-1.0", "fake"

    def __init__(self, outputs):
        self.outputs = list(outputs)

    def complete(self, request, timeout):
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def test_one_retry_then_success(ledger, who, submit):
    from followup_ledger.providers import ProviderTimeout
    from followup_ledger.providers.local_rules import extract
    pages = [{"page": 1, "text": (ledger.settings.data_dir / "eval/E03-gulfway-incident-report-response.txt").read_text().strip("\n")}]
    ledger.providers.register("local-rules", _Sequence([ProviderTimeout("t"), json.dumps(extract(pages))]))
    res = submit(who["P"], "M-1002", "eval/E03-gulfway-incident-report-response.txt")
    assert res["run"]["status"] == "EXTRACTED" and len(ext.request_log(ledger, res["run_id"])) == 2


def test_text_outside_json_and_extra_fields_are_discarded():
    raw = ('Here you go: {"candidates": [{"kind": "item", "trigger_type": "missing", "subject": "X", "advice": "settle",'
           ' "source": {"page": 1, "passage": "p"}}]} Hope this helps!')
    out = ext.parse_output(raw)
    assert out[0]["subject"] == "X" and "advice" not in out[0]


def test_write_error_leaves_zero_partial_effect(ledger, who, submit, monkeypatch):
    from followup_ledger import wfc
    real = wfc._insert
    calls = {"n": 0}

    def flaky(conn, table, row):
        if table == "item":
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("simulated failure on the second item")
        return real(conn, table, row)

    monkeypatch.setattr(wfc, "_insert", flaky)
    with ledger.read() as conn:
        before = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("item", "fact", "item_link")}
    res = submit(who["P"], "M-1001", "eval/E01-coastal-imaging-visit-summary.txt")
    with ledger.read() as conn:
        after = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("item", "fact", "item_link")}
    assert res["run"]["status"] == "FAILED" and res["run"]["failure_reason"] == "write error"
    assert before == after


def test_anthropic_adapter_sends_only_permitted_fields():
    """E-06: capture the exact HTTP request the adapter would send."""
    captured = {}

    def handler(request: httpx.Request):
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={"content": [{"type": "text", "text": '{"candidates": []}'}]})

    p = AnthropicProvider(api_key="test-key", model="claude-sonnet-5-5", transport=httpx.MockTransport(handler))
    req = ExtractionRequest("RUN-1", "MREF-abc123", "extract-v1", "SYSTEM PROMPT",
                            [{"page": 1, "text": "Line one\nLine two"}], {"type": "object"})
    assert p.complete(req, 60) == '{"candidates": []}'
    body = captured["body"]
    assert captured["url"] == "https://api.anthropic.com/v1/messages"
    assert set(body) == {"model", "max_tokens", "temperature", "system", "messages"}
    content = body["messages"][0]["content"]
    assert "MREF-abc123" in content and "Line two" in content and "extract-v1" in content
    assert "M-100" not in content and "matter_id" not in content


def test_anthropic_without_key_fails_run_with_named_reason(ledger, who, submit):
    ledger.providers.register("local-rules", AnthropicProvider(api_key=None, model="m"))
    res = submit(who["P"], "M-1002", "eval/E03-gulfway-incident-report-response.txt")
    assert res["run"]["status"] == "FAILED" and res["run"]["failure_reason"].startswith("model error")


def test_request_log_payload_has_only_permitted_fields(ledger, who, submit):
    res = submit(who["P"], "M-1002", "eval/E03-gulfway-incident-report-response.txt")
    log = ext.request_log(ledger, res["run_id"])
    sent = json.loads(log[0]["request_json"])
    assert set(sent) == {"matter_ref", "prompt_version", "pages", "output_schema"}
    assert sent["matter_ref"].startswith("MREF-") and "M-1002" not in json.dumps(sent)


def test_passage_location_is_the_smallest_window():
    """Regression: a one-line passage was reported as spanning lines 3-10."""
    from followup_ledger.chk import grounded, locate_lines
    text = "a\nb\nFirst visit: 2026-03-14\nc"
    assert locate_lines("First visit: 2026-03-14", text) == (3, 3)
    assert locate_lines("b First   visit:", text) == (2, 3)
    assert grounded("first visit:  2026-03-14", [{"page": 1, "text": text}], 1)
    assert not grounded("first visit: 2026-03-15", [{"page": 1, "text": text}], 1)
