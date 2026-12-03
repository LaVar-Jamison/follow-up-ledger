"""Scenarios S1 to S8 (Section 2.6) as executable checks. Used by the test suite and by
`ledger scenarios`, which writes the scenario run log (evidence E-02) with before and
after database counts for every scenario.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass, field

from . import acc, aud, cfg, ext, intake, que, wfc
from .core import Ledger
from .errors import LedgerError
from .providers import ProviderTimeout
from .providers.base import Provider

TABLES = ("item", "fact", "item_link", "review_action", "escalation_decision", "source_document",
          "extraction_run", "audit_event")


@dataclass
class Run:
    scenario: str
    title: str
    log: list[str] = field(default_factory=list)
    checks: list[tuple[str, bool]] = field(default_factory=list)
    before: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)

    def note(self, msg: str) -> None:
        self.log.append(msg)

    def check(self, desc: str, ok: bool) -> bool:
        self.checks.append((desc, bool(ok)))
        return bool(ok)

    @property
    def passed(self) -> bool:
        return all(ok for _, ok in self.checks)


def counts(ledger: Ledger) -> dict:
    with ledger.read() as conn:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def refused(fn, code: str | None = None) -> tuple[bool, str]:
    try:
        fn()
    except LedgerError as e:
        return (code is None or e.code == code or e.status == code), f"{e.status} {e.code}: {e.reason}"
    return False, "not refused"


def actors(ledger: Ledger) -> dict:
    return {k: acc.actor_for(ledger, v) for k, v in
            {"P": "u-paralegal", "N": "u-paralegal2", "I": "u-intake", "A": "u-attorney", "D": "u-admin"}.items()}


def submit(ledger: Ledger, actor, matter_id: str, rel_path: str, kind: str, received: str = "2026-12-03") -> dict:
    path = ledger.settings.data_dir / rel_path
    res = intake.submit_document(ledger, actor, matter_id, path.name, path.read_bytes(), received, kind)
    run = ext.process_run(ledger, res["run_id"]) if res["run_id"] and not res["duplicate"] else None
    return res | {"run": run}


def items_of_run(ledger: Ledger, run_id: str) -> list[dict]:
    with ledger.read() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM item WHERE run_id=? ORDER BY created_at", (run_id,))]


def v(ledger: Ledger, item_id: str) -> int:
    with ledger.read():
        return wfc.get_item(ledger, item_id)["version"]


def do(ledger, actor, item_id, action, **payload):
    return wfc.act(ledger, actor, item_id, action, payload, v(ledger, item_id))


@contextmanager
def scenario(ledger: Ledger, sid: str, title: str):
    r = Run(sid, title)
    r.before = counts(ledger)
    yield r
    r.after = counts(ledger)


# ------------------------------------------------------------------------ S1

def s1(ledger: Ledger) -> Run:
    a = actors(ledger)
    with scenario(ledger, "S1", "Record arrives with a conflicting date") as r:
        with ledger.read() as conn:
            intake_fact = dict(conn.execute("SELECT * FROM fact WHERE matter_id='M-1001' AND subject_key="
                                            "'first_visit_date@coastal-imaging-center'").fetchone())
        res = submit(ledger, a["P"], "M-1001", "eval/E01-coastal-imaging-visit-summary.txt", "medical_record")
        r.note(f"Paralegal submitted E01 to M-1001: run {res['run_id']} -> {res['run']['status']}")
        items = items_of_run(ledger, res["run_id"])
        conflict = next((i for i in items if i["trigger_type"] == "conflicting"), None)
        r.check("A candidate conflict item is proposed", conflict is not None and conflict["state"] == "CANDIDATE")
        detail = wfc.item_detail(ledger, conflict["item_id"])
        values = sorted(f["value"] for f in detail["facts"])
        r.note(f"Conflict item {conflict['item_id']}: {conflict['subject']}")
        r.check("Conflict shows both values, each with its own source",
                values == ["2026-03-11", "2026-03-14"] and all(f["src_document_id"] for f in detail["facts"])
                and len({f["src_document_id"] for f in detail["facts"]}) == 2)
        r.check("Every candidate is labeled 'extracted' with model and prompt version",
                all(i["provenance_label"] == "extracted" and i["model_version"] and i["prompt_version"] for i in items))
        item = do(ledger, a["P"], conflict["item_id"], "confirm", owner_id="u-paralegal", due_date="2026-12-10",
                  due_basis="5 business days after conflict confirmed on 2026-12-03")
        r.note(f"Paralegal confirmed the conflict with owner and due date: state {item['state']}")
        facts = wfc.item_detail(ledger, conflict["item_id"])["facts"]
        r.check("Confirmation relabels both facts 'conflicting' (by the paralegal)",
                item["state"] == "OPEN" and all(f["provenance_label"] == "conflicting" for f in facts))
        ok, msg = refused(lambda: do(ledger, a["P"], conflict["item_id"], "close", resolution_type="conflict_resolved",
                                     evidence_ref="call log"), "g6_conflict")
        r.note(f"Close before a recorded resolution: {msg}")
        r.check("The conflict stays open until a person records a resolution", ok)
        new_fact = next(f for f in facts if f["value"] == "2026-03-14")
        do(ledger, a["P"], conflict["item_id"], "resolve_conflict", accepted_fact_id=new_fact["fact_id"],
           basis="Provider scheduling record confirms 2026-03-14; intake date was the client's estimate")
        item = do(ledger, a["P"], conflict["item_id"], "close", resolution_type="conflict_resolved",
                  evidence_ref=f"document:{res['document_id']}")
        r.note(f"Resolved (accepted 2026-03-14 with basis) and closed: {item['state']} by {item['closed_by']}")
        with ledger.read() as conn:
            after = dict(conn.execute("SELECT * FROM fact WHERE fact_id=?", (intake_fact["fact_id"],)).fetchone())
        r.check("Neither original value was overwritten", after["value"] == intake_fact["value"] == "2026-03-11")
        r.check("Resolution is recorded with person, time and basis",
                item["resolution_basis"] and item["closed_by"] == "u-paralegal" and item["closed_at"])
    return r


# ------------------------------------------------------------------------ S2

def s2(ledger: Ledger) -> Run:
    a = actors(ledger)
    with scenario(ledger, "S2", "Duplicate request") as r:
        base = {"trigger_type": "missing", "counterparty": "Coastal Imaging Center (synthetic)",
                "src_communication": "Records request letter", "src_date": "2026-12-01",
                "owner_id": "u-paralegal", "due_date": "2026-12-31", "due_basis": "30 days after request sent on 2026-12-01"}
        first = wfc.register_item(ledger, a["P"], "M-1001", base | {"subject": "Medical records request"})
        second = wfc.register_item(ledger, a["N"], "M-1001", base | {"subject": "medical records request (imaging)",
                                                                       "owner_id": "u-paralegal2"})
        r.note(f"Paige registered {first['item_id']}; Noah registered {second['item_id']} for the same provider")
        detail = wfc.item_detail(ledger, second["item_id"])
        link = next((ln for ln in detail["links"] if ln["kind"] == "duplicate_of"), None)
        r.check("The second entry is flagged as a candidate duplicate with a link to the first",
                second["duplicate_candidate"] == 1 and link and link["to_id"] == first["item_id"])
        with ledger.read() as conn:
            n = conn.execute("SELECT COUNT(*) FROM item WHERE item_id IN (?,?) AND state='OPEN'",
                             (first["item_id"], second["item_id"])).fetchone()[0]
        r.check("Item count stays two; the system did not merge", n == 2)
        ok, msg = refused(lambda: do(ledger, a["P"], first["item_id"], "close", resolution_type="record_obtained",
                                     evidence_ref="x"), "g6_duplicate")
        r.note(f"Close while the duplicate is undecided: {msg}")
        r.check("Close is blocked while the duplicate proposal is undecided", ok)
        ok, msg = refused(lambda: do(ledger, a["P"], second["item_id"], "merge"), "invalid")
        r.check("Merge without a reason is refused", ok)
        merged = do(ledger, a["P"], second["item_id"], "merge", reason="Same request entered twice")
        link = wfc.item_detail(ledger, second["item_id"])["links"][0]
        r.note(f"Merged {second['item_id']} into {first['item_id']}: link decided by {link['decided_by']}")
        r.check("Merge records person, time and reason; later item closed as merged",
                merged["state"] == "CLOSED" and merged["resolution_type"] == "merged"
                and link["decided_by"] == "u-paralegal" and link["decided_at"] and link["reason"])
        with ledger.read() as conn:
            other = conn.execute("SELECT COUNT(*) FROM item WHERE matter_id<>'M-1001' AND duplicate_candidate=1").fetchone()[0]
        r.check("Unrelated items on other matters are not flagged", other == 0)
    return r


# ------------------------------------------------------------------------ S3

def s3(ledger: Ledger) -> Run:
    a = actors(ledger)
    with scenario(ledger, "S3", "Item touches legal judgment") as r:
        res = submit(ledger, a["P"], "M-1002", "eval/E05-bayline-settlement-offer.txt", "insurer_letter")
        items = items_of_run(ledger, res["run_id"])
        offer = next(i for i in items if "respond to this offer" in (i["src_passage"] or "").lower())
        r.note(f"Insurer letter produced {len(items)} candidates; offer item matched {offer['escalation_condition']}")
        r.check("The candidate matches the escalation list when created", offer["escalation_match"] == 1)
        item = do(ledger, a["P"], offer["item_id"], "confirm")
        r.check("On confirmation the item routes to the attorney queue",
                item["state"] == "ESCALATED" and any(q["item_id"] == offer["item_id"] for q in que.queue(ledger, a["A"], "attorney")))
        for action, payload, code in (("close", {"resolution_type": "item_withdrawn", "evidence_ref": "x"}, "g4"),
                                      ("unescalate", {}, "g4"), ("assign", {}, "g4")):
            ok, msg = refused(lambda: wfc.act(ledger, a["P"], offer["item_id"], action, payload, v(ledger, offer["item_id"])), code)
            r.note(f"Staff {action}: {msg}")
            r.check(f"Staff '{action}' on an escalated item is refused", ok)
        ok, msg = refused(lambda: do(ledger, a["P"], offer["item_id"], "decide", decision_text="x", disposition="close"), "forbidden")
        r.check("A paralegal cannot record an attorney decision (403)", ok)
        item = do(ledger, a["A"], offer["item_id"], "decide", disposition="close",
                  decision_text="Attorney will respond to the insurer directly; ledger item closed.")
        d = wfc.item_detail(ledger, offer["item_id"])["decisions"][0]
        r.note(f"Attorney decided: {item['state']}, decision {d['decision_id']} by {d['decided_by']}")
        r.check("The decision is recorded with person, time, flag source and disposition; only then the item closes",
                item["state"] == "CLOSED" and d["decided_by"] == "u-attorney" and d["decided_at"]
                and d["flagged_by"] and d["disposition"] == "close")
        other = next(i for i in items if i["item_id"] != offer["item_id"])
        do(ledger, a["P"], other["item_id"], "confirm")
        do(ledger, a["A"], other["item_id"], "decide", disposition="return_to_staff",
           decision_text="Routine records follow-up; staff may handle.")
        back = do(ledger, a["P"], other["item_id"], "assign", owner_id="u-paralegal", due_date="2026-12-17",
                  due_basis="Insurer asked for the records; 14 days from 2026-12-03")
        r.check("An attorney can return a false match to staff, who then assign it", back["state"] == "OPEN")
        with ledger.read() as conn:
            bad = conn.execute(
                "SELECT COUNT(*) FROM item i WHERE i.escalation_match=1 AND i.state IN ('CLOSED','DECIDED','OPEN')"
                " AND NOT EXISTS (SELECT 1 FROM escalation_decision e WHERE e.item_id=i.item_id AND e.decided_by IS NOT NULL)"
                " AND EXISTS (SELECT 1 FROM escalation_decision e WHERE e.item_id=i.item_id)").fetchone()[0]
        r.check("Audit query: zero escalated items left the queue without an attorney decision", bad == 0)
    return r


# ------------------------------------------------------------------------ S4

def s4(ledger: Ledger) -> Run:
    a = actors(ledger)
    original = ledger.clock.today().isoformat()
    with scenario(ledger, "S4", "Overdue request (controlled clock)") as r:
        lead = cfg.get(ledger, "lead_time_days")
        item = wfc.register_item(ledger, a["P"], "M-1004", {
            "trigger_type": "missing", "subject": "Neurology consult note", "counterparty": "Northgate Medical Group (synthetic)",
            "src_communication": "Records request letter", "src_date": "2026-11-08", "owner_id": "u-paralegal",
            "due_date": "2026-12-08", "due_basis": "30 days after request sent on 2026-11-08"})
        ids = lambda name: {q["item_id"] for q in que.queue(ledger, a["P"], name)}  # noqa: E731
        ledger.clock.set_today("2026-12-04")
        r.check(f"Not due soon on 2026-12-04 (lead time {lead} days)", item["item_id"] not in ids("due_soon"))
        ledger.clock.set_today("2026-12-05")
        r.check("Appears on the owner's due-soon list on 2026-12-05", item["item_id"] in ids("due_soon")
                and item["item_id"] in {q["item_id"] for q in que.queue(ledger, a["P"], "mine") if q["due_status"] == "due_soon"})
        ledger.clock.set_today("2026-12-09")
        now = wfc.item_detail(ledger, item["item_id"])
        r.check("Overdue the day after the due date, with its basis shown", item["item_id"] in ids("overdue") and now["due_basis"])
        r.check("Owner and state unchanged by the monitor", now["owner_id"] == "u-paralegal" and now["state"] == "OPEN"
                and now["version"] == item["version"])
        with ledger.read() as conn:
            no_owner = conn.execute("SELECT COUNT(*) FROM item WHERE state='OPEN' AND owner_id IS NULL").fetchone()[0]
        r.check("Report of overdue items with no owner returns zero", no_owner == 0)
        r.note(f"Overdue on 2026-12-09: {sorted(ids('overdue'))}")
        ledger.clock.set_today(original)
    return r


# ------------------------------------------------------------------------ S5

def s5(ledger: Ledger) -> Run:
    a = actors(ledger)
    with scenario(ledger, "S5", "Wrong-matter submission") as r:
        res = submit(ledger, a["P"], "M-1004", "eval/E09-lakeview-notes-wrong-matter.txt", "medical_record")
        items = items_of_run(ledger, res["run_id"])
        d = wfc.item_detail(ledger, items[0]["item_id"])
        r.note(f"Document for {d['identifying'].get('client_name')} submitted to M-1004 ({d['matter_client_name']})")
        r.check("Wrong-matter hold raised on every candidate from the document",
                items and all(i["wrong_matter_hold"] == 1 for i in items))
        r.check("The extracted client name is shown beside the matter's client name",
                d["identifying"].get("client_name") == "Lena Okafor" and d["matter_client_name"] == "Theo Brandt")
        ok, msg = refused(lambda: do(ledger, a["P"], items[0]["item_id"], "confirm"), "g2_hold")
        r.note(f"Confirm under hold: {msg}")
        r.check("Confirmation is refused while the hold is set", ok)
        ok, msg = refused(lambda: do(ledger, a["P"], items[0]["item_id"], "reassign_matter", target_matter_id="M-1005"), "forbidden")
        r.note(f"Paralegal not authorized for M-1005 tries to reassign: {msg}")
        r.check("Only a user authorized for both matters can reassign", ok)
        moved = do(ledger, a["D"], items[0]["item_id"], "reassign_matter", target_matter_id="M-1005",
                   reason="Document concerns Lena Okafor")
        with ledger.read() as conn:
            doc_matter = conn.execute("SELECT matter_id FROM source_document WHERE document_id=?",
                                      (res["document_id"],)).fetchone()[0]
        events = aud.query(ledger, event_type="document_reassigned")
        r.check("Reassignment moves the document and candidates and clears the hold",
                moved["matter_id"] == "M-1005" and moved["wrong_matter_hold"] == 0 and doc_matter == "M-1005")
        r.check("Reassignment is recorded with person and time on both matters",
                {e["matter_id"] for e in events if e["object_ref"] == f"document:{res['document_id']}"} == {"M-1004", "M-1005"}
                and all(e["actor_id"] == "u-admin" for e in events))
    return r


# ------------------------------------------------------------------------ S6

def s6(ledger: Ledger) -> Run:
    a = actors(ledger)
    with scenario(ledger, "S6", "Model or rule change is gated") as r:
        bad = cfg.create_release(ledger, a["D"], "null", "extract-v1")
        r.note(f"Release {bad['release_id']} (null provider): conflict recall {bad['conflict_recall']}, "
               f"precision {bad['item_precision']}")
        ok, msg = refused(lambda: cfg.approve_release(ledger, a["D"], bad["release_id"]), "below_threshold")
        r.note(f"Approve below threshold: {msg}")
        r.check("Approval is refused when the evaluation is below the NFR-11 thresholds", ok)
        esc = cfg.get(ledger, "escalation_list")
        out = cfg.set_value(ledger, a["D"], "escalation_list", esc | {"terms": esc["terms"] + ["lien"]})
        r.note(f"Administrator added 'lien' to the escalation list; retired release {out['retired_release']}")
        r.check("A rule change retires the active release", out["retired_release"] and cfg.active_release(ledger) is None)
        res = submit(ledger, a["P"], "M-1002", "eval/E04-seaside-itemized-statement.txt", "bill")
        r.note(f"Submission while no release is active: run {res['run']['status']} ({res['run']['failure_reason']})")
        r.check("Extraction is held until a new release is approved", res["run"]["status"] == "HELD"
                and not items_of_run(ledger, res["run_id"]))
        good = cfg.create_release(ledger, a["D"], "local-rules", "extract-v1")
        cfg.approve_release(ledger, a["D"], good["release_id"])
        resumed = ext.resume_held(ledger)
        run = intake.run_status(ledger, a["P"], res["run_id"])
        items = items_of_run(ledger, res["run_id"])
        r.note(f"New release {good['release_id']} evaluated and approved; resumed {resumed}; run {run['status']}")
        r.check("The held run resumes after approval", run["status"] == "EXTRACTED" and items)
        r.check("Every new candidate shows the version that produced it",
                all(i["model_version"] == good["model_version"] and i["prompt_version"] == "extract-v1" for i in items))
        types = {e["event_type"] for e in aud.query(ledger)}
        r.check("Change record: config change, retirement, release creation and approval are audited",
                {"config_change", "release_retired", "release_created", "release_approved",
                 "release_approval_refused"} <= types)
    return r


# ------------------------------------------------------------------------ S7

def s7(ledger: Ledger) -> Run:
    a = actors(ledger)
    with scenario(ledger, "S7", "Superseding letter") as r:
        with ledger.read() as conn:
            deps = [dict(x) for x in conn.execute(
                "SELECT i.* FROM item i JOIN item_fact f ON f.item_id=i.item_id JOIN fact fa ON fa.fact_id=f.fact_id"
                " WHERE fa.subject_key='date_of_service@bayview-physical-therapy' AND i.state='OPEN' ORDER BY i.item_id")]
        res = submit(ledger, a["P"], "M-1003", "eval/E07-bayview-corrected-statement.txt", "bill")
        items = items_of_run(ledger, res["run_id"])
        sup = next(i for i in items if i["trigger_type"] == "superseding")
        r.note(f"Corrected statement produced {sup['item_id']}: {sup['subject']}")
        after = [wfc.item_detail(ledger, d["item_id"]) for d in deps]
        r.check("Both dependent open items are flagged 'needs re-review'",
                len(deps) == 2 and all(x["needs_rereview"] == 1 for x in after))
        r.check("Each is linked to the new source", all(any(ln["kind"] == "supersedes" and ln["from_id"] == sup["item_id"]
                                                            for ln in x["links"]) for x in after))
        r.check("Their values are unchanged", all(x["subject"] == d["subject"] and x["due_date"] == d["due_date"]
                                                  and x["owner_id"] == d["owner_id"] for x, d in zip(after, deps)))
        ok, msg = refused(lambda: do(ledger, a["P"], deps[0]["item_id"], "close", resolution_type="record_obtained",
                                     evidence_ref="x"), "g6_rereview")
        r.note(f"Close while flagged: {msg}")
        r.check("Neither can be closed until a person clears the flag", ok)
        do(ledger, a["P"], deps[0]["item_id"], "clear_rereview", reason="Checked new first date of service 2026-02-03")
        closed = do(ledger, a["P"], deps[0]["item_id"], "close", resolution_type="record_obtained",
                    evidence_ref=f"document:{res['document_id']}")
        r.check("After a person clears it, the item can close", closed["state"] == "CLOSED")
    return r


# ------------------------------------------------------------------------ S8

class _Timeout(Provider):
    name, model_version, endpoint = "local-rules", "local-rules-1.0", "local://forced-timeout"

    def complete(self, request, timeout):
        raise ProviderTimeout("forced timeout")


class _Malformed(Provider):
    name, model_version, endpoint = "local-rules", "local-rules-1.0", "local://malformed"

    def complete(self, request, timeout):
        return 'Sure! {"candidates": [{"kind": "item", "source": {"page": 1}}]}'


def s8(ledger: Ledger) -> Run:
    a = actors(ledger)
    with scenario(ledger, "S8", "Extraction fails") as r:
        real = ledger.providers.get("local-rules")
        try:
            ledger.providers.register("local-rules", _Timeout())
            before = counts(ledger)["item"]
            res = submit(ledger, a["P"], "M-1002", "eval/H02-gulfway-witness-sheets.txt", "correspondence")
            log = ext.request_log(ledger, res["run_id"])
            r.note(f"Forced timeout: run {res['run']['status']} ({res['run']['failure_reason']}), {len(log)} provider attempts")
            r.check("Run is FAILED with reason 'model timeout' after one retry",
                    res["run"]["status"] == "FAILED" and res["run"]["failure_reason"] == "model timeout" and len(log) == 2)
            r.check("Zero candidates created, existing items unchanged", counts(ledger)["item"] == before)
            ledger.providers.register("local-rules", _Malformed())
            res2 = submit(ledger, a["P"], "M-1002", "eval/E03-gulfway-incident-report-response.txt", "correspondence")
            r.note(f"Malformed output: run {res2['run']['status']} ({res2['run']['failure_reason']})")
            r.check("Output that fails validation fails the run with a named reason and creates nothing",
                    res2["run"]["status"] == "FAILED" and "schema" in res2["run"]["failure_reason"]
                    and not items_of_run(ledger, res2["run_id"]))
        finally:
            ledger.providers.register("local-rules", real)
        dup = submit(ledger, a["P"], "M-1002", "eval/H02-gulfway-witness-sheets.txt", "correspondence")
        r.check("Resubmitting the same file creates no second document or run",
                dup["duplicate"] and dup["document_id"] == res["document_id"] and dup["run_id"] == res["run_id"])
        new_run = intake.retry_run(ledger, a["P"], res["run_id"])
        out = ext.process_run(ledger, new_run)
        r.note(f"Retry started new run {new_run}: {out['status']}")
        r.check("Retry starts a new run on the stored document", new_run != res["run_id"] and out["status"] == "EXTRACTED")
        blank = submit(ledger, a["P"], "M-1002", "demo/S8-blank-scan.pdf", "other")
        r.note(f"Blank scan: run {blank['run']['status']} ({blank['run']['failure_reason']})")
        r.check("An unreadable scan fails before any model call", blank["run"]["status"] == "FAILED"
                and blank["run"]["failure_reason"] == "unreadable" and not ext.request_log(ledger, blank["run_id"]))
        manual = wfc.register_item(ledger, a["P"], "M-1002", {
            "trigger_type": "missing", "subject": "Illegible scan from clinic: request a clean copy",
            "counterparty": "Seaside Urgent Care (synthetic)", "src_document_id": blank["document_id"]})
        r.check("Manual registration works with the failed document as source",
                manual["src_document_id"] == blank["document_id"] and manual["state"] == "UNASSIGNED")
    return r


ALL = (s1, s2, s3, s4, s5, s6, s7, s8)


def run_all(ledger: Ledger) -> list[Run]:
    return [fn(ledger) for fn in ALL]


def render_markdown(runs: list[Run]) -> str:
    out = ["# Evidence E-02: Scenario run log (S1 to S8)", "",
           "Generated by `ledger scenarios`. Each scenario runs in order on one freshly seeded ledger with the "
           "local-rules release approved. Counts are database row counts before and after the scenario.", ""]
    total = sum(len(r.checks) for r in runs)
    passed = sum(ok for r in runs for _, ok in r.checks)
    out += [f"**Result: {passed} of {total} checks passed across {len(runs)} scenarios.**", ""]
    for r in runs:
        out += [f"## {r.scenario}. {r.title}: {'PASS' if r.passed else 'FAIL'}", "", "Log:", ""]
        out += [f"- {line}" for line in r.log] + ["", "| Check | Result |", "|---|---|"]
        out += [f"| {d} | {'pass' if ok else 'FAIL'} |" for d, ok in r.checks]
        delta = {t: r.after[t] - r.before[t] for t in TABLES}
        out += ["", "| Table | Before | After | Change |", "|---|---:|---:|---:|"]
        out += [f"| {t} | {r.before[t]} | {r.after[t]} | {delta[t]:+d} |" for t in TABLES] + [""]
    return "\n".join(out)


def to_json(runs: list[Run]) -> str:
    return json.dumps([{"scenario": r.scenario, "title": r.title, "passed": r.passed, "checks": r.checks,
                        "log": r.log, "before": r.before, "after": r.after} for r in runs], indent=2)
