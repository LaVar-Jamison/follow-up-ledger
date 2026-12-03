# Architecture: planned design and implemented prototype

This document records how the Assignment 2 solution design was realized in code, and where implementation evidence
changed the design. The full planned design (Sections 6 to 8 of the Assignment 2 Solution Design Report) is the
baseline; this page lists only what a developer needs to map it to the repository.

## Canonical architecture

| Canonical element (guide pipeline) | Component | Module | Implemented as |
|---|---|---|---|
| Case Intake Service (6); API/CLI ingestion (1) | INT Intake Service | `intake.py` | Binds submission to one active, authorized matter; hash; idempotent resubmission; creates the run |
| Document Store (1) | DOC Document Store | `doc.py`, table `source_document` | Original bytes, SHA-256, page text; content immutable by trigger |
| GenAI Extraction Service (1) | EXT Extraction Service | `ext.py`, `providers/` | Only model caller; schema validation; one retry; named failure states |
| Policy Engine (4), borrowed | CHK Checking Service | `chk.py` | Rules R5-R10 as pure functions; writes nothing |
| Workflow Orchestrator (6) | WFC Workflow Controller | `wfc.py` | State machine, guards G1-G11, single writer of item state, no model |
| Case Record + State Store (6); Fact Store (1) | LED Ledger Store | `db.py` (SQLite) | Constraints for one state, one matter, operational due dates, required sources |
| Task + Queue Service (6) | QUE Queues and Views | `que.py` | Read-only queues and the five-question matter view |
| Deadline + SLA Monitor (6) | DLM Deadline Monitor | `dlm.py` | Derives due-soon and overdue at read time from an injectable clock |
| Human Workbench (6); Human Review Workbench (1) | WBX Review Workbench | `web/app.py`, `web/templates/` | Server-rendered pages for staff, attorney and administrator, plus a JSON API |
| Outcome + Audit Record (6) | AUD Audit Log, EXP Summary Export | `aud.py`, `exp.py` | Append-only log with gap check; fixed-code summary with count reconciliation |
| Authorized Reviewer / Decision Maker (1) | People | roles in `acc.py`, guards in `wfc.py` | Attorney (H2), administrator (H3) |
| (added) | ACC Access Control | `acc.py` | Sessions, PBKDF2 passwords, per-matter deny-by-default authorization, access logging |
| (added) | CFG Configuration and Release Gate | `cfg.py`, `evaluation.py` | Four administrator settings; releases evaluated against NFR-11 and approved before use |
| GenAI Report Service (1) | none | none | Left out (NFR-09 forbids generated free-text summaries) |

## Item lifecycle

```mermaid
stateDiagram-v2
  [*] --> CANDIDATE: I-07 createCandidates (system, G1)
  [*] --> UNASSIGNED: I-02 register (staff)
  [*] --> OPEN: I-02 register with owner, date, basis
  [*] --> ESCALATED: I-02 register matching escalation list (CH-12)
  CANDIDATE --> UNASSIGNED: confirm / correct [staff] G2
  CANDIDATE --> OPEN: confirm with owner, date, basis [staff] G2 G3
  CANDIDATE --> ESCALATED: confirm with escalation match G4
  CANDIDATE --> REJECTED: reject with reason [staff] G2
  CANDIDATE --> CLOSED: merge [paralegal] G7
  UNASSIGNED --> OPEN: assign [staff, admin] G3
  UNASSIGNED --> ESCALATED: flag [staff] G4
  OPEN --> ESCALATED: flag [staff] G4
  OPEN --> CLOSED: close [staff] G6, or merge G7
  ESCALATED --> DECIDED: decide return_to_staff [attorney] G5
  ESCALATED --> CLOSED: decide close [attorney] G5
  DECIDED --> OPEN: assign [staff] G3
```

Flags sit beside the state and never replace it: `wrong_matter_hold` (blocks confirm and correct), `duplicate_candidate`
(blocks close until merge or keep-both), `escalation_match`, `needs_rereview` (blocks close until a person clears it).
Due-soon and overdue are derived at read time and never stored.

| Guard | Enforced in | Tests |
|---|---|---|
| G1 create candidate | `wfc.create_candidates`, `chk.grounded` | `test_g1_*` |
| G2 confirm, correct, reject | `wfc._do_confirm/_do_correct/_do_reject`, `_hold_check`, `_check_role` | `test_g2_*` |
| G3 enter OPEN | `wfc._ownership`; DB CHECK on `item` | `test_g3_*` |
| G4 escalate | `wfc.act` (ESCALATED accepts only `decide`), `_do_flag_escalation` | `test_g4_*` |
| G5 decide | `wfc._do_decide`, role table | `test_g5_*` |
| G6 close | `wfc._do_close` | `test_g6_*` |
| G7 merge, keep both | `wfc._do_merge/_do_keep_both` | `test_g7_*` |
| G8 resolve conflict | `wfc._do_resolve_conflict`; DB trigger keeps fact values immutable | `test_g8_*` |
| G9 reassign matter | `wfc._do_reassign_matter` | `test_g9_*` |
| G10 system allow-list | `wfc._require_person` on every action and registration | `test_g10_*` (all 13 actions) |
| G11 atomic + stale check | `Ledger.tx`, `wfc._apply` version check | `test_g11_*` |

## Changes made during implementation (continuing the Assignment 2 change log)

| ID | Change | Rationale (implementation evidence) | Effect |
|---|---|---|---|
| CH-9 | Candidate schema kinds are `item`, `fact`, `supersedes`. The model no longer proposes `conflict` or `duplicate` kinds. | The model sees one document and cannot know what is already on the ledger, so conflicts and duplicates can only be found by CHK against ledger facts and items (extends CH-7). Facts needed their own kind so R8 has something to compare. | `ext.Candidate`, `chk.check`, `prompts/extract-v1.md` |
| CH-10 | G2 allows **reject** while the wrong-matter hold is set; confirm and correct stay blocked. | Assignment 2's G2 refused all three under the hold, which contradicted FR-13 ("until a staff member reassigns or rejects"). Found while writing the S5 test. | `wfc._do_reject`, `test_g2_confirm_refused_under_wrong_matter_hold_but_reject_allowed` |
| CH-11 | Attorney dispositions are `return_to_staff` and `close`. `attorney_action` was dropped. `close` closes the item in the same transaction with resolution type `attorney_decision` and label *attorney conclusion*. | No scenario needed an item that stays in the ledger while the attorney acts outside it, and the extra state had no close path in G6. | `wfc._do_decide`, schema CHECK |
| CH-12 | R10 (escalation) and R7 (duplicates) also run on hand-registered items. A manual item that matches the escalation list lands ESCALATED. | Otherwise a person could bypass attorney routing by typing the item instead of submitting the document. | `wfc.register_item`, `test_g4_manual_registration_*` |
| CH-13 | R7 matches on normalized subject equality **or** token overlap of at least 0.5 (stopwords and trigger words removed), same trigger type and counterparty. | Exact equality almost never fired between an extracted subject and a hand-entered one. Still never across matters, and still only a proposal. | `chk.find_duplicates`, `norm.subject_similarity` |
| CH-14 | Document *content* is immutable (trigger); the matter binding can change only through the audited G9 reassign. | Assignment 2 made documents fully immutable and also required G9 to move them, which conflict. | `db.py` trigger `doc_content_immutable` |
| CH-15 | A conflicting item can be closed only as `conflict_resolved`, after `resolve_conflict` has recorded the accepted fact and basis. | Closing a conflict as "withdrawn" would resolve it silently, which FR-06 forbids. | `cfg.DEFAULTS["resolution_types"]`, `wfc._do_close` |
| CH-16 | Refusal events (failed sign-in, refused release approval, access denied) are written in their own transaction. | Two defects found by the tests: the audit event was rolled back together with the refusal it described. | `acc.login`, `cfg.approve_release` |
| CH-17 | Prototype providers: `local-rules` (deterministic, no network) for the demo and evaluation; `anthropic` adapter built and tested against a mocked transport; `null` as a negative control. | No API key in the build environment, and a deterministic provider makes the evaluation reproducible. The release gate treats all providers the same. | `providers/` |
| CH-18 | Page text (including OCR with Tesseract) is prepared once at submission and stored with the document. | R2 belonged to EXT in the design, but page text stored in DOC must be immutable and identical to what the model saw (CT-07). | `doc.prepare_pages`, `intake.submit_document` |
| CH-19 | A fact's **value** is immutable; its provenance label can change, only by a person's action, with an audit event. | Confirming a conflict relabels both facts *conflicting* and resolving it relabels the accepted fact *verified* (S1), which "never updated in place" did not allow. | `db.py` trigger `fact_value_immutable`, `wfc._relabel_fact` |
| CH-20 | Due-soon and overdue are computed at read time, not stored. | Keeps DLM read-only by construction: it cannot change owner, state or value. | `dlm.due_status` |

## Interfaces

| ID | Implemented as |
|---|---|
| I-01 | `POST /matters/{id}/documents` (form) and `POST /api/matters/{id}/documents` -> `intake.submit_document` |
| I-02 | `POST /matters/{id}/items`, `POST /api/matters/{id}/items` -> `wfc.register_item` |
| I-03 | `doc.get_page`; `GET /documents/{id}/pages/{n}?hl=a-b` |
| I-04 | `ext.process_run` (background task, or inline with `LEDGER_SYNC_EXTRACTION=1`) |
| I-05 | `Provider.complete(ExtractionRequest, timeout)` |
| I-06 | `chk.check(ledger, matter_id, document, candidates, escalation_list)` |
| I-07 | `wfc.create_candidates(ledger, run, document, result, release)` |
| I-08 | `POST /items/{id}/actions` (form), `POST /api/items/{id}/actions` -> `wfc.act` (409 named reason, 403 on role, 422 on missing field) |
| I-09 | `GET /queues/{name}`, `GET /matters/{id}`, `GET /api/matters/{id}/state` -> `que` |
| I-10 | `dlm.scan` |
| I-11 | `GET /matters/{id}/summary?format=csv|html` -> `exp.build` |
| I-12 | `aud.append`, `aud.query`; `GET /audit`, `GET /api/audit` |
| I-13 | `POST /admin/config/{key}`, `POST /admin/releases`, `POST /admin/releases/{id}/approve` -> `cfg` |
| I-14 | `acc.authenticate`, `acc.require` on every route |
