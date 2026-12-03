"""DOC: Document Store (I-03, CT-07). Insert and read only; no update or delete of content.

Page text is prepared once at submission (R2: page-numbered and line-numbered text,
with optical character recognition for scans) and stored beside the original bytes and
their SHA-256 hash, so the passage a reviewer opens is the passage the model saw.
"""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import acc
from .core import Actor, Ledger
from .errors import NotFound, TooLarge, Unsupported


def media_type_for(filename: str, content: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf") and content.startswith(b"%PDF"):
        return "application/pdf"
    if name.endswith(".txt"):
        try:
            content.decode("utf-8")
            return "text/plain"
        except UnicodeDecodeError:
            pass
    raise Unsupported("Only PDF and UTF-8 text files are accepted.")


def _ocr_page(pdf_bytes: bytes, index: int) -> str:
    """OCR one PDF page with Tesseract, if installed. Returns '' when OCR is unavailable."""
    if not shutil.which("tesseract"):
        return ""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(pdf_bytes)
    image = pdf[index].render(scale=2).to_pil()
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "page.png"
        image.save(png)
        out = subprocess.run(["tesseract", str(png), "stdout", "--psm", "4"],
                             capture_output=True, text=True, timeout=60)
    return out.stdout if out.returncode == 0 else ""


def prepare_pages(content: bytes, media_type: str, max_pages: int) -> tuple[list[dict], str]:
    """R2: returns ([{"page": n, "text": ...}], method). Text files split pages on form feeds."""
    if media_type == "text/plain":
        text = content.decode("utf-8").replace("\r\n", "\n")
        pages = [t.strip("\n") for t in text.split("\f")]
        if len(pages) > max_pages:
            raise TooLarge(f"Documents are limited to {max_pages} pages.")
        return [{"page": i, "text": t} for i, t in enumerate(pages, 1)], "text"
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    if len(reader.pages) > max_pages:
        raise TooLarge(f"Documents are limited to {max_pages} pages.")
    pages, method = [], "pdf_text"
    for i, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        if not text:
            text = _ocr_page(content, i).strip()
            method = "ocr" if text else method
        pages.append({"page": i + 1, "text": "\n".join(ln.rstrip() for ln in text.split("\n") if ln.strip())})
    return pages, method


def readable(pages: list[dict]) -> bool:
    return any(p["text"].strip() for p in pages)


def get_document(ledger: Ledger, document_id: str) -> dict:
    with ledger.read() as conn:
        row = conn.execute("SELECT * FROM source_document WHERE document_id=?", (document_id,)).fetchone()
    if not row:
        raise NotFound("No such document.")
    d = dict(row)
    d["pages"] = json.loads(d["pages_json"])
    return d


def get_page(ledger: Ledger, actor: Actor, document_id: str, page: int) -> dict:
    """I-03 GET /documents/{id}/pages/{n}. Requires matter authorization; every view is logged."""
    doc = get_document(ledger, document_id)
    acc.require(ledger, actor, doc["matter_id"], "view_source")
    if not 1 <= page <= max(1, len(doc["pages"])):
        raise NotFound("No such page.")
    acc.log_view(ledger, actor, doc["matter_id"], f"document:{document_id}:page:{page}")
    text = doc["pages"][page - 1]["text"] if doc["pages"] else ""
    return {"document_id": document_id, "matter_id": doc["matter_id"], "filename": doc["filename"],
            "sha256": doc["sha256"], "page": page, "page_count": doc["page_count"], "kind": doc["kind"],
            "received_date": doc["received_date"], "text_method": doc["text_method"],
            "lines": text.split("\n") if text else []}
