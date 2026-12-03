# Evidence E-04: Audit reconstruction

Generated 2026-12-03T20:32:53+00:00 by `scripts/run_evidence.py` (Python 3.13.18, Linux). Synthetic data only.

After scenarios S1-S8: 105 audit events, sequence gaps: none, events without actor or time: 0.

- Consequential changes attributed to the system actor (anything other than creating a candidate or setting a flag): **0**
- Escalated items that left the attorney queue without an attorney decision: **0**

## Ten sampled items, full ordered history

### IT-05025dce28: Conflicting first_visit_date@coastal-imaging-center: 2026-03-14 (this document) vs 2026-03-11 (on record) (now CLOSED)

| # | When | Actor | Event | Change |
|---:|---|---|---|---|
| 30 | 2026-12-03T20:32:52 | system:system | candidate_created | state=CANDIDATE |
| 32 | 2026-12-03T20:32:52 | person:u-paralegal | item_confirm | due_basis: None -> 5 business days after conflict confirmed on 2026-12-03, due_date: None -> 2026-12-10, due_kind: None -> operational, owner_id: None -> u-para |
| 36 | 2026-12-03T20:32:52 | person:u-paralegal | item_resolve_conflict | accepted_fact_id: None -> FA-4302eca758, resolution_basis: None -> Provider scheduling record confirms 2026-03-14; intake date was the client's estimate |
| 37 | 2026-12-03T20:32:52 | person:u-paralegal | item_close | closed_at: None -> 2026-12-03T20:32:52.550369+00:00, closed_by: None -> u-paralegal, evidence_ref: None -> document:DOC-e8856f9d24, resolution_type: None -> con |

### IT-26d57338fd: Emergency department records listed in your demand package (now OPEN)

| # | When | Actor | Event | Change |
|---:|---|---|---|---|
| 45 | 2026-12-03T20:32:52 | system:system | candidate_created | state=CANDIDATE |
| 50 | 2026-12-03T20:32:52 | person:u-paralegal | item_confirm | state: CANDIDATE -> ESCALATED |
| 51 | 2026-12-03T20:32:52 | person:u-paralegal | escalation_routed | condition=R10 match on term 'demand' |
| 52 | 2026-12-03T20:32:52 | person:u-attorney | item_decide | provenance_label: extracted -> attorney_conclusion, state: ESCALATED -> DECIDED |
| 53 | 2026-12-03T20:32:52 | person:u-paralegal | item_assign | due_basis: None -> Insurer asked for the records; 14 days from 2026-12-03, due_date: None -> 2026-12-17, due_kind: None -> operational, owner_id: None -> u-para |

### IT-2f33acd736: Neurology consult note (now OPEN)

| # | When | Actor | Event | Change |
|---:|---|---|---|---|
| 54 | 2026-12-03T20:32:52 | person:u-paralegal | item_registered | state=OPEN |

### IT-5c696f4a39: Illegible scan from clinic: request a clean copy (now UNASSIGNED)

| # | When | Actor | Event | Change |
|---:|---|---|---|---|
| 105 | 2026-12-03T20:32:53 | person:u-paralegal | item_registered | state=UNASSIGNED |

### IT-7def6efafd: Payment from the patient's health insurer (now CANDIDATE)

| # | When | Actor | Event | Change |
|---:|---|---|---|---|
| 77 | 2026-12-03T20:32:53 | system:system | candidate_created | state=CANDIDATE |

### IT-8f2d3ba74d: Radiologist's final signed report (now CANDIDATE)

| # | When | Actor | Event | Change |
|---:|---|---|---|---|
| 29 | 2026-12-03T20:32:52 | system:system | candidate_created | state=CANDIDATE |

### IT-901bee77d2: Witness contact sheets were requested from the store manager on 2026-11-24; no reply has come back yet (now CANDIDATE)

| # | When | Actor | Event | Change |
|---:|---|---|---|---|
| 100 | 2026-12-03T20:32:53 | system:system | candidate_created | state=CANDIDATE |

### IT-92376750c5: Notes for September (now CANDIDATE)

| # | When | Actor | Event | Change |
|---:|---|---|---|---|
| 59 | 2026-12-03T20:32:52 | system:system | candidate_created | state=CANDIDATE |
| 63 | 2026-12-03T20:32:52 | person:u-admin | item_reassign_matter | matter_id: M-1004 -> M-1005, wrong_matter_hold: 1 -> 0 |

### IT-b8b46d4aa9: Please respond to this offer by 2026-12-10 (now CLOSED)

| # | When | Actor | Event | Change |
|---:|---|---|---|---|
| 44 | 2026-12-03T20:32:52 | system:system | candidate_created | state=CANDIDATE |
| 47 | 2026-12-03T20:32:52 | person:u-paralegal | item_confirm | state: CANDIDATE -> ESCALATED |
| 48 | 2026-12-03T20:32:52 | person:u-paralegal | escalation_routed | condition=R10 match on term 'offer' |
| 49 | 2026-12-03T20:32:52 | person:u-attorney | item_decide | closed_at: None -> 2026-12-03T20:32:52.554178+00:00, closed_by: None -> u-attorney, evidence_ref: None -> decision:ESC-dc1034f152, provenance_label: extracted - |

### IT-bd2b1d5f1a: Medical records request (now OPEN)

| # | When | Actor | Event | Change |
|---:|---|---|---|---|
| 38 | 2026-12-03T20:32:52 | person:u-paralegal | item_registered | state=OPEN |

