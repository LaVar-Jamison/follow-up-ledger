# Follow-Up Ledger

**A sourced follow-up register for a personal-injury law office. AI proposes; a named person decides.**

[![CI](https://github.com/LaVar-Jamison/follow-up-ledger/actions/workflows/ci.yml/badge.svg)](https://github.com/LaVar-Jamison/follow-up-ledger/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Data: synthetic only](https://img.shields.io/badge/data-synthetic%20only-orange)

Follow-Up Ledger is the Final Project prototype for CEN 4010 (Principles of Software Engineering, Florida Atlantic
University). It implements the first capability designed in Assignments 1 and 2: registering, sourcing, owning,
reviewing and escalating follow-up items on active matters, with AI-assisted extraction of *candidate* items from
arriving documents.

> **Synthetic data only.** Every matter, person, provider and document in this repository is invented. Do not load
> real client, confidential or non-public material. The app refuses to start if the synthetic-data manifest does not match.

---

## Contents

- [The problem](#the-problem) · [What the prototype does](#what-the-prototype-does) · [Architecture](#architecture)
- [Quick start](#quick-start) · [Live demonstration](#live-demonstration) · [Demonstration path](#demonstration-path) · [Configuration](#configuration)
- [Testing and evidence](#testing-and-evidence) · [Using a hosted model](#using-a-hosted-model)
- [Repository layout](#repository-layout) · [Known limitations](#known-limitations) · [AI assistance](#ai-assistance)

## The problem

In a personal-injury office, follow-up work on an active matter (a record that has not arrived, a request with an
unknown outcome, a passed due date, two records that disagree) cannot be acted on until someone rebuilds the state of
the matter from the case system, email, folders, calendars, portals and personal notes. That reconstruction is repeated
for every item and then thrown away, and ownership is inferred rather than declared.

Staff need to answer **five questions** about any active matter without rebuilding it:

1. What is missing or uncertain?
2. Who owns the next action?
3. When is it due?
4. What evidence supports each status?
5. What awaits staff or attorney review?

## What the prototype does

| Capability | How it is realized | Requirements |
|---|---|---|
| Stores follow-up state instead of rebuilding it | One item per follow-up, bound to exactly one matter, with a source reference, provenance label and trail | FR-01, FR-03, NFR-03 |
| AI proposes candidates from an arriving document | Provider returns schema-checked JSON; every candidate must quote a passage found verbatim in the stored document | FR-02, NFR-10, NFR-11 |
| Deterministic checks around the model | Wrong-matter, duplicate, conflict, supersession and escalation rules are ordinary tested code | FR-05, FR-06, FR-08, FR-11, FR-13 |
| People decide | Only a named person confirms, corrects, rejects, merges, resolves or closes; the system actor can only create candidates and set flags | FR-07, NFR-08 |
| Attorney authority | Escalated items leave the attorney queue only through a recorded attorney decision | FR-08 |
| Declared ownership and due dates | An item is OPEN only with an owner, an operational due date and a recorded basis; otherwise UNASSIGNED | FR-04, FR-10, NFR-13 |
| Uncertainty stays visible | Conflicts keep both values and both sources until a person records which is accepted and why | FR-06 |
| Controlled AI changes | An extraction release (provider, model, prompt, rules) runs only after it passes the evaluation set and an administrator approves it | NFR-11, NFR-12 |
| Bounded access and full history | Deny-by-default per-matter access, every view logged, append-only audit log | FR-15, FR-16 |
| Carry-over to the case system | Fixed-code review-status summary (CSV or HTML) whose counts are reconciled before release | FR-14 |

The ledger never sends messages, never states liability, validity or value, never writes free-text matter summaries
and does not track statutes of limitation or court deadlines.

## Architecture

The design follows the **Case and Workflow Intelligence** agentic pipeline (course Guide to Canonical Architectures,
pipeline 6), with the ingestion and extraction front end of the **Document Intelligence** pipeline (pipeline 1).
Thirteen components run as separate modules in one process, so each boundary is testable:

```mermaid
flowchart LR
  subgraph People
    P[Paralegal / intake<br/>H1 reviews every candidate]
    A[Attorney<br/>H2 decides escalated items]
    D[Office administrator<br/>H3 approves config and releases]
  end
  P & A & D --> WBX[WBX Review Workbench<br/>web/app.py]
  WBX --> ACC{{ACC Access Control<br/>acc.py - every request}}
  ACC --> INT[INT Intake<br/>intake.py]
  ACC --> QUE[QUE Queues and Views<br/>que.py - read only]
  ACC --> WFC[WFC Workflow Controller<br/>wfc.py - only writer of item state]
  ACC --> EXP[EXP Summary Export<br/>exp.py]
  ACC --> CFG[CFG Config + Release Gate<br/>cfg.py]
  INT --> DOC[(DOC Document Store<br/>immutable, hashed)]
  INT --> EXT[EXT Extraction<br/>ext.py - only model caller]
  EXT -- page text, opaque ref --> LLM[[Model provider<br/>local-rules / anthropic]]
  EXT --> CHK[CHK Checking rules R5-R10<br/>chk.py - deterministic]
  CHK --> WFC
  CFG -. gate .-> EXT
  WFC --> LED[(LED Ledger Store<br/>SQLite)]
  DLM[DLM Deadline Monitor<br/>dlm.py] --> QUE
  LED --> QUE & EXP & DLM
  WFC & INT & CFG & ACC --> AUD[(AUD Audit Log<br/>append-only)]
```

Five design principles carry the non-functional requirements:

1. **One writer of item state.** Only `wfc.py` changes an item; guards G1-G11 are enforced and tested in one place.
2. **The model is quarantined.** Only `ext.py` calls a provider. Output is structured, schema-validated and can only
   become `CANDIDATE` items through CHK and WFC.
3. **Deterministic gates around the model.** Grounding, wrong-matter, duplicate, conflict and escalation checks are code with unit tests.
4. **Sources and history are append-only.** Documents, review actions and audit events reject UPDATE and DELETE at the database level.
5. **One door in.** Every request passes `acc.py`; denial is the default and returns no item data.

The item lifecycle (states, guards, roles) is in [docs/architecture.md](docs/architecture.md), and every requirement
is traced to code, tests and evidence in [docs/traceability.md](docs/traceability.md).

## Quick start

**Prerequisites:** Python 3.11 or newer, `git`. Optional: Tesseract OCR (for image-only scans; without it, scans
fail with the named reason "unreadable" and the manual path still works). Tested on Linux with Python 3.13.

```bash
git clone https://github.com/LaVar-Jamison/follow-up-ledger.git
cd follow-up-ledger
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

ledger demo --today 2026-12-03        # fresh database, seed data, evaluated and approved release
ledger serve --today 2026-12-03       # http://127.0.0.1:8000
```

`ledger demo` prints a sign-in for each role and saves them to `var/demo_credentials.txt` (git-ignored). Passwords
are random per run; pass `--password <value>` to use one password for every demo account. `--today` pins the
calendar date so the seeded due-soon and overdue items behave as in the evidence; omit it to use the real date.

Or with `make`: `make install`, `make demo`, `make serve`, `make test`, `make evidence`.

| User ID | Role | Matters |
|---|---|---|
| `u-paralegal` | Paralegal (Paige Lowell) | M-1001 to M-1004 |
| `u-paralegal2` | Paralegal (Noah Reyes) | M-1001, M-1005 only (used for access tests) |
| `u-intake` | Intake specialist (Ian Mercer) | all five |
| `u-attorney` | Attorney (Avery Stone) | all five |
| `u-admin` | Office administrator (Odessa Grant) | all five |

## Live demonstration

**Recorded demonstration (2 min 35 s, captioned):** [docs/demo/follow-up-ledger-demo.mp4](docs/demo/follow-up-ledger-demo.mp4).
It drives the real application in a browser through the normal path (a document arrives, a conflict is
confirmed, resolved and closed) and five exception paths (close refused, wrong-matter hold, unreadable scan,
escalation to the attorney, release refused below threshold). Regenerate it with `python scripts/record_demo.py`
against a fresh `ledger demo`. Screenshots of the same path are in [docs/evidence/screenshots/](docs/evidence/screenshots/).

The prototype is not deployed publicly, because it is a single-office prototype on synthetic data with local
accounts; it is run locally with the three commands in [Quick start](#quick-start).

## Demonstration path

Documents to submit are in `data/synthetic/eval/` and `data/synthetic/demo/`. Each step names the scenario from
the design (S1-S8). The same path runs headless with `python scripts/demo_walkthrough.py` and saves screenshots.

1. **Sign in as `u-paralegal`**, open **M-1001**. The five questions appear as five labeled sections on one screen.
2. **S1 conflicting date.** Submit `E01-coastal-imaging-visit-summary.txt` (kind *medical_record*). The run page shows
   the stored document and its candidates, all labeled *Extracted by AI (unverified)*. Open the *Conflicting
   first_visit_date* candidate: both values, each with its own source. Confirm it with an owner, a due date and a basis.
   Try **Close**: refused until you **Resolve conflict** (pick the accepted value and give a basis). Click the source
   link: the passage is highlighted in the stored document.
3. **S3 legal judgment.** Submit `E05-bayline-settlement-offer.txt` to **M-1002**. Confirm the *Please respond to this
   offer* candidate: it goes to the attorney queue. As a paralegal you cannot close it. Sign in as **`u-attorney`**,
   open the **Attorney queue**, record a decision.
4. **S5 wrong matter.** Submit `E09-lakeview-notes-wrong-matter.txt` to **M-1004**. Candidates carry a wrong-matter
   hold showing both client names; confirm is not offered. As **`u-admin`** (authorized for both matters) reassign it to M-1005.
5. **S8 failure.** Submit `demo/S8-blank-scan.pdf`. The run fails with reason *unreadable*; retry or register by hand.
6. **S6 change control.** As **`u-admin`**, open **Administrator**. Create a release with provider `null`: its evaluation
   is below threshold and approval is refused. Add a term to `escalation_list`: the active release retires and new
   submissions are HELD until a new `local-rules` release is evaluated and approved, then held runs resume.
7. **Export** a matter summary (CSV or HTML) and open **History** to see the append-only audit trail.

S2 (duplicates), S4 (overdue with a controlled clock) and S7 (superseding letter) are easiest to see in the scenario
run log: `ledger scenarios` writes [docs/evidence/E-02-scenario-run-log.md](docs/evidence/E-02-scenario-run-log.md).

## Configuration

Environment variables (see [.env.example](.env.example)):

| Variable | Default | Purpose |
|---|---|---|
| `LEDGER_DB_PATH` | `var/ledger.db` | SQLite database file |
| `LEDGER_TODAY` | unset (real date) | Pin the calendar date (demos, tests) |
| `LEDGER_DATA_DIR` | `data/synthetic` | Synthetic data folder (checked against `MANIFEST.json`) |
| `LEDGER_ENFORCE_MANIFEST` | `1` | Refuse to start if the data does not match the manifest |
| `LEDGER_SYNC_EXTRACTION` | `0` | Run extraction inline instead of in the background |
| `LEDGER_COOKIE_SECURE` | `0` | Set the Secure flag on the session cookie (use behind HTTPS) |
| `ANTHROPIC_API_KEY` | unset | Only needed for a release that uses the `anthropic` provider |
| `LEDGER_ANTHROPIC_MODEL` | `claude-sonnet-5-5` | Model name for the `anthropic` provider |

Office settings (escalation list, lead time, provenance label names, resolution types) are changed by the
administrator in the console, not in code (NFR-15). Each change is audited; changing the escalation list retires the
active release (NFR-12).

## Testing and evidence

```bash
pytest                         # 122 tests: guards, scenarios, access, audit, extraction, gate, export, scope, web, timing
ruff check src tests           # lint
ledger scenarios               # S1-S8 end to end -> docs/evidence/E-02-scenario-run-log.md
ledger evaluate                # NFR-11 evaluation -> docs/evidence/E-03-evaluation-report.json
ledger manifest                # synthetic-data manifest check (CT-03)
python scripts/run_evidence.py # regenerate the whole evidence pack E-01..E-12
```

Latest results (also in [docs/evidence/](docs/evidence/)):

| Evidence | Result |
|---|---|
| E-01 test suite | 122 of 122 passed; guard tests cover G1-G11 with accepted and refused cases and every action as the system actor |
| E-02 scenarios S1-S8 | 51 of 51 checks passed |
| E-03 evaluation (local-rules, 22 docs) | conflict recall 1.00, item precision 1.00, ungrounded 0, item recall 0.92 (2 honest misses) |
| E-04 audit | no sequence gaps; 0 consequential changes by the system; 0 escalated items closed without an attorney decision |
| E-05 access | unauthorized user denied on navigation, export, source and actions; search and queues filtered |
| E-07 timing | 200-item matter view p95 0.04 s (limit 3 s); filter p95 0.01 s (limit 1 s), in-process |
| E-09 export | counts reconciled on all 5 matters |

See [docs/evidence/README.md](docs/evidence/README.md) for what each file shows and what it does not.

## Using a hosted model

The `anthropic` provider sends only the page-numbered document text, an opaque matter reference, the prompt version
and the output schema to the Anthropic Messages API (one call, 60-second timeout, one retry). To try it:

```bash
export ANTHROPIC_API_KEY=...            # never commit keys
ledger evaluate --provider anthropic    # must meet NFR-11 before it can be approved
```

Then, as the administrator, create a release with provider `anthropic` and approve it if the evaluation passes. The
release gate applies to every provider equally. **This path was not run against the live API for the submitted
evidence**; the adapter is verified with a mocked HTTP transport (E-06).

## Repository layout

```
src/followup_ledger/       one module per architecture component
  acc.py aud.py cfg.py chk.py doc.py dlm.py exp.py ext.py intake.py que.py wfc.py
  providers/               local_rules.py, anthropic.py, base.py (null provider)
  web/                     app.py, templates/, static/
  scenarios.py             S1-S8 as executable checks
  evaluation.py            NFR-11 evaluation harness
  cli.py                   `ledger` command
prompts/extract-v1.md      extraction prompt (versioned with each release)
data/synthetic/            seed, 22 labeled evaluation documents, manifest
tests/                     pytest suites
scripts/                   data generator, evidence generator, browser walkthrough
docs/                      architecture, traceability, demo path, limitations, AI development log, evidence
```

## Known limitations

The short list (full list in [docs/limitations.md](docs/limitations.md)):

- **Synthetic problem reality.** No discovery session with a practicing paralegal, attorney or administrator has been held.
- **Extraction quality is not established for real documents.** The rule-based provider and the labeled documents were
  written in the same session; the hosted-model adapter was not evaluated live.
- **Production security is design only.** Local accounts stand in for the office identity provider; no encryption at rest.
- **Usability (NFR-07, FR-09 timing with three testers) was not run.** The one-screen layout is checked automatically;
  a protocol and test sheet are in [docs/evidence/E-08-usability-protocol.md](docs/evidence/E-08-usability-protocol.md).
- **Single process, single SQLite file.** No availability or restore drill (NFR-14 is design only).

## AI assistance

This prototype was built with generative AI assistance (Claude, Anthropic) as a disciplined part of the process:
code, tests, synthetic data and documentation were generated as candidates and then run, tested and corrected. What
was generated, what was changed or rejected, and how each piece was verified is recorded in
[docs/ai-development-log.md](docs/ai-development-log.md) (evidence E-13).

## Contributing, security, license

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
Released under the [MIT License](LICENSE).

**Author:** LaVar J. Jamison Jr. (jamisonl2023@fau.edu), Computer Engineering, Florida Atlantic University.
**Repository:** https://github.com/LaVar-Jamison/follow-up-ledger
**Solution Design Report:** [docs/Final-Solution-Design-Report.pdf](docs/Final-Solution-Design-Report.pdf)
