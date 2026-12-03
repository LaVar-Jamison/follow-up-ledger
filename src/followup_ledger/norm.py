"""Deterministic normalization used by the checking rules (R6, R7, R8)."""
from __future__ import annotations

import re
from datetime import date, datetime

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}

DATE_PATTERNS = [
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
    re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)"
               r"\s+(\d{1,2}),\s*(\d{4})\b", re.I),
    re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"),
    re.compile(r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)"
               r"\s+(\d{4})\b", re.I),
]


def find_date(text: str) -> tuple[str, str] | None:
    """First date in text as (matched text, ISO date)."""
    best = None
    for i, pat in enumerate(DATE_PATTERNS):
        m = pat.search(text)
        if not m:
            continue
        try:
            if i == 0:
                d = date(int(m[1]), int(m[2]), int(m[3]))
            elif i == 1:
                d = date(int(m[3]), MONTHS[m[1].lower()], int(m[2]))
            elif i == 2:
                d = date(int(m[3]), int(m[1]), int(m[2]))
            else:
                d = date(int(m[3]), MONTHS[m[2].lower()], int(m[1]))
        except ValueError:
            continue
        if best is None or m.start() < best[0]:
            best = (m.start(), m.group(0), d.isoformat())
    return (best[1], best[2]) if best else None


def normalize_date(value: str) -> str | None:
    found = find_date(value)
    return found[1] if found else None


def is_iso_date(value: str | None) -> bool:
    if not value:
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def normalize_amount(value: str) -> str | None:
    m = re.search(r"\$?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", value)
    if not m:
        return None
    return f"{float(m[1].replace(',', '')):.2f}"


def normalize_text(value: str) -> str:
    value = value.lower().replace("(synthetic)", "")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_value(fact_type: str, value: str) -> str:
    if fact_type == "date":
        return normalize_date(value) or normalize_text(value)
    if fact_type == "amount":
        return normalize_amount(value) or normalize_text(value)
    return normalize_text(value)


def slug(value: str) -> str:
    return normalize_text(value).replace(" ", "-")


STOPWORDS = {"the", "a", "an", "of", "for", "from", "to", "and", "our", "your", "their", "this", "that",
             "is", "are", "was", "were", "be", "been", "has", "have", "with", "on", "in", "by", "at",
             "request", "requested", "follow", "up"}


def subject_tokens(subject: str) -> set[str]:
    return {t for t in normalize_text(subject).split() if t not in STOPWORDS}


def subject_similarity(a: str, b: str) -> float:
    ta, tb = subject_tokens(a), subject_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def whitespace_normalized(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()
