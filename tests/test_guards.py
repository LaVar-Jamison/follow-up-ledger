"""E-01 Guard test report: one accepted and at least one refused case for every guard G1-G11,
plus every action attempted as the system actor (CT-14)."""
from __future__ import annotations

import sqlite3

import pytest

from conftest import act, candidates, seed_item
from followup_ledger import aud, wfc
from followup_ledger.core import SYSTEM
from followup_ledger.errors import Forbidden, GuardViolation, Invalid, StaleVersion


def first_candidate(ledger, who, submit, path="eval/E03-gulfway-incident-report-response.txt", matter="M-1002"):
    res = submit(who["P"], matter, path)
    return candidates(ledger, res["run_id"])[0]


# ---------------------------------------------------------------- G1 create candidate

def test_g1_candidates_carry_label_passage_source_and_versions(ledger, who, submit):
    res = submit(who["P"], "M-1001", "eval/E01-coastal-imaging-visit-summary.txt", "medical_record")
    items = candidates(ledger, res["run_id"])
    assert items, "pipeline should propose candidates"
    for i in items:
        assert i["state"] == "CANDIDATE" and i["provenance_label"] == "extracted"
        assert i["src_passage"] and i["src_document_id"] and i["src_page"]
        assert i["model_version"] and i["prompt_version"] and i["created_by"] == "system"


def test_g1_people_cannot_create_candidates_or_use_extracted_label(ledger, who):
    with pytest.raises(Invalid):
        wfc.register_item(ledger, who["P"], "M-1001", {"trigger_type": "missing", "subject": "x",
                                                       "src_communication": "call", "src_date": "2026-12-01",
                                                       "provenance_label": "extracted"})
    item = wfc.register_item(ledger, who["P"], "M-1001", {"trigger_type": "missing", "subject": "Fresh request",
                                                          "src_communication": "call", "src_date": "2026-12-01"})
    assert item["state"] == "UNASSIGNED"


def test_g1_ungrounded_candidate_is_dropped_and_counted(ledger, who, submit):
    from followup_ledger.providers.base import Provider

    class Invents(Provider):
        name, model_version, endpoint = "local-rules", "local-rules-1.0", "fake"

        def complete(self, request, timeout):
            return ('{"candidates": [{"kind": "item", "trigger_type": "missing", "subject": "Invented",'
                    ' "source": {"page": 1, "passage": "This sentence is not in the document."}}]}')

    ledger.providers.register("local-rules", Invents())
    res = submit(who["P"], "M-1002", "eval/E03-gulfway-incident-report-response.txt")
    assert res["run"]["status"] == "EXTRACTED"
    assert res["run"]["dropped_count"] == 1 and res["run"]["created_count"] == 0


# ------------------------------------------------------------- G2 confirm/correct/reject

def test_g2_paralegal_confirms(ledger, who, submit):
    c = first_candidate(ledger, who, submit)
    assert act(ledger, who["P"], c["item_id"], "confirm")["state"] == "UNASSIGNED"


def test_g2_attorney_and_administrator_cannot_confirm(ledger, who, submit):
    c = first_candidate(ledger, who, submit)
    for actor in (who["A"], who["D"]):
        with pytest.raises(Forbidden):
            act(ledger, actor, c["item_id"], "confirm")


def test_g2_intake_limited_to_intake_stage_items(ledger, who, submit):
    c = first_candidate(ledger, who, submit)
    with pytest.raises(Forbidden):
        act(ledger, who["I"], c["item_id"], "confirm")


def test_g2_correction_keeps_old_value(ledger, who, submit):
    res = submit(who["P"], "M-1002", "eval/E04-seaside-itemized-statement.txt", "bill")
    c = candidates(ledger, res["run_id"])[0]
    out = act(ledger, who["P"], c["item_id"], "correct", subject="Insurer payment overdue")
    trail = wfc.item_detail(ledger, c["item_id"])["trail"]
    last = trail[-1]
    assert out["subject"] == "Insurer payment overdue"
    assert last["actor_id"] == "u-paralegal" and last["before"]["subject"] == c["subject"]
    assert last["after"]["subject"] == "Insurer payment overdue"


def test_g2_reject_requires_reason(ledger, who, submit):
    c = first_candidate(ledger, who, submit)
    with pytest.raises(Invalid):
        act(ledger, who["P"], c["item_id"], "reject")
    assert act(ledger, who["P"], c["item_id"], "reject", reason="Not a follow-up")["state"] == "REJECTED"


def test_g2_confirm_refused_under_wrong_matter_hold_but_reject_allowed(ledger, who, submit):
    res = submit(who["P"], "M-1004", "eval/E09-lakeview-notes-wrong-matter.txt")
    c = candidates(ledger, res["run_id"])[0]
    with pytest.raises(GuardViolation) as e:
        act(ledger, who["P"], c["item_id"], "confirm")
    assert e.value.code == "g2_hold"
    with pytest.raises(GuardViolation):
        act(ledger, who["P"], c["item_id"], "correct", subject="x")
    assert act(ledger, who["P"], c["item_id"], "reject", reason="Belongs to another client")["state"] == "REJECTED"


# --------------------------------------------------------------------- G3 enter OPEN

def test_g3_open_requires_owner_date_and_basis(ledger, who, submit):
    c = first_candidate(ledger, who, submit)
    item = act(ledger, who["P"], c["item_id"], "confirm", owner_id="u-paralegal", due_date="2026-12-20")
    assert item["state"] == "UNASSIGNED"
    with pytest.raises(Invalid):
        act(ledger, who["P"], c["item_id"], "assign", owner_id="u-paralegal", due_date="2026-12-20")
    item = act(ledger, who["D"], c["item_id"], "assign", owner_id="u-paralegal", due_date="2026-12-20",
               due_basis="45 days after request")
    assert item["state"] == "OPEN" and item["due_kind"] == "operational"


def test_g3_legal_deadline_type_refused(ledger, who, submit):
    c = first_candidate(ledger, who, submit)
    with pytest.raises(Invalid):
        act(ledger, who["P"], c["item_id"], "confirm", owner_id="u-paralegal", due_date="2027-01-15",
            due_basis="statute", due_kind="statute_of_limitations")


def test_g3_database_rejects_open_without_owner(ledger):
    item = seed_item(ledger, "Medical records request")
    with pytest.raises(sqlite3.IntegrityError):
        with ledger.tx() as conn:
            conn.execute("UPDATE item SET owner_id=NULL WHERE item_id=?", (item["item_id"],))


def test_g3_owner_must_be_authorized_for_matter(ledger, who, submit):
    c = first_candidate(ledger, who, submit)  # M-1002; Noah has no access
    with pytest.raises(Invalid):
        act(ledger, who["P"], c["item_id"], "confirm", owner_id="u-paralegal2", due_date="2026-12-20", due_basis="x")


# -------------------------------------------------------------- G4 escalate, G5 decide

def escalated(ledger, who, submit):
    res = submit(who["P"], "M-1002", "eval/E05-bayline-settlement-offer.txt", "insurer_letter")
    c = next(i for i in candidates(ledger, res["run_id"]) if "offer" in i["src_passage"].lower())
    return act(ledger, who["P"], c["item_id"], "confirm")


def test_g4_escalation_match_routes_on_confirm(ledger, who, submit):
    assert escalated(ledger, who, submit)["state"] == "ESCALATED"


@pytest.mark.parametrize("action,payload", [("close", {"resolution_type": "item_withdrawn", "evidence_ref": "x"}),
                                            ("unescalate", {}), ("assign", {"owner_id": "u-paralegal"}),
                                            ("correct", {"subject": "x"}), ("flag_escalation", {"reason": "x"})])
def test_g4_staff_cannot_move_escalated_item(ledger, who, submit, action, payload):
    item = escalated(ledger, who, submit)
    with pytest.raises(GuardViolation) as e:
        act(ledger, who["P"], item["item_id"], action, **payload)
    assert e.value.code == "g4"


def test_g4_staff_flag_from_open(ledger, who):
    item = seed_item(ledger, "Store incident report request")
    with pytest.raises(Invalid):
        act(ledger, who["P"], item["item_id"], "flag_escalation")
    assert act(ledger, who["P"], item["item_id"], "flag_escalation", reason="Store disputes liability")["state"] == "ESCALATED"


def test_g4_manual_registration_matching_escalation_list_is_escalated(ledger, who):
    item = wfc.register_item(ledger, who["P"], "M-1002", {"trigger_type": "incomplete",
                                                          "subject": "Respond to settlement demand",
                                                          "src_communication": "Insurer call", "src_date": "2026-12-02"})
    assert item["state"] == "ESCALATED" and item["escalation_match"] == 1


def test_g5_only_attorney_decides_with_text_and_disposition(ledger, who, submit):
    item = escalated(ledger, who, submit)
    with pytest.raises(Forbidden):
        act(ledger, who["P"], item["item_id"], "decide", decision_text="x", disposition="close")
    with pytest.raises(Invalid):
        act(ledger, who["A"], item["item_id"], "decide", disposition="close")
    out = act(ledger, who["A"], item["item_id"], "decide", decision_text="Handled by attorney.", disposition="close")
    assert out["state"] == "CLOSED" and out["closed_by"] == "u-attorney" and out["provenance_label"] == "attorney_conclusion"


def test_g5_return_to_staff_then_assign(ledger, who, submit):
    item = escalated(ledger, who, submit)
    out = act(ledger, who["A"], item["item_id"], "decide", decision_text="Staff may handle.", disposition="return_to_staff")
    assert out["state"] == "DECIDED"
    out = act(ledger, who["P"], item["item_id"], "assign", owner_id="u-paralegal", due_date="2026-12-10", due_basis="b")
    assert out["state"] == "OPEN"


# ------------------------------------------------------------------------ G6 close

def test_g6_close_requirements(ledger, who):
    item = seed_item(ledger, "Store incident report request")
    with pytest.raises(Invalid):
        act(ledger, who["P"], item["item_id"], "close", resolution_type="record_obtained")
    with pytest.raises(Invalid):
        act(ledger, who["P"], item["item_id"], "close", resolution_type="conflict_resolved", evidence_ref="x")
    out = act(ledger, who["P"], item["item_id"], "close", resolution_type="record_obtained", evidence_ref="DOC letter 12/02")
    assert out["state"] == "CLOSED" and out["closed_by"] == "u-paralegal" and out["closed_at"]


def test_g6_unassigned_cannot_close(ledger, who):
    item = seed_item(ledger, "Medical bills")
    with pytest.raises(GuardViolation):
        act(ledger, who["P"], item["item_id"], "close", resolution_type="record_obtained", evidence_ref="x")


# ----------------------------------------------------------------- G7 merge/keep both

def test_g7_keep_both_clears_flag(ledger, who):
    base = {"trigger_type": "missing", "counterparty": "Harbor Orthopedics (synthetic)", "src_communication": "call",
            "src_date": "2026-12-02"}
    dup = wfc.register_item(ledger, who["P"], "M-1001", base | {"subject": "Billing records"})
    assert dup["duplicate_candidate"] == 1
    with pytest.raises(Invalid):
        act(ledger, who["P"], dup["item_id"], "keep_both")
    out = act(ledger, who["P"], dup["item_id"], "keep_both", reason="Different billing period")
    assert out["duplicate_candidate"] == 0


def test_g7_merge_refused_without_duplicate(ledger, who):
    item = seed_item(ledger, "Store incident report request")
    with pytest.raises(GuardViolation):
        act(ledger, who["P"], item["item_id"], "merge", reason="x")


# ------------------------------------------------------------------ G8 resolve conflict

def test_g8_resolve_conflict(ledger, who, submit):
    res = submit(who["N"], "M-1005", "eval/E11-lakeview-first-visit.txt")
    c = next(i for i in candidates(ledger, res["run_id"]) if i["trigger_type"] == "conflicting")
    # Noah is authorized for M-1005; Paige is not.
    with pytest.raises(Forbidden):
        act(ledger, who["P"], c["item_id"], "confirm")
    act(ledger, who["N"], c["item_id"], "confirm", owner_id="u-paralegal2", due_date="2026-12-10", due_basis="b")
    facts = wfc.item_detail(ledger, c["item_id"])["facts"]
    with pytest.raises(Invalid):
        act(ledger, who["N"], c["item_id"], "resolve_conflict", accepted_fact_id=facts[0]["fact_id"])
    act(ledger, who["N"], c["item_id"], "resolve_conflict", accepted_fact_id=facts[0]["fact_id"], basis="Chart note")
    after = {f["fact_id"]: f for f in wfc.item_detail(ledger, c["item_id"])["facts"]}
    assert {f["value"] for f in after.values()} == {f["value"] for f in facts}       # values unchanged
    assert after[facts[0]["fact_id"]]["provenance_label"] == "verified"


# -------------------------------------------------------------------- G9 reassign

def test_g9_reassign_needs_both_matters(ledger, who, submit):
    res = submit(who["P"], "M-1004", "eval/E09-lakeview-notes-wrong-matter.txt")
    c = candidates(ledger, res["run_id"])[0]
    with pytest.raises(Forbidden):
        act(ledger, who["P"], c["item_id"], "reassign_matter", target_matter_id="M-1005")
    out = act(ledger, who["D"], c["item_id"], "reassign_matter", target_matter_id="M-1005")
    assert out["matter_id"] == "M-1005" and out["wrong_matter_hold"] == 0


# ------------------------------------------------------------------- G10 system actor

@pytest.mark.parametrize("action", wfc.ACTIONS)
def test_g10_system_actor_refused_for_every_action(ledger, who, submit, action):
    c = first_candidate(ledger, who, submit)
    with pytest.raises(GuardViolation) as e:
        wfc.act(ledger, SYSTEM, c["item_id"], action, {}, c["version"])
    assert e.value.code == "g10"


def test_g10_system_cannot_register(ledger):
    with pytest.raises(GuardViolation):
        wfc.register_item(ledger, SYSTEM, "M-1001", {})


# ---------------------------------------------------------------- G11 atomic + version

def test_g11_stale_version_refused(ledger, who, submit):
    c = first_candidate(ledger, who, submit)
    act(ledger, who["P"], c["item_id"], "correct", subject="First edit")
    with pytest.raises(StaleVersion):
        wfc.act(ledger, who["P"], c["item_id"], "reject", {"reason": "x"}, c["version"])


def test_g11_failed_audit_append_rolls_back_the_change(ledger, who, submit, monkeypatch):
    c = first_candidate(ledger, who, submit)
    real = aud.append

    def failing(ledger_, actor, event_type, **kw):
        if event_type.startswith("item_"):
            raise RuntimeError("disk full")
        return real(ledger_, actor, event_type, **kw)

    monkeypatch.setattr(aud, "append", failing)
    with pytest.raises(RuntimeError):
        act(ledger, who["P"], c["item_id"], "reject", reason="x")
    monkeypatch.setattr(aud, "append", real)
    with ledger.read() as conn:
        row = conn.execute("SELECT state, version FROM item WHERE item_id=?", (c["item_id"],)).fetchone()
        trail = conn.execute("SELECT COUNT(*) FROM review_action WHERE item_id=? AND action='reject'", (c["item_id"],)).fetchone()[0]
    assert row["state"] == "CANDIDATE" and row["version"] == c["version"] and trail == 0
