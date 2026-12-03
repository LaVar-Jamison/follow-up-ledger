"""Evaluation harness (NFR-11, evidence E-03).

Scores the candidate pipeline (provider -> EXT schema validation -> CHK rules) on the
labeled synthetic set, each document against a fresh copy of the seed ledger. Nothing
is written to the real ledger. Metrics:

  item precision   produced item candidates that match a labeled item / produced item candidates
  item recall      labeled items matched / labeled items (reported, no threshold)
  conflict recall  labeled conflicts found / labeled conflicts      (threshold 0.90)
  ungrounded       candidates dropped because the passage is not in the document (threshold 0)
  also reported:   supersession recall, duplicate recall, wrong-matter detection, escalations

A produced item matches a labeled item when the trigger type is equal and the labeled
phrase appears in the candidate's source passage (case and whitespace normalized).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import chk, intake
from .core import Ledger
from .ext import parse_output, OUTPUT_SCHEMA
from .providers import ExtractionRequest, ProviderError
from .settings import Settings

SPLITS = ("dev", "holdout")


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def _ratio(num: int, den: int) -> float:
    return round(num / den, 4) if den else 1.0


def evaluate(settings: Settings, provider: str, prompt_version: str, escalation_list: dict,
             providers=None, splits: tuple[str, ...] = SPLITS) -> dict:
    from . import seed  # avoid import cycle

    data_dir = settings.data_dir
    seed.require_manifest(data_dir)                                   # CT-03
    labels = sorted((data_dir / "labels").glob("*.json"))
    tmp_settings = Settings(**{**settings.__dict__, "db_path": ":memory:", "enforce_manifest": False})
    ledger = Ledger(tmp_settings)
    if providers is not None:
        ledger.providers = providers
    seed.load(ledger, password="evaluation-only")
    prov = ledger.providers.get(provider)
    prompt_path = settings.prompts_dir / f"{prompt_version}.md"
    prompt = prompt_path.read_text() if prompt_path.exists() else ""
    intake_user = ledger.conn.execute("SELECT user_id FROM user WHERE role='intake' LIMIT 1").fetchone()[0]
    from .acc import actor_for
    actor = actor_for(ledger, intake_user)

    per_doc = []
    for lp in labels:
        lab = json.loads(lp.read_text())
        if lab["split"] not in splits:
            continue
        path = data_dir / lab["document"]
        res = intake.submit_document(ledger, actor, lab["matter_id"], path.name, path.read_bytes(),
                                     received_date="2026-12-01", kind=lab["kind"], create_run=False)
        doc = dict(ledger.conn.execute("SELECT * FROM source_document WHERE document_id=?",
                                       (res["document_id"],)).fetchone())
        pages = json.loads(doc["pages_json"])
        opaque = ledger.conn.execute("SELECT opaque_ref FROM matter WHERE matter_id=?", (lab["matter_id"],)).fetchone()[0]
        req = ExtractionRequest("eval", opaque, prompt_version, prompt, pages, OUTPUT_SCHEMA)
        error = None
        try:
            candidates = parse_output(prov.complete(req, 60))
        except (ProviderError, ValueError) as e:
            candidates, error = [], f"{type(e).__name__}: {e}"
        result = chk.check(ledger, lab["matter_id"], doc, candidates, escalation_list)
        fact_key = {f"new:{f.key}": f.subject_key for f in result.facts}

        produced = [i for i in result.items if i.kind == "item"]
        matched_exp, tp = set(), 0
        item_rows = []
        for it in produced:
            hit = None
            for k, e in enumerate(lab["expected_items"]):
                if k not in matched_exp and e["trigger_type"] == it.trigger_type \
                        and _norm(e["passage_contains"]) in _norm(it.source.get("passage", "")):
                    hit = k
                    break
            if hit is not None:
                matched_exp.add(hit)
                tp += 1
            item_rows.append({"trigger_type": it.trigger_type, "subject": it.subject, "matched": hit is not None,
                              "passage": it.source.get("passage"), "escalation": it.escalation_condition,
                              "duplicate_of": it.duplicate_of})

        def keys(kind: str) -> set[str]:
            return {fact_key.get(ref, "") for i in result.items if i.kind == kind
                    for ref, role in i.fact_refs if role == "new"}

        conflicts_found = keys("conflict")
        supers_found = keys("supersede")
        exp_conf = [c["subject_key"] for c in lab["expected_conflicts"]]
        exp_sup = [c["subject_key"] for c in lab["expected_supersedes"]]
        dup_hits = 0
        for d in lab["expected_duplicates"]:
            ids = {x for i in produced for x in i.duplicate_of}
            subjects = {r[0] for r in ledger.conn.execute(
                f"SELECT subject FROM item WHERE item_id IN ({','.join('?' * len(ids))})", tuple(ids))} if ids else set()
            dup_hits += d["existing_subject"] in subjects
        per_doc.append({
            "document": lab["document"], "split": lab["split"], "matter_id": lab["matter_id"], "error": error,
            "produced_items": len(produced), "true_positive_items": tp, "expected_items": len(lab["expected_items"]),
            "missed_items": [e for k, e in enumerate(lab["expected_items"]) if k not in matched_exp],
            "expected_conflicts": len(exp_conf), "found_conflicts": sum(k in conflicts_found for k in exp_conf),
            "unexpected_conflicts": sorted(conflicts_found - set(exp_conf)),
            "expected_supersedes": len(exp_sup), "found_supersedes": sum(k in supers_found for k in exp_sup),
            "expected_duplicates": len(lab["expected_duplicates"]), "found_duplicates": dup_hits,
            "expected_wrong_matter": lab["expected_wrong_matter"], "wrong_matter_flagged": result.wrong_matter is not None,
            "expected_escalations": lab["expected_escalations"],
            "escalations": sum(1 for i in produced if i.escalation_condition),
            "ungrounded": len(result.dropped), "items": item_rows,
        })

    def summarize(rows: list[dict]) -> dict:
        s = lambda k: sum(r[k] for r in rows)  # noqa: E731
        return {
            "documents": len(rows),
            "item_precision": _ratio(s("true_positive_items"), s("produced_items")) if s("produced_items") else 0.0,
            "item_recall": _ratio(s("true_positive_items"), s("expected_items")),
            "conflict_recall": _ratio(s("found_conflicts"), s("expected_conflicts")),
            "unexpected_conflicts": sum(len(r["unexpected_conflicts"]) for r in rows),
            "supersede_recall": _ratio(s("found_supersedes"), s("expected_supersedes")),
            "duplicate_recall": _ratio(s("found_duplicates"), s("expected_duplicates")),
            "wrong_matter_correct": sum(r["expected_wrong_matter"] == r["wrong_matter_flagged"] for r in rows),
            "escalations_expected": s("expected_escalations"), "escalations_flagged": s("escalations"),
            "ungrounded_count": s("ungrounded"),
            "produced_items": s("produced_items"), "true_positive_items": s("true_positive_items"),
            "expected_items": s("expected_items"), "expected_conflicts": s("expected_conflicts"),
            "found_conflicts": s("found_conflicts"), "errors": sum(1 for r in rows if r["error"]),
        }

    ledger.close()
    return {"provider": provider, "model_version": prov.model_version, "prompt_version": prompt_version,
            "escalation_list": escalation_list,
            "summary": summarize(per_doc),
            "by_split": {sp: summarize([r for r in per_doc if r["split"] == sp]) for sp in splits},
            "documents": per_doc}


def label_files(data_dir: Path) -> list[Path]:
    return sorted((data_dir / "labels").glob("*.json"))
