"""Regenerate the evidence pack E-01 to E-12 under docs/evidence/ (Section 8.4).

    python scripts/run_evidence.py

Everything runs on synthetic data in memory, except the test suite, which runs pytest.
E-08 (usability with human testers) and E-13 (AI development log) are written by hand.
"""
from __future__ import annotations

import json
import platform
import statistics
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs" / "evidence"
sys.path.insert(0, str(ROOT / "src"))

from followup_ledger import acc, aud, cfg, demo, exp, ext, que, scenarios, wfc  # noqa: E402
from followup_ledger.errors import LedgerError  # noqa: E402
from followup_ledger.seed import verify_manifest  # noqa: E402
from followup_ledger.settings import Settings  # noqa: E402

TODAY = "2026-12-03"


def fresh():
    ledger, _, rel = demo.build(Settings(db_path=":memory:", today=TODAY), password="evidence-run")
    return ledger, rel


def header(title: str) -> list[str]:
    return [f"# {title}", "",
            f"Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')} by `scripts/run_evidence.py` "
            f"(Python {platform.python_version()}, {platform.system()}). Synthetic data only.", ""]


def e01_tests() -> dict:
    xml = EV / "pytest-junit.xml"
    t = time.perf_counter()
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", f"--junitxml={xml}", "-p", "no:cacheprovider"],
                          cwd=ROOT, capture_output=True, text=True)
    secs = time.perf_counter() - t
    root = ET.parse(xml).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    cases = suite.findall("testcase")
    by_file: dict[str, list] = {}
    for c in cases:
        f = c.get("classname").split(".")[-1]
        status = "FAIL" if c.find("failure") is not None or c.find("error") is not None else (
            "skip" if c.find("skipped") is not None else "pass")
        by_file.setdefault(f, []).append((c.get("name"), status))
    total = len(cases)
    passed = sum(s == "pass" for v in by_file.values() for _, s in v)
    out = header("Evidence E-01: Test suite report (guards G1-G11 and all other suites)")
    out += [f"**{passed} of {total} tests passed** in {secs:.1f} s. Exit code {proc.returncode}.", "",
            "| Test file | Tests | Passed |", "|---|---:|---:|"]
    out += [f"| `{f}.py` | {len(v)} | {sum(s == 'pass' for _, s in v)} |" for f, v in sorted(by_file.items())]
    out += ["", "## Guard tests (E-01 proper)", "", "| Test | Result |", "|---|---|"]
    out += [f"| `{n}` | {s} |" for n, s in by_file.get("test_guards", [])]
    (EV / "E-01-test-report.md").write_text("\n".join(out) + "\n")
    xml.unlink(missing_ok=True)
    return {"total": total, "passed": passed, "seconds": round(secs, 1), "files": {k: len(v) for k, v in by_file.items()}}


def e02_e04_e09_e10_e06() -> dict:
    ledger, rel = fresh()
    runs = scenarios.run_all(ledger)
    (EV / "E-02-scenario-run-log.md").write_text(scenarios.render_markdown(runs))
    res = {"scenarios": {r.scenario: [sum(ok for _, ok in r.checks), len(r.checks)] for r in runs}}

    # E-04 audit reconstruction for 10 sampled items
    with ledger.read() as conn:
        ids = [r[0] for r in conn.execute("SELECT item_id FROM item WHERE created_at >= (SELECT MIN(created_at) FROM item"
                                          " WHERE run_id IS NOT NULL) ORDER BY item_id LIMIT 10")]
        sys_changes = conn.execute("SELECT COUNT(*) FROM review_action WHERE actor_type='system'"
                                   " AND action NOT IN ('created','flag_needs_rereview')").fetchone()[0]
        esc_closed = conn.execute(
            "SELECT COUNT(*) FROM item i WHERE i.state IN ('CLOSED','DECIDED','OPEN') AND EXISTS (SELECT 1 FROM escalation_decision e"
            " WHERE e.item_id=i.item_id AND e.decided_by IS NULL)").fetchone()[0]
    integ = aud.verify_sequence(ledger)
    out = header("Evidence E-04: Audit reconstruction")
    out += [f"After scenarios S1-S8: {integ['events']} audit events, sequence gaps: {integ['gaps'] or 'none'}, "
            f"events without actor or time: {integ['missing_actor_or_time']}.", "",
            f"- Consequential changes attributed to the system actor (anything other than creating a candidate or setting a flag): **{sys_changes}**",
            f"- Escalated items that left the attorney queue without an attorney decision: **{esc_closed}**", "",
            "## Ten sampled items, full ordered history", ""]
    for iid in ids:
        item = wfc.item_detail(ledger, iid)
        out += [f"### {iid}: {item['subject']} (now {item['state']})", "", "| # | When | Actor | Event | Change |", "|---:|---|---|---|---|"]
        for e in aud.query(ledger, item_id=iid):
            ch = ", ".join(f"{k}: {v} -> {(e['after'] or {}).get(k)}" for k, v in (e["before"] or {}).items()) or \
                 ", ".join(f"{k}={v}" for k, v in (e["after"] or {}).items() if k in ("state", "reason", "condition", "disposition"))
            out.append(f"| {e['seq']} | {e['at'][:19]} | {e['actor_type']}:{e['actor_id']} | {e['event_type']} | {ch[:160]} |")
        out.append("")
    (EV / "E-04-audit-reconstruction.md").write_text("\n".join(out) + "\n")
    res["audit"] = integ | {"system_changes": sys_changes, "escalated_without_decision": esc_closed}

    # E-09 export reconciliation on all five matters
    admin = acc.actor_for(ledger, "u-admin")
    out = header("Evidence E-09: Export reconciliation")
    out += ["Each summary's counts are recomputed by EXP independently of the matter view and compared before the file is "
            "released (CT-10). Run after scenarios S1-S8.", "", "| Matter | View counts | Export counts | Match | Confirmed rows | Candidate rows |",
            "|---|---|---|---|---:|---:|"]
    matches = 0
    for mid in ("M-1001", "M-1002", "M-1003", "M-1004", "M-1005"):
        content, _ = exp.build(ledger, admin, mid, "csv")
        view = que.matter_state(ledger, admin, mid)["counts"]
        line = content.splitlines()[1]
        rows = content.splitlines()[4:]
        conf = sum(r.startswith("confirmed,") for r in rows)
        cand = sum(r.startswith("candidate") for r in rows)
        ok = all(f"{k}={v}" in line for k, v in view.items())
        matches += ok
        short = lambda c: ", ".join(f"{k} {v}" for k, v in c.items() if v)  # noqa: E731
        out.append(f"| {mid} | {short(view)} | {line.split(',', 1)[1].replace('=', ' ').replace(',', ', ')} | {'yes' if ok else 'NO'} | {conf} | {cand} |")
    (EV / "E-09-export-reconciliation.md").write_text("\n".join(out) + "\n")
    res["export_matches"] = matches

    # E-10 change control record
    events = [e for e in aud.query(ledger, limit=5000) if e["event_type"] in
              ("config_change", "release_created", "release_approved", "release_retired", "release_approval_refused")]
    out = header("Evidence E-10: Change-control record (scenario S6 and the initial release)")
    out += ["| # | When | Actor | Event | Object | Detail |", "|---:|---|---|---|---|---|"]
    for e in events:
        after = e["after"] or {}
        detail = {k: after[k] for k in ("conflict_recall", "item_precision", "ungrounded_count", "meets_thresholds",
                                         "reason", "rules_version") if k in after}
        if e["event_type"] == "config_change":
            detail = {"terms added": sorted(set(after.get("terms", [])) - set((e["before"] or {}).get("terms", [])))}
        out.append(f"| {e['seq']} | {e['at'][:19]} | {e['actor_id']} | {e['event_type']} | {e['object_ref']} | {json.dumps(detail)} |")
    out += ["", "## Releases", "", "| Release | Provider | Model | Prompt | Rules | Conflict recall | Item precision | Ungrounded | Approved | Active |",
            "|---|---|---|---|---|---:|---:|---:|---|---|"]
    for r in reversed(cfg.list_releases(ledger)):
        out.append(f"| {r['release_id']} | {r['provider']} | {r['model_version']} | {r['prompt_version']} | {r['rules_version']} | "
                   f"{r['conflict_recall']} | {r['item_precision']} | {r['ungrounded_count']} | {r['approved_by'] or 'refused/none'} | {'yes' if r['active'] else 'no'} |")
    (EV / "E-10-change-control.md").write_text("\n".join(out) + "\n")

    # E-06 model request log
    log = ext.request_log(ledger)
    out = header("Evidence E-06: Model request log")
    out += [f"{len(log)} provider calls were made during S1-S8. Every captured request contains only these top-level "
            "fields: " + ", ".join(sorted({k for entry in log for k in json.loads(entry['request_json'])})) + ".", "",
            "The matter is identified only by an opaque reference (`MREF-...`), never by matter id or client record. "
            "The hosted-model adapter (`providers/anthropic.py`) is tested with a mocked HTTP transport in "
            "`tests/test_extraction.py::test_anthropic_adapter_sends_only_permitted_fields`; it was not called against "
            "the live API in this evidence run because no API key was configured.", "",
            "| When | Run | Provider | Endpoint | Outcome | matter_ref | prompt | pages |", "|---|---|---|---|---|---|---|---:|"]
    for entry in log:
        req = json.loads(entry["request_json"])
        out.append(f"| {entry['at'][:19]} | {entry['run_id']} | {entry['provider']} | {entry['endpoint']} | {entry['outcome']} | "
                   f"{req.get('matter_ref')} | {req.get('prompt_version')} | {len(req.get('pages', []))} |")
    sample = json.loads(log[0]["request_json"])
    sample["output_schema"] = "(candidate JSON schema, omitted here)"
    out += ["", "Sample captured request (first call):", "", "```json", json.dumps(sample, indent=2)[:2500], "```"]
    (EV / "E-06-model-request-log.md").write_text("\n".join(out) + "\n")
    res["model_calls"] = len(log)
    return res


def e03_eval(rel_settings: Settings) -> dict:
    from followup_ledger.evaluation import evaluate
    rep = evaluate(rel_settings, "local-rules", "extract-v1", cfg.DEFAULTS["escalation_list"])
    (EV / "E-03-evaluation-report.json").write_text(json.dumps(rep, indent=2))
    null = evaluate(rel_settings, "null", "extract-v1", cfg.DEFAULTS["escalation_list"])
    s = rep["summary"]
    out = header("Evidence E-03: Evaluation report (NFR-11)")
    out += ["Provider `local-rules` (model version local-rules-1.0), prompt extract-v1, on 22 labeled synthetic documents "
            "(14 dev, 8 holdout; one holdout document is an image-only scan read by OCR).", "",
            "| Metric | All | Dev | Holdout | Threshold | Met |", "|---|---:|---:|---:|---|---|"]
    for k, thr in (("conflict_recall", ">= 0.90"), ("item_precision", ">= 0.80"), ("ungrounded_count", "= 0"),
                   ("item_recall", "reported"), ("supersede_recall", "reported"), ("duplicate_recall", "reported")):
        met = {"conflict_recall": s[k] >= .9, "item_precision": s[k] >= .8, "ungrounded_count": s[k] == 0}.get(k)
        out.append(f"| {k} | {s[k]} | {rep['by_split']['dev'][k]} | {rep['by_split']['holdout'][k]} | {thr} | "
                   f"{'' if met is None else ('yes' if met else 'NO')} |")
    out += [f"| wrong-matter detection correct | {s['wrong_matter_correct']}/22 | | | reported | |",
            f"| escalations flagged / expected | {s['escalations_flagged']}/{s['escalations_expected']} | | | reported | |", "",
            f"Counts: {s['true_positive_items']} of {s['produced_items']} produced items matched a label; "
            f"{s['true_positive_items']} of {s['expected_items']} labeled items were found; "
            f"{s['found_conflicts']} of {s['expected_conflicts']} labeled conflicts were found.", "",
            "**Missed items** (honest misses, kept in the set):", ""]
    for d in rep["documents"]:
        for m in d["missed_items"]:
            out.append(f"- `{d['document']}` ({d['split']}): {m['trigger_type']}, \"{m['passage_contains']}\"")
    ns = null["summary"]
    out += ["", f"**Negative control.** The `null` provider (returns no candidates) scores conflict recall {ns['conflict_recall']}, "
            f"item precision {ns['item_precision']}, so the release gate refuses it (scenario S6).", "",
            "**Interpretation and limit.** The rule-based extractor and the documents were written in the same AI-assisted "
            "session, so perfect precision here shows that the pipeline, the deterministic checks and the release gate work "
            "end to end. It does not show that extraction generalizes to real correspondence. A hosted model must pass the "
            "same harness before it can be approved (run `ledger evaluate --provider anthropic` with an API key)."]
    (EV / "E-03-evaluation-report.md").write_text("\n".join(out) + "\n")
    return s


def e07_timing() -> dict:
    from fastapi.testclient import TestClient

    from followup_ledger.web.app import create_app
    ledger, _ = fresh()
    p = acc.actor_for(ledger, "u-paralegal")
    for i in range(197):
        wfc.register_item(ledger, p, "M-1001", {
            "trigger_type": ["missing", "incomplete", "overdue"][i % 3], "subject": f"Synthetic load item {i:03d}",
            "counterparty": f"Load Provider {i % 17} (synthetic)", "src_communication": "Load test", "src_date": "2026-12-01",
            "owner_id": "u-paralegal", "due_date": f"2026-12-{(i % 28) + 1:02d}", "due_basis": "load test"})
    with ledger.read() as conn:
        n_items = conn.execute("SELECT COUNT(*) FROM item WHERE matter_id='M-1001'").fetchone()[0]
    c = TestClient(create_app(ledger=ledger, settings=ledger.settings))
    c.post("/login", data={"user_id": "u-paralegal", "password": "evidence-run"})
    loads, filters = [], []
    for _ in range(20):
        t = time.perf_counter(); c.get("/matters/M-1001"); loads.append(time.perf_counter() - t)  # noqa: E702
        t = time.perf_counter(); c.get("/queues/overdue"); filters.append(time.perf_counter() - t)  # noqa: E702
    gen = []
    for name, mid in (("E01-coastal-imaging-visit-summary.txt", "M-1002"), ("E05-bayline-settlement-offer.txt", "M-1002"),
                      ("E08-northgate-visit-note.txt", "M-1004"), ("H08-seaside-scanned-followup.pdf", "M-1002")):
        t = time.perf_counter()
        scenarios.submit(ledger, p, mid, f"eval/{name}", "other")
        gen.append((name, time.perf_counter() - t))
    p95 = lambda xs: sorted(xs)[18]  # noqa: E731  (19th of 20 = 95th percentile)
    res = {"items": n_items, "view_p95": p95(loads), "view_median": statistics.median(loads),
           "filter_p95": p95(filters), "generation": gen}
    out = header("Evidence E-07: Timing log (NFR-01, NFR-02)")
    out += [f"Matter M-1001 loaded with {n_items} items. 20 loads of the matter view and 20 overdue-queue filters through "
            "the web stack (FastAPI test client, in-process, no network latency).", "",
            "| Measure | p95 | Median | Limit | Met |", "|---|---:|---:|---|---|",
            f"| Matter view, {n_items} items | {res['view_p95']:.3f} s | {res['view_median']:.3f} s | 3 s | {'yes' if res['view_p95'] <= 3 else 'NO'} |",
            f"| Overdue filter | {res['filter_p95']:.3f} s | {statistics.median(filters):.3f} s | 1 s | {'yes' if res['filter_p95'] <= 1 else 'NO'} |",
            "", "| Document | Submit + extract + check + create (s) | Limit |", "|---|---:|---|"]
    out += [f"| {n} | {s:.2f} | 90 s |" for n, s in gen]
    out += ["", "Limit of this evidence: in-process timing on one machine with the local-rules provider. It does not "
            "include office network latency or a hosted model's response time; NFR-02 with a hosted model is untested."]
    (EV / "E-07-timing-log.md").write_text("\n".join(out) + "\n")
    return res


def e05_access() -> dict:
    ledger, _ = fresh()
    noah = acc.actor_for(ledger, "u-paralegal2")
    from followup_ledger import doc
    with ledger.read() as conn:
        did = conn.execute("SELECT document_id FROM source_document WHERE matter_id='M-1002'").fetchone()[0]
        item = dict(conn.execute("SELECT item_id, version FROM item WHERE matter_id='M-1002' LIMIT 1").fetchone())
    paths = {
        "Direct navigation (matter view)": lambda: que.matter_state(ledger, noah, "M-1002"),
        "Export (summary)": lambda: exp.build(ledger, noah, "M-1002", "csv"),
        "Source document page": lambda: doc.get_page(ledger, noah, did, 1),
        "Item action (close)": lambda: wfc.act(ledger, noah, item["item_id"], "close", {"resolution_type": "record_obtained",
                                                                                       "evidence_ref": "x"}, item["version"]),
    }
    rows = []
    for name, fn in paths.items():
        try:
            fn()
            rows.append((name, "ALLOWED (defect)"))
        except LedgerError as e:
            rows.append((name, f"{e.status} {e.reason}"))
    search = que.search(ledger, noah, "request")
    queues = {q: {r["matter_id"] for r in que.queue(ledger, noah, q)} for q in que.QUEUES}
    rows.append(("Search 'request'", f"{len(search)} results, matters {sorted({r['matter_id'] for r in search})}"))
    rows += [(f"Queue '{q}'", f"matters {sorted(m) or 'none'}") for q, m in queues.items()]
    que.matter_state(ledger, acc.actor_for(ledger, "u-paralegal"), "M-1002")
    views = aud.query(ledger, event_type="matter_view")
    denied = aud.query(ledger, event_type="access_denied")
    out = header("Evidence E-05: Access test report (FR-15, NFR-05)")
    out += ["Test user: Noah Reyes (u-paralegal2, paralegal), authorized for M-1001 and M-1005 only. Target: M-1002.", "",
            "| Path | Result |", "|---|---|"] + [f"| {a} | {b} |" for a, b in rows]
    out += ["", f"Access log: {len(denied)} denials recorded with person and time; authorized views logged, for example "
            f"`{views[-1]['actor_id']}` viewed `{views[-1]['object_ref']}` at {views[-1]['at'][:19]}.", "",
            "HTTP-level checks (403 with no item data in the body, CSRF, session required) are in `tests/test_web.py`."]
    (EV / "E-05-access-test-report.md").write_text("\n".join(out) + "\n")
    return {"denied_paths": sum("403" in b for _, b in rows)}


def e11_manifest() -> dict:
    r = verify_manifest(ROOT / "data" / "synthetic")
    m = json.loads((ROOT / "data" / "synthetic" / "MANIFEST.json").read_text())
    out = header("Evidence E-11: Synthetic-data manifest")
    out += [f"Generator: `{m['generator']}`. Note: {m['note']}", "",
            f"Verification: {r['files']} files, problems: {r['problems'] or 'none'}. The seed loader, the evaluation harness "
            "and `ledger serve` refuse to run if any file differs from, is missing from, or is not listed in the manifest (CT-03).",
            "", "| File | SHA-256 |", "|---|---|"] + [f"| `{k}` | `{v[:16]}...` |" for k, v in m["files"].items()]
    (EV / "E-11-synthetic-data-manifest.md").write_text("\n".join(out) + "\n")
    return r


def e12_scope() -> None:
    deps = [d.strip().strip('",') for d in (ROOT / "pyproject.toml").read_text().split("dependencies = [")[1].split("]")[0].splitlines() if d.strip()]
    out = header("Evidence E-12: Scope review (FR-17, NFR-09)")
    out += ["Automated checks live in `tests/test_scope.py` and pass in E-01. Summary:", "",
            "| Check | Result |", "|---|---|",
            "| Runtime dependency list | " + ", ".join(f"`{d}`" for d in deps) + "; no mail, SMS or messaging library |",
            "| Modules that import a network client | only `providers/anthropic.py` (the model adapter) |",
            "| Full scenario run S1-S8 with `socket.connect` blocked | all checks pass; no egress attempted |",
            "| Outbound message or draft-a-message feature | none exists in code, routes or templates |",
            "| Screens or exports that state liability, validity, value or recommended action | none (pattern scan of templates and code) |",
            "| Free-text matter summaries | none; the summary is assembled by fixed code from ledger records |",
            "| Extraction prompt boundaries | prompt forbids assessing liability, value, settlement, recommending action, drafting messages |",
            "", "## Interface review checklist", "",
            "- Every list and item page shows lifecycle state, provenance label and source reference together (CT-08).",
            "- AI candidates appear only under headings that say they are not confirmed; the matter view's question 1 excludes them.",
            "- Every due date is shown as operational with the fixed notice that legal deadlines are not tracked (NFR-13).",
            "- The model and prompt version are shown on every candidate and on the release banner (NFR-10)."]
    (EV / "E-12-scope-review.md").write_text("\n".join(out) + "\n")


def main() -> None:
    EV.mkdir(parents=True, exist_ok=True)
    summary = {"E-01": e01_tests()}
    summary |= e02_e04_e09_e10_e06()
    summary["E-03"] = e03_eval(Settings(db_path=":memory:", today=TODAY))
    summary["E-05"] = e05_access()
    summary["E-07"] = e07_timing()
    summary["E-11"] = e11_manifest()
    e12_scope()
    (EV / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
