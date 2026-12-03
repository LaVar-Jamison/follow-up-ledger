# Evidence E-13: AI development log

Generative AI (Claude, Anthropic, in an agentic coding session) was used to implement this prototype from the
Assignment 1 and Assignment 2 Solution Design Reports. This log records what was generated, what was changed or
rejected, and how each piece was verified. The commit history shows the same increments.

## What was generated with AI assistance

| Area | Generated | How it was verified |
|---|---|---|
| Synthetic data (`scripts/make_synthetic_data.py`) | 5 matters, 5 users, intake facts, 9 existing items, 22 labeled documents (14 dev, 8 holdout, 1 OCR scan), blank scan | Every label was checked against its document when the evaluation first ran; the two items the extractor misses were kept as honest misses rather than edited away. Manifest hashes guard the set. |
| Schema and controls (`db.py`) | Tables, CHECK constraints, append-only triggers | Tests that attempt forbidden UPDATE/DELETE and an OPEN item without an owner (`test_audit.py`, `test_g3_database_*`). |
| Workflow Controller (`wfc.py`) | State machine, guards G1-G11, role table | 45 guard tests with accepted and refused cases; all 13 actions attempted as the system actor. |
| Checking rules (`chk.py`) | R5-R10 | Scenario tests S1, S2, S3, S5, S7; evaluation harness; regression test for passage location. |
| Extraction (`ext.py`, `providers/`) | Schema, retry, failure states, three providers, prompt | Forced timeout, malformed output, write failure, unreadable scan; HTTP request capture for the hosted adapter. |
| Workbench (`web/`) | Routes, templates, CSS, CSRF, headers | `test_web.py`; full browser walkthrough with 18 screenshots reviewed by eye. |
| Tests, scripts, documentation | Test suites, evidence generator, README and docs | Tests run green; evidence regenerated from code; numbers in docs copied from generated evidence files. |

## Defects found by verification and corrected

Seven defects in the product were found by verification and fixed. The same seven are listed in Section 5.2 of the
Solution Design Report.

| # | Defect | Found by | Correction |
|---|---|---|---|
| 1 | Refusing a below-threshold release also rolled back the audit event recording the refusal | Scenario S6 check "change record is audited" failed | Refusal written in its own transaction before raising (CH-16) |
| 2 | Failed sign-ins were not logged, for the same reason | `test_bad_password_refused_and_logged` failed | Same fix; every `aud.append` followed by `raise` was then checked |
| 3 | A one-line passage was reported as spanning lines 3-10 | Reviewing screenshot 05 | Line locator searches the smallest window first; regression test added |
| 4 | Item source links showed the document id instead of the file name | Reviewing screenshot 05 | `item_detail` returns the file name |
| 5 | Python 3.12-only syntax (nested quotes in an f-string) would break the declared Python 3.11 support | Code review | Rewritten |
| 6 | Page styles written inline were silently blocked by the Content-Security-Policy | Reviewing the demo video | Styles moved to the stylesheet; `test_templates_have_no_inline_style_attributes` added |
| 7 | A refused release approval was shown in a green success banner | Reviewing the demo video | Shown as a red error instead |

One further problem was in a test, not the product: a guard test submitted a document to a matter the paralegal is
not authorized for. Access control behaved correctly; the test was corrected to use the authorized paralegal.

## Generated suggestions that were rejected or revised

- **Letting the model propose conflicts and duplicates** (as in the Assignment 2 schema): revised. The model sees one
  document, so only CHK, which reads the ledger, can find them (CH-9).
- **Storing an "overdue" status on the item**: rejected. Computing it at read time keeps the Deadline Monitor unable
  to change an item (CH-20).
- **Exact-match duplicate rule**: revised to token overlap after it failed to match an extracted subject to a
  hand-entered one in the evaluation set (CH-13). The threshold (0.5) was not tuned per document.
- **Seeding an approved release automatically inside the seed loader**: rejected. The seed loads data only. The
  `ledger demo` convenience command creates and approves the release under the administrator account so the demo
  starts ready; in a real deployment the administrator approves it in the console, and the evidence (E-10) shows the
  approval with actor and time.
- **Closing a conflict as "withdrawn"**: rejected; would resolve a conflict silently (CH-15).

## Deviations from the Assignment 2 working rules

- *"Tests for P1 behavior are written before the code they test."* Not followed strictly. The Workflow Controller and
  checking rules were generated first and the guard and scenario tests immediately after, in the same session.
  The tests did catch real defects (1, 2 above), but this is weaker than test-first because generated code and
  generated tests can share a misunderstanding. Mitigation: tests assert against the Assignment 2 requirement and
  guard text, not against the implementation's own messages, and refused paths are tested as well as accepted ones.
- *"Evaluation labels are verified by hand."* The labels were written alongside the documents and checked during the
  first evaluation run. An independent labeler was not available.

## Boundaries kept

- No real client, confidential or non-public material was used or generated. No credentials or keys are committed;
  demo passwords are random per run and git-ignored.
- No guard, threshold or test expectation was weakened to make a test pass. The two extraction misses remain in the set.
- The hosted-model adapter was not run against the live API.

## Accountability

The author is responsible for the submitted prototype, its evidence and its claims, including every item above.
