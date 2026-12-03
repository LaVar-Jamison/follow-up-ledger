# Requirements traceability: requirement -> code -> tests -> evidence -> status

Status values: **Met** (implemented and the planned evidence was produced), **Partial** (implemented, but part of
the planned evidence could not be produced in a course prototype), **Design only** (not demonstrable here).

| Req | Implemented in | Tests | Evidence | Status |
|---|---|---|---|---|
| FR-01 register item bound to one matter with source | `wfc.register_item`, `item` constraints | `test_g1_people_cannot_*`, `test_json_api_contract` | E-01, E-02 | Met |
| FR-02 candidates from a document, each with passage, labeled candidate | `ext`, `chk.grounded`, `wfc.create_candidates` | `test_g1_*`, `test_scenario[S1]` | E-02, E-03 | Met |
| FR-03 one provenance label everywhere | `item.provenance_label`, templates `_m.label`, `exp` | `test_export_counts_match_view_*`, `test_no_consequential_change_*` | E-04, E-09, screenshots | Met |
| FR-04 OPEN needs owner, due date and basis; else UNASSIGNED | `wfc._ownership`, DB CHECK | `test_g3_*` | E-01 | Met |
| FR-05 duplicate proposal, never auto-merge | `chk.find_duplicates`, `wfc._do_merge/_do_keep_both` | `test_scenario[S2]`, `test_g7_*` | E-02 S2 | Met |
| FR-06 conflict keeps both values until a person resolves | `chk.check` (R8), `wfc._do_resolve_conflict`, fact trigger | `test_scenario[S1]`, `test_g8_*` | E-02 S1 | Met |
| FR-07 confirm, correct, reject with trail | `wfc._do_confirm/_do_correct/_do_reject` | `test_g2_*` | E-01, E-04 | Met |
| FR-08 escalation routing, attorney-only exit | `chk.escalation_match`, `wfc` G4/G5 | `test_g4_*`, `test_g5_*`, `test_scenario[S3]` | E-02 S3, E-04 | Met |
| FR-09 five-question matter view with source links | `que.matter_state`, `matter.html` | `test_paralegal_path_through_pages` | screenshot 02, layout check | Partial: timed test with three testers not run (E-08) |
| FR-10 due-soon and overdue, owner kept | `dlm` | `test_scenario[S4]`, `test_due_status_boundaries` | E-02 S4 | Met |
| FR-11 supersession flags re-review | `chk` R9, `wfc.create_candidates`, `_do_clear_rereview` | `test_scenario[S7]` | E-02 S7 | Met |
| FR-12 close needs resolution type, evidence, closer | `wfc._do_close`, DB CHECK | `test_g6_*` | E-01 | Met |
| FR-13 wrong-matter hold | `chk` R6, `wfc._hold_check`, `_do_reassign_matter` | `test_scenario[S5]`, `test_g9_*` | E-02 S5 | Met |
| FR-14 review-status summary, candidates separate, reconciled | `exp.build` | `test_export_*`, `test_mismatch_produces_no_file_*` | E-09 | Met |
| FR-15 per-matter access, views logged | `acc.require`, `acc.log_view`, `que` filters | `test_access.py`, `test_unauthorized_matter_returns_403_*` | E-05 | Met |
| FR-16 queryable audit log | `aud` | `test_audit.py` | E-04 | Met |
| FR-17 no outbound messaging | absence; dependency list | `test_scope.py` | E-12 | Met |
| FR-18 processing status, named failures, retry, manual path | `intake.retry_run`, `ext.process_run`, `run.html` | `test_scenario[S8]`, `test_extraction.py` | E-02 S8, screenshot 10 | Met |
| NFR-01 view <= 3 s p95 at 200 items; filter <= 1 s | indexed queries, `que` | `test_performance.py` | E-07 | Met (in-process timing; no office network) |
| NFR-02 generation <= 90 s, background | `BackgroundTasks`, model call outside the lock | `test_generation_time_per_document` | E-07 | Partial: met for local-rules; hosted-model timing untested |
| NFR-03 every item shows a source; one-action open | `src_*` columns, `_m.src`, `source.html` | `test_paralegal_path_through_pages` | screenshot 07 | Met |
| NFR-04 one lifecycle state; no candidate shown as confirmed | DB CHECK, `que`, `exp` sections | `test_export_counts_match_view_*` | E-09 | Met |
| NFR-05 privacy, synthetic data only | `acc`, `seed.require_manifest` | `test_access.py`, `test_manifest_*` | E-05, E-11 | Met |
| NFR-06 security | `acc` (PBKDF2, sessions), CSRF, headers, append-only audit, minimal payload | `test_web.py`, `test_anthropic_adapter_*` | E-06, E-12 | Partial: identity provider and encryption at rest are design only |
| NFR-07 one-screen layout, answers in 30 s | `matter.html`, CSS grid | walkthrough layout check | screenshot 02; E-08 protocol | Partial: layout verified at 1366x768; tester timing not run |
| NFR-08 no consequential change by the system | G10, role table | `test_g10_*`, `test_no_consequential_change_*` | E-04 | Met |
| NFR-09 no liability/value/advice features, no free-text summary | fixed-code `exp`, prompt | `test_scope.py` | E-12 | Met |
| NFR-10 bounded AI capability, version on every candidate | `ext`, `providers/base.ExtractionRequest.payload` | `test_request_log_payload_*` | E-06 | Met |
| NFR-11 evaluation thresholds | `evaluation.py`, `cfg.meets_thresholds` | `test_scenario[S6]` | E-03 | Met for local-rules (see E-03 limit) |
| NFR-12 change control | `cfg.set_value` retires release, `approve_release` | `test_scenario[S6]`, `test_stale_release_*` | E-10 | Met |
| NFR-13 operational due dates only | `due_kind` CHECK, `_ownership`, notice | `test_g3_legal_deadline_type_refused` | screenshots | Met |
| NFR-14 availability and restore | SQLite backup | `test_backup_and_restore_drill_*` | E-01 | Partial: restore drill only; uptime is design only |
| NFR-15 settings without code changes, logged | `cfg`, admin console | `test_all_four_settings_configurable` | E-10 | Met |
| NFR-16 all-or-nothing runs, idempotent resubmission | `ext` R11, `intake` hash | `test_write_error_leaves_zero_partial_effect`, `test_idempotent_resubmission` | E-02 S8 | Met |

## Controls

| Control | Where |
|---|---|
| CT-01 per-matter authorization on every read path | `acc.require` in `que`, `doc`, `exp`, `wfc`, `intake`, every route |
| CT-02 minimal model payload | `ExtractionRequest.payload`, `AnthropicProvider.body` |
| CT-03 synthetic-data manifest | `seed.require_manifest` (seed, evaluation, `ledger serve`) |
| CT-04 role permissions in WFC and CFG | `wfc.ROLE_PERMISSIONS`, `cfg` administrator checks |
| CT-05 append-only audit, gap-free sequence | triggers in `db.py`, `aud.verify_sequence` |
| CT-06 source required; verbatim grounding | `item` CHECK, `chk.grounded` |
| CT-07 immutable, hashed documents | `doc_content_immutable` trigger |
| CT-08 state, label and source shown together | `_m.html` macros used by every list |
| CT-09 atomic runs, idempotent submission, stale-edit check | `ext` R11, `intake`, `wfc._apply` |
| CT-10 export reconciliation | `exp._independent_counts` |
| CT-11 named failure states | `ext.process_run` |
| CT-12 release gate | `cfg.approve_release`, `cfg.active_release` |
| CT-13 structured output only | `ext.Candidate` (extra fields ignored), `parse_output` |
| CT-14 system-actor allow-list with tests | `wfc._require_person`, `test_g10_*` |
| CT-15 attorney-only decision | G4/G5 |
| CT-16 no outbound channel | `test_scope.py` |
| CT-17 operational due dates with notice | `due_kind` CHECK, `dlm.NOTICE` |
