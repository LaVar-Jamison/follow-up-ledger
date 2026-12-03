# What the prototype demonstrates, what it does not, and what comes next

## Demonstrated (with evidence)

- The full end-to-end workflow on synthetic data: submit a document, store it, extract candidates, check them,
  review them, assign, escalate, decide, resolve, close, export, and reconstruct the history (E-02, screenshots).
- Every guard G1-G11, including the refusals, and every action attempted as the system actor (E-01).
- Human authority: zero consequential changes by the system; zero escalated items closed without an attorney decision (E-04).
- Per-matter access on every path, with logged views and denials (E-05).
- A release gate that refuses a below-threshold release and stops extraction after a rule change until a new
  release is evaluated and approved (E-10).
- Named, visible failures with zero partial effect: timeout, malformed output, unreadable scan, write error (E-02 S8, E-01).

## Not demonstrated, and why

| Limitation | Effect on claims | What would close it |
|---|---|---|
| No discovery session with a real paralegal, attorney or administrator; no baseline numbers | The problem and the five questions rest on the instructor scenario. The success measures (time to answer, places consulted) are unmeasured. | Run the discovery session in Assignment 2 Section 2.1; record a baseline before any trial. |
| Extraction quality on real documents is unknown | E-03 shows the pipeline and gates work. The rule-based provider and the labeled documents were written in the same AI-assisted session, so its perfect precision is not evidence of generalization. | Evaluate the `anthropic` provider (or any other) on a larger labeled set written by someone else; add real-format scans. |
| Hosted-model path untested live | Adapter correctness is shown only against a mocked transport (E-06); NFR-02 timing with a hosted model is unknown. | Run `ledger evaluate --provider anthropic` with an approved key and synthetic data. |
| Usability timing (NFR-07, FR-09) not run | Only the one-screen layout at 1366x768 is verified. | Run the E-08 protocol with three classmates. |
| Production security | Local accounts stand in for the office identity provider; no TLS termination or encryption at rest in the prototype. | Put the app behind the office IdP (ACC is the only module to change) and HTTPS; encrypt the database volume. |
| Availability (NFR-14) | Only a backup-and-restore drill of the database file is shown. | Deploy with monitoring for a trial month. |
| Single process, single SQLite file, one lock | Fine for one office's prototype load (E-07), not for concurrent heavy use. | Move LED to a server database; run EXT as a worker queue. |
| Duplicate detection is token overlap | Paraphrased duplicates with different words are missed; never across matters. | Add a reviewed similarity model behind the same CHK interface and evaluation. |
| After a G9 reassign, R7/R8 are not re-run against the target matter | A moved candidate may miss a duplicate or conflict on its new matter until a person reviews it. | Re-run CHK for moved candidates inside the reassign transaction. |
| OCR depends on Tesseract being installed | Without it, scans fail as "unreadable" and use the manual path. | Bundle OCR in the deployment image. |

## Out of scope by design

Legal analysis, strategy and advice; liability, validity, valuation and negotiation; client contact of any kind;
drafting or sending messages; replacing the case-management system; statutes of limitation and court deadlines.

## Next steps

1. Hold the discovery session and record baseline measurements (Assignment 2 Section 2.1).
2. Build a larger, independently labeled evaluation set; evaluate a hosted model through the existing gate.
3. Run the E-08 usability protocol and adjust the matter view.
4. Connect ACC to an identity provider and deploy behind HTTPS for a supervised trial on authorized data only.
