"""local-rules: a deterministic, rule-based stand-in for the model.

It reads only the page text it is given and returns JSON in the candidate schema, so
it exercises exactly the same EXT validation, CHK rules, WFC guards and release gate
as a hosted model. It makes no network call. Its patterns were written by the same
author as the synthetic documents, so its evaluation scores show that the pipeline
and gates work, not that rule-based extraction generalizes (see docs/limitations).
"""
from __future__ import annotations

import json
import re

from ..norm import slug
from .base import ExtractionRequest, Provider

RE_FROM = re.compile(r"^From:\s*(.+)$", re.I)
RE_RE = re.compile(r"^Re:\s*(.+)$", re.I)
RE_INCIDENT = re.compile(r"^Date of (?:incident|loss|accident|injury):\s*(.+)$", re.I)
RE_NAME = re.compile(r"\b(?:Patient|Claimant|Client|Employee|Insured|Member|driver)\s+"
                     r"([A-Z][a-z]+(?:\s+[A-Z][a-z'\-]+)+)")
HEADER = re.compile(r"^(SYNTHETIC DOCUMENT|From:|To:|Date:|Re:|Date of (incident|loss|accident|injury):|Claim number:)", re.I)

FACT_LINES = [
    (re.compile(r"^(?:date of first visit|first visit date|first visit|initial visit date)\s*:\s*(.+)$", re.I),
     "date", "first_visit_date"),
    (re.compile(r"^(?:date of service|service date|first date of service)\s*:\s*(.+)$", re.I),
     "date", "date_of_service"),
    (re.compile(r"^(?:total charges|amount billed)\s*:\s*(.+)$", re.I), "amount", "billed_amount"),
]
NARRATIVE_FIRST_VISIT = re.compile(
    r"\bfirst (?:seen|treated|evaluated) on ((?:January|February|March|April|May|June|July|August|September|"
    r"October|November|December) \d{1,2}, \d{4}|\d{4}-\d{2}-\d{2})", re.I)
SUPERSEDE = re.compile(r"\b(?:supersedes|replaces|corrects)\b[^.]*\b(?:statement|record|report|summary)\b", re.I)

TRIGGERS = [  # order is priority when a sentence matches more than one
    ("overdue", "high", [r"\b(?:was|were) due (?:on|by)\b", r"\bpast due\b", r"\boverdue\b",
                         r"\bdeadline\b[^.]*\bpassed\b"]),
    ("incomplete", "medium", [r"\bnot included\b", r"\bis incomplete\b", r"\bunable to confirm\b",
                              r"\bno (?:response|reply)\b", r"\bawait(?:ing)? your response\b",
                              r"\bplease respond\b", r"\bleft blank\b"]),
    ("missing", "high", [r"\bha(?:s|ve) not (?:yet )?been (?:received|provided|sent|located|released)\b",
                         r"\bnot yet (?:received|available)\b", r"\bremains? outstanding\b",
                         r"\bstill (?:pending|waiting on|awaiting)\b"]),
]
LEADING = re.compile(r"^(?:the|our|your|we|that|this)\s+", re.I)


def _sentences(paragraph: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", paragraph) if s.strip()]


def _subject(sentence: str, match_start: int) -> str:
    phrase = sentence[:match_start].strip().rstrip(",;:")
    phrase = re.sub(r"\s+(?:is|are|was|were|has|have|had)$", "", phrase, flags=re.I).strip()
    phrase = LEADING.sub("", phrase)
    if 1 <= len(phrase.split()) <= 8 and "," not in phrase:
        return phrase[0].upper() + phrase[1:]
    return sentence.rstrip(".")[:140]


def extract(pages: list[dict]) -> dict:
    counterparty, client, incident = "", None, None
    candidates: list[dict] = []
    all_text = "\n".join(p["text"] for p in pages)
    supersede_doc = bool(SUPERSEDE.search(all_text))

    for p in pages:
        for line in p["text"].split("\n"):
            s = line.strip()
            if m := RE_FROM.match(s):
                counterparty = m[1].strip()
            elif m := RE_RE.match(s):
                if n := RE_NAME.search(m[1]):
                    client = n[1]
            elif m := RE_INCIDENT.match(s):
                incident = m[1].strip()

    who = slug(counterparty.replace("(synthetic)", "")) or "unknown"
    identifying = {k: v for k, v in (("client_name", client), ("incident_date", incident)) if v}

    def add(kind: str, page: int, passage: str, band: str, **extra) -> None:
        candidates.append({"kind": kind, "counterparty": counterparty,
                           "source": {"page": page, "passage": passage},
                           "identifying_facts": identifying, "confidence_band": band, **extra})

    for p in pages:
        paragraph: list[str] = []

        def flush() -> None:
            if not paragraph:
                return
            text = " ".join(paragraph)
            for sent in _sentences(text):
                if m := NARRATIVE_FIRST_VISIT.search(sent):
                    add("supersedes" if supersede_doc else "fact", p["page"], sent, "medium",
                        fact={"fact_type": "date", "subject_key": f"first_visit_date@{who}", "value": m[1]})
                for trigger, band, pats in TRIGGERS:
                    hit = next((re.search(pt, sent, re.I) for pt in pats if re.search(pt, sent, re.I)), None)
                    if hit:
                        add("item", p["page"], sent, band, trigger_type=trigger, subject=_subject(sent, hit.start()))
                        break
            paragraph.clear()

        for line in p["text"].split("\n"):
            s = line.strip()
            if not s or HEADER.match(s):
                flush()
                continue
            fact_hit = False
            for rx, ftype, key in FACT_LINES:
                if m := rx.match(s):
                    flush()
                    add("supersedes" if supersede_doc else "fact", p["page"], s, "high",
                        fact={"fact_type": ftype, "subject_key": f"{key}@{who}", "value": m[1].strip()})
                    fact_hit = True
                    break
            if not fact_hit:
                paragraph.append(s)
        flush()
    return {"candidates": candidates}


class LocalRulesProvider(Provider):
    name = "local-rules"
    model_version = "local-rules-1.0"
    endpoint = "local://rules (no network)"

    def complete(self, request: ExtractionRequest, timeout: float) -> str:
        return json.dumps(extract(request.pages))
