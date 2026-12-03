"""CHK: Checking Service (I-06 in, I-07 out). Deterministic rules R5 to R10.

CHK reads the stored document and the ledger, and changes nothing. It turns a
validated candidate set from EXT into checked proposals with flags and proposed
links. Grounding, wrong-matter, duplicate, conflict, supersession and escalation
are decided here by ordinary code so that a model change cannot weaken them (CH-7).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .core import Ledger
from .norm import normalize_date, normalize_text, normalize_value, subject_similarity, whitespace_normalized

DUPLICATE_SIMILARITY = 0.5


@dataclass
class ProposedFact:
    key: str                     # local key within this run, e.g. "f0"
    fact_type: str
    subject_key: str
    value: str
    norm_value: str
    source: dict


@dataclass
class ProposedItem:
    kind: str                    # item | conflict | supersede
    trigger_type: str
    subject: str
    counterparty: str
    source: dict                 # page, line_start, line_end, passage
    confidence_band: str | None
    fact_refs: list[tuple[str, str]] = field(default_factory=list)  # ("new:f0" | "fact:<id>", role)
    escalation_condition: str | None = None
    wrong_matter_hold: bool = False
    duplicate_of: list[str] = field(default_factory=list)          # existing item ids
    supersedes_items: list[str] = field(default_factory=list)      # existing items to link and flag
    conflict_with_items: list[str] = field(default_factory=list)   # items owning the existing fact
    identifying: dict = field(default_factory=dict)


@dataclass
class CheckResult:
    facts: list[ProposedFact]
    items: list[ProposedItem]
    dropped: list[dict]
    wrong_matter: dict | None
    rereview_targets: list[str]


# ------------------------------------------------------------------------- R5

def grounded(passage: str, pages: list[dict], page: int) -> bool:
    """The passage must be found verbatim (whitespace normalized) on the claimed page."""
    if not passage or not passage.strip() or page < 1 or page > len(pages):
        return False
    hay = whitespace_normalized(pages[page - 1]["text"]).lower()
    return whitespace_normalized(passage).lower() in hay


def locate_lines(passage: str, page_text: str) -> tuple[int, int] | None:
    lines = page_text.split("\n")
    target = whitespace_normalized(passage).lower()
    # Smallest window first, so a one-line passage is reported as one line.
    for size in range(1, 9):
        for i in range(0, len(lines) - size + 1):
            window = whitespace_normalized(" ".join(lines[i:i + size])).lower()
            if target in window:
                return i + 1, i + size
    return None


# ------------------------------------------------------------------------- R10

def escalation_match(texts: list[str], fact_types: list[str], escalation_list: dict) -> str | None:
    blob = " ".join(t for t in texts if t).lower()
    for term in escalation_list.get("terms", []):
        if re.search(r"\b" + re.escape(term.lower()) + r"\b", blob):
            return f"term '{term}'"
    for ft in fact_types:
        if ft and ft in escalation_list.get("fact_types", []):
            return f"fact type '{ft}'"
    return None


# ------------------------------------------------------------------------- R7

def find_duplicates(conn, matter_id: str, trigger_type: str, subject: str, counterparty: str,
                    exclude: set[str] = frozenset()) -> list[str]:
    """Same matter only. Same trigger type, same normalized counterparty, and normalized subject
    equal or token-overlap of at least DUPLICATE_SIMILARITY. Never across matters."""
    rows = conn.execute(
        "SELECT item_id, subject, counterparty FROM item WHERE matter_id=? AND trigger_type=?"
        " AND state NOT IN ('REJECTED','CLOSED')", (matter_id, trigger_type)).fetchall()
    cp = normalize_text(counterparty)
    out = []
    for r in rows:
        if r["item_id"] in exclude or normalize_text(r["counterparty"]) != cp:
            continue
        if (normalize_text(r["subject"]) == normalize_text(subject)
                or subject_similarity(r["subject"], subject) >= DUPLICATE_SIMILARITY):
            out.append(r["item_id"])
    return out


def items_referencing_fact(conn, fact_id: str, states=("OPEN", "UNASSIGNED")) -> list[str]:
    q = ("SELECT DISTINCT i.item_id FROM item i JOIN item_fact f ON f.item_id=i.item_id WHERE f.fact_id=?"
         f" AND i.state IN ({','.join('?' * len(states))})")
    return [r[0] for r in conn.execute(q, (fact_id, *states))]


# ------------------------------------------------------------------- check()

def check(ledger: Ledger, matter_id: str, document: dict, candidates: list[dict],
          escalation_list: dict) -> CheckResult:
    """Apply R5 to R10 to a schema-valid candidate list for one document. Pure: writes nothing."""
    pages = json.loads(document["pages_json"]) if isinstance(document.get("pages_json"), str) else document["pages"]
    conn = ledger.conn
    with ledger.read():
        matter = dict(conn.execute("SELECT * FROM matter WHERE matter_id=?", (matter_id,)).fetchone())
        facts: list[ProposedFact] = []
        items: list[ProposedItem] = []
        dropped: list[dict] = []
        rereview: set[str] = set()
        identifying: dict = {}

        # R5 grounding first: an ungrounded candidate never reaches review.
        kept = []
        for c in candidates:
            src = c["source"]
            if not grounded(src.get("passage", ""), pages, int(src.get("page", 0))):
                dropped.append({"reason": "no matching source passage", "candidate": c})
                continue
            if not src.get("line_start"):
                loc = locate_lines(src["passage"], pages[int(src["page"]) - 1]["text"])
                if loc:
                    src["line_start"], src["line_end"] = loc
            kept.append(c)
            for k, v in (c.get("identifying_facts") or {}).items():
                if v and k not in identifying:
                    identifying[k] = v

        # R6 wrong matter: compare extracted identifying facts with the matter record.
        wrong = None
        mismatches = {}
        if identifying.get("client_name") and normalize_text(identifying["client_name"]) != normalize_text(matter["client_name"]):
            mismatches["client_name"] = [identifying["client_name"], matter["client_name"]]
        if identifying.get("incident_date"):
            iso = normalize_date(identifying["incident_date"])
            if iso and iso != matter["incident_date"]:
                mismatches["incident_date"] = [iso, matter["incident_date"]]
        if mismatches:
            wrong = {"matter_id": matter_id, "mismatches": mismatches}

        def existing_facts(ft: str, key: str):
            return conn.execute(
                "SELECT * FROM fact WHERE matter_id=? AND fact_type=? AND subject_key=? ORDER BY created_at",
                (matter_id, ft, key)).fetchall()

        def owner_items(fact_id: str) -> list[str]:
            return [r[0] for r in conn.execute(
                "SELECT item_id FROM item_fact WHERE fact_id=? UNION SELECT item_id FROM fact"
                " WHERE fact_id=? AND item_id IS NOT NULL", (fact_id, fact_id))]

        seen_fact = set()
        for idx, c in enumerate(kept):
            src = {k: c["source"].get(k) for k in ("page", "line_start", "line_end", "passage")}
            fact = c.get("fact")
            fkey = None
            if fact and fact.get("value"):
                norm = normalize_value(fact["fact_type"], fact["value"])
                sig = (fact["fact_type"], fact["subject_key"], norm)
                if sig not in seen_fact:
                    seen_fact.add(sig)
                    fkey = f"f{len(facts)}"
                    facts.append(ProposedFact(fkey, fact["fact_type"], fact["subject_key"], fact["value"], norm, src))
                else:
                    fkey = next(f.key for f in facts if (f.fact_type, f.subject_key, f.norm_value) == sig)

            if c["kind"] == "item":
                it = ProposedItem(kind="item", trigger_type=c["trigger_type"], subject=c["subject"],
                                  counterparty=c.get("counterparty") or "", source=src,
                                  confidence_band=c.get("confidence_band"), identifying=identifying)
                if fkey:
                    it.fact_refs.append((f"new:{fkey}", "subject"))
                it.duplicate_of = find_duplicates(conn, matter_id, it.trigger_type, it.subject, it.counterparty)
                items.append(it)

            elif c["kind"] == "supersedes" and fact:
                # R9: link the new source to every open item that referenced the earlier fact.
                norm = normalize_value(fact["fact_type"], fact["value"])
                olds = [f for f in existing_facts(fact["fact_type"], fact["subject_key"]) if f["norm_value"] != norm]
                if olds:
                    targets: list[str] = []
                    for old in olds:
                        targets += items_referencing_fact(conn, old["fact_id"])
                    targets = sorted(set(targets))
                    rereview.update(targets)
                    old_vals = ", ".join(sorted({o["value"] for o in olds}))
                    it = ProposedItem(
                        kind="supersede", trigger_type="superseding",
                        subject=f"Superseding record: {fact['subject_key']} now {fact['value']} (was {old_vals})",
                        counterparty=c.get("counterparty") or "", source=src,
                        confidence_band=c.get("confidence_band"), identifying=identifying,
                        fact_refs=[(f"new:{fkey}", "new")] + [(f"fact:{o['fact_id']}", "existing") for o in olds],
                        supersedes_items=targets)
                    items.append(it)

        # R8 conflicts: every extracted fact (not supersessions) against facts already on the matter.
        supersede_keys = {(c["fact"]["fact_type"], c["fact"]["subject_key"]) for c in kept
                          if c["kind"] == "supersedes" and c.get("fact")}
        for f in facts:
            if (f.fact_type, f.subject_key) in supersede_keys:
                continue
            differing = [e for e in existing_facts(f.fact_type, f.subject_key) if e["norm_value"] != f.norm_value]
            if not differing:
                continue
            owners = sorted({o for e in differing for o in owner_items(e["fact_id"])})
            old_vals = ", ".join(sorted({e["value"] for e in differing}))
            counterparty = next((c.get("counterparty") for c in kept if c.get("counterparty")), "")
            items.append(ProposedItem(
                kind="conflict", trigger_type="conflicting",
                subject=f"Conflicting {f.subject_key}: {f.value} (this document) vs {old_vals} (on record)",
                counterparty=counterparty or "", source=f.source, confidence_band="high", identifying=identifying,
                fact_refs=[(f"new:{f.key}", "new")] + [(f"fact:{e['fact_id']}", "existing") for e in differing],
                conflict_with_items=owners))

        # R10 escalation, R6 hold, applied to every proposed item.
        for it in items:
            fact_types = [next((f.fact_type for f in facts if f"new:{f.key}" == ref), None) for ref, _ in it.fact_refs]
            it.escalation_condition = escalation_match([it.subject, it.source.get("passage", "")],
                                                       fact_types, escalation_list)
            it.wrong_matter_hold = wrong is not None

    return CheckResult(facts=facts, items=items, dropped=dropped, wrong_matter=wrong,
                       rereview_targets=sorted(rereview))
