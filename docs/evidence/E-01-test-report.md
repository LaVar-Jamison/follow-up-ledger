# Evidence E-01: Test suite report (guards G1-G11 and all other suites)

Generated 2026-12-03T20:32:51+00:00 by `scripts/run_evidence.py` (Python 3.13.18, Linux). Synthetic data only.

**122 of 122 tests passed** in 27.3 s. Exit code 0.

| Test file | Tests | Passed |
|---|---:|---:|
| `test_access.py` | 13 | 13 |
| `test_audit.py` | 6 | 6 |
| `test_export_and_deadlines.py` | 9 | 9 |
| `test_extraction.py` | 12 | 12 |
| `test_guards.py` | 45 | 45 |
| `test_performance.py` | 2 | 2 |
| `test_release_and_config.py` | 10 | 10 |
| `test_scenarios.py` | 9 | 9 |
| `test_scope.py` | 7 | 7 |
| `test_web.py` | 9 | 9 |

## Guard tests (E-01 proper)

| Test | Result |
|---|---|
| `test_g1_candidates_carry_label_passage_source_and_versions` | pass |
| `test_g1_people_cannot_create_candidates_or_use_extracted_label` | pass |
| `test_g1_ungrounded_candidate_is_dropped_and_counted` | pass |
| `test_g2_paralegal_confirms` | pass |
| `test_g2_attorney_and_administrator_cannot_confirm` | pass |
| `test_g2_intake_limited_to_intake_stage_items` | pass |
| `test_g2_correction_keeps_old_value` | pass |
| `test_g2_reject_requires_reason` | pass |
| `test_g2_confirm_refused_under_wrong_matter_hold_but_reject_allowed` | pass |
| `test_g3_open_requires_owner_date_and_basis` | pass |
| `test_g3_legal_deadline_type_refused` | pass |
| `test_g3_database_rejects_open_without_owner` | pass |
| `test_g3_owner_must_be_authorized_for_matter` | pass |
| `test_g4_escalation_match_routes_on_confirm` | pass |
| `test_g4_staff_cannot_move_escalated_item[close-payload0]` | pass |
| `test_g4_staff_cannot_move_escalated_item[unescalate-payload1]` | pass |
| `test_g4_staff_cannot_move_escalated_item[assign-payload2]` | pass |
| `test_g4_staff_cannot_move_escalated_item[correct-payload3]` | pass |
| `test_g4_staff_cannot_move_escalated_item[flag_escalation-payload4]` | pass |
| `test_g4_staff_flag_from_open` | pass |
| `test_g4_manual_registration_matching_escalation_list_is_escalated` | pass |
| `test_g5_only_attorney_decides_with_text_and_disposition` | pass |
| `test_g5_return_to_staff_then_assign` | pass |
| `test_g6_close_requirements` | pass |
| `test_g6_unassigned_cannot_close` | pass |
| `test_g7_keep_both_clears_flag` | pass |
| `test_g7_merge_refused_without_duplicate` | pass |
| `test_g8_resolve_conflict` | pass |
| `test_g9_reassign_needs_both_matters` | pass |
| `test_g10_system_actor_refused_for_every_action[confirm]` | pass |
| `test_g10_system_actor_refused_for_every_action[correct]` | pass |
| `test_g10_system_actor_refused_for_every_action[reject]` | pass |
| `test_g10_system_actor_refused_for_every_action[assign]` | pass |
| `test_g10_system_actor_refused_for_every_action[flag_escalation]` | pass |
| `test_g10_system_actor_refused_for_every_action[unescalate]` | pass |
| `test_g10_system_actor_refused_for_every_action[merge]` | pass |
| `test_g10_system_actor_refused_for_every_action[keep_both]` | pass |
| `test_g10_system_actor_refused_for_every_action[resolve_conflict]` | pass |
| `test_g10_system_actor_refused_for_every_action[decide]` | pass |
| `test_g10_system_actor_refused_for_every_action[close]` | pass |
| `test_g10_system_actor_refused_for_every_action[reassign_matter]` | pass |
| `test_g10_system_actor_refused_for_every_action[clear_rereview]` | pass |
| `test_g10_system_cannot_register` | pass |
| `test_g11_stale_version_refused` | pass |
| `test_g11_failed_audit_append_rolls_back_the_change` | pass |
