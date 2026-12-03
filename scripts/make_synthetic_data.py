"""Generate the synthetic data set for the Follow-Up Ledger prototype (increment 0).

Everything written by this script is invented. No real person, client, provider,
insurer, or matter is represented. Every document starts with the line
"SYNTHETIC DOCUMENT - FOR TESTING ONLY" and every organization name carries
"(synthetic)". Phone numbers use the reserved 555-01xx range.

Outputs (all under data/synthetic/):
  seed.json                 matters, users, access grants, intake facts, existing items
  eval/*.txt|*.pdf          labeled evaluation documents (dev and holdout splits)
  labels/*.json             one label file per evaluation document
  demo/*.pdf                demo-only files (unreadable blank scan for scenario S8)
  MANIFEST.json             SHA-256 of every file (control CT-03, evidence E-11)

Run:  python scripts/make_synthetic_data.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "synthetic"
BANNER = "SYNTHETIC DOCUMENT - FOR TESTING ONLY"

# --------------------------------------------------------------------------- seed

SEED = {
    "generation_note": (
        "Invented for CEN 4010 Final Project testing. Names, dates, amounts and "
        "organizations are fictional. Do not replace with real matter data."
    ),
    "matters": [
        {"matter_id": "M-1001", "client_name": "Dana Whitfield", "incident_date": "2026-02-20",
         "description": "Rear-end collision (synthetic)"},
        {"matter_id": "M-1002", "client_name": "Marcus Oyelaran", "incident_date": "2026-04-03",
         "description": "Slip and fall at a grocery store (synthetic)"},
        {"matter_id": "M-1003", "client_name": "Priya Castellanos", "incident_date": "2026-01-15",
         "description": "Intersection collision (synthetic)"},
        {"matter_id": "M-1004", "client_name": "Theo Brandt", "incident_date": "2026-05-28",
         "description": "Workplace vehicle collision (synthetic)"},
        {"matter_id": "M-1005", "client_name": "Lena Okafor", "incident_date": "2026-06-09",
         "description": "Parking lot collision (synthetic)"},
    ],
    # One user per role, plus a second paralegal with narrower access (FR-15 test, S2).
    "users": [
        {"user_id": "u-intake", "name": "Ian Mercer", "role": "intake"},
        {"user_id": "u-paralegal", "name": "Paige Lowell", "role": "paralegal"},
        {"user_id": "u-attorney", "name": "Avery Stone", "role": "attorney"},
        {"user_id": "u-admin", "name": "Odessa Grant", "role": "administrator"},
        {"user_id": "u-paralegal2", "name": "Noah Reyes", "role": "paralegal"},
    ],
    "access": {
        "u-intake": ["M-1001", "M-1002", "M-1003", "M-1004", "M-1005"],
        "u-paralegal": ["M-1001", "M-1002", "M-1003", "M-1004"],
        "u-attorney": ["M-1001", "M-1002", "M-1003", "M-1004", "M-1005"],
        "u-admin": ["M-1001", "M-1002", "M-1003", "M-1004", "M-1005"],
        "u-paralegal2": ["M-1001", "M-1005"],
    },
    # Intake forms: one per matter, registered as documents; their facts are client allegations.
    "intake_forms": {
        "M-1001": {
            "facts": [
                ["date", "first_visit_date@coastal-imaging-center", "2026-03-11",
                 "First visit, Coastal Imaging Center (synthetic): 2026-03-11"],
                ["date", "first_visit_date@harbor-orthopedics", "2026-02-24",
                 "First visit, Harbor Orthopedics (synthetic): 2026-02-24"],
            ]
        },
        "M-1002": {
            "facts": [
                ["date", "first_visit_date@seaside-urgent-care", "2026-04-03",
                 "First visit, Seaside Urgent Care (synthetic): 2026-04-03"],
            ]
        },
        "M-1003": {
            "facts": [
                ["date", "date_of_service@bayview-physical-therapy", "2026-02-10",
                 "First date of service, Bayview Physical Therapy (synthetic): 2026-02-10"],
                ["amount", "billed_amount@bayview-physical-therapy", "1840.00",
                 "Amount billed, Bayview Physical Therapy (synthetic): $1,840.00"],
            ]
        },
        "M-1004": {
            "facts": [
                ["date", "first_visit_date@northgate-medical-group", "2026-05-29",
                 "First visit, Northgate Medical Group (synthetic): 2026-05-29"],
            ]
        },
        "M-1005": {
            "facts": [
                ["date", "first_visit_date@lakeview-chiropractic", "2026-06-12",
                 "First visit, Lakeview Chiropractic (synthetic): 2026-06-12"],
            ]
        },
    },
    # Existing hand-registered follow-up items (state follows from owner/due fields).
    "items": [
        {"matter_id": "M-1001", "trigger_type": "missing", "subject": "Medical records request",
         "counterparty": "Harbor Orthopedics (synthetic)", "owner_id": "u-paralegal",
         "due_date": "2026-12-05", "due_basis": "30 days after request sent on 2026-11-05",
         "registered_by": "u-paralegal"},
        {"matter_id": "M-1001", "trigger_type": "missing", "subject": "Billing records request",
         "counterparty": "Harbor Orthopedics (synthetic)", "owner_id": "u-paralegal",
         "due_date": "2026-12-19", "due_basis": "45 days after request sent on 2026-11-04",
         "registered_by": "u-paralegal"},
        {"matter_id": "M-1001", "trigger_type": "missing", "subject": "Crash report request",
         "counterparty": "Palm Shores Police Department (synthetic)", "owner_id": "u-paralegal",
         "due_date": "2026-11-28", "due_basis": "30 days after request sent on 2026-10-29",
         "registered_by": "u-paralegal"},
        {"matter_id": "M-1002", "trigger_type": "missing", "subject": "Store incident report request",
         "counterparty": "Gulfway Market Risk Office (synthetic)", "owner_id": "u-paralegal",
         "due_date": "2026-12-15", "due_basis": "45 days after request sent on 2026-10-30",
         "registered_by": "u-paralegal"},
        {"matter_id": "M-1002", "trigger_type": "missing", "subject": "Medical bills",
         "counterparty": "Seaside Urgent Care (synthetic)", "owner_id": None,
         "due_date": None, "due_basis": None, "registered_by": "u-intake"},
        {"matter_id": "M-1003", "trigger_type": "incomplete",
         "subject": "Confirm physical therapy treatment dates for records request",
         "counterparty": "Bayview Physical Therapy (synthetic)", "owner_id": "u-paralegal",
         "due_date": "2026-12-11", "due_basis": "Attorney review set for 2026-12-14",
         "registered_by": "u-paralegal", "depends_on_fact": "date_of_service@bayview-physical-therapy"},
        {"matter_id": "M-1003", "trigger_type": "missing", "subject": "Itemized bill with service dates",
         "counterparty": "Bayview Physical Therapy (synthetic)", "owner_id": "u-paralegal",
         "due_date": "2026-12-09", "due_basis": "30 days after request sent on 2026-11-09",
         "registered_by": "u-paralegal", "depends_on_fact": "date_of_service@bayview-physical-therapy"},
        {"matter_id": "M-1004", "trigger_type": "incomplete", "subject": "Wage loss verification",
         "counterparty": "Tidewater Logistics Human Resources (synthetic)", "owner_id": "u-intake",
         "due_date": "2026-12-20", "due_basis": "45 days after request sent on 2026-11-05",
         "registered_by": "u-intake"},
        {"matter_id": "M-1005", "trigger_type": "missing", "subject": "Chiropractic billing ledger",
         "counterparty": "Lakeview Chiropractic (synthetic)", "owner_id": "u-paralegal2",
         "due_date": "2026-12-04", "due_basis": "30 days after request sent on 2026-11-04",
         "registered_by": "u-paralegal2"},
    ],
}

# ---------------------------------------------------------------------- documents

def header(frm: str, date: str, re: str, incident_label: str, incident: str) -> list[str]:
    return [BANNER, f"From: {frm} (synthetic)", "To: Harbor Point Injury Law (synthetic)",
            f"Date: {date}", f"Re: {re}", f"{incident_label}: {incident}", ""]


# Each entry: file stem, split, matter the document is submitted to, kind, body lines, labels.
# Labels state what a careful paralegal would take from the document:
#   items       follow-up items: trigger type plus a phrase that must appear in the source passage
#   conflicts   facts that contradict a fact already recorded on the matter
#   supersedes  facts that a corrected record replaces
#   duplicates  items that should be proposed as duplicates of an existing seed item
#   wrong_matter  True when the document belongs to a different client than the matter
DOCS = [
    # ---------------------------------------------------------------- dev split
    dict(stem="E01-coastal-imaging-visit-summary", split="dev", matter="M-1001", kind="medical_record",
         lines=header("Coastal Imaging Center", "2026-11-18", "Patient Dana Whitfield", "Date of incident", "2026-02-20") + [
             "RADIOLOGY VISIT SUMMARY", "",
             "First visit: 2026-03-14",
             "Study: MRI, cervical spine, without contrast.",
             "Ordering provider: Dr. R. Valdez (synthetic).", "",
             "Patient first seen on March 14, 2026 for neck pain following a rear-end collision.",
             "The radiologist's final signed report has not been sent to your office yet.",
             "Images on disc will be mailed separately after the records fee is paid.", "",
             "Contact the records desk at 555-0142 with questions."],
         labels=dict(items=[["missing", "final signed report has not been sent"],
                            ["incomplete", "images on disc will be mailed separately"]],
                     conflicts=[["date", "first_visit_date@coastal-imaging-center"]])),
    dict(stem="E02-harbor-orthopedics-records-response", split="dev", matter="M-1001", kind="correspondence",
         lines=header("Harbor Orthopedics", "2026-11-20", "Patient Dana Whitfield", "Date of incident", "2026-02-20") + [
             "Regarding your records request dated 2026-11-05.", "",
             "We have enclosed office notes for dates of service 2026-02-24 through 2026-06-30.",
             "Physical therapy notes from our affiliated clinic are not included in this release and must be requested from that clinic directly.",
             "Billing records are still pending review by our billing office.",
             "Date of first visit: 2026-02-24"],
         labels=dict(items=[["incomplete", "are not included in this release"],
                            ["missing", "billing records are still pending"]],
                     duplicates=[["missing", "Billing records request"]])),
    dict(stem="E03-gulfway-incident-report-response", split="dev", matter="M-1002", kind="correspondence",
         lines=header("Gulfway Market Risk Office", "2026-11-21", "Claimant Marcus Oyelaran", "Date of incident", "2026-04-03") + [
             "We received your request for the store incident report on 2026-10-30.",
             "The incident report has not yet been located; our risk office will search the archive.",
             "Surveillance video from that date was overwritten under our 30-day retention policy and cannot be provided."],
         labels=dict(items=[["missing", "incident report has not yet been located"]])),
    dict(stem="E04-seaside-itemized-statement", split="dev", matter="M-1002", kind="bill",
         lines=header("Seaside Urgent Care", "2026-11-12", "Patient Marcus Oyelaran", "Date of incident", "2026-04-03") + [
             "ITEMIZED STATEMENT",
             "Date of service: 2026-04-03",
             "Total charges: $612.00",
             "First visit: 2026-04-03", "",
             "Payment from the patient's health insurer was due on 2026-11-01 and has not been received."],
         labels=dict(items=[["overdue", "was due on 2026-11-01"]])),
    dict(stem="E05-bayline-settlement-offer", split="dev", matter="M-1002", kind="insurer_letter",
         lines=header("Bayline Mutual Insurance", "2026-11-24", "Claimant Marcus Oyelaran", "Date of loss", "2026-04-03") + [
             "Claim number: BMI-SYN-20417", "",
             "We have completed our review of the bills submitted to date.",
             "We are prepared to extend a settlement offer of $18,500.00 to resolve this claim.",
             "Please respond to this offer by 2026-12-10.",
             "The emergency department records listed in your demand package have not been received by our office."],
         labels=dict(items=[["incomplete", "please respond to this offer"],
                            ["missing", "emergency department records"]],
                     escalations=2)),
    dict(stem="E06-bayview-pt-records", split="dev", matter="M-1003", kind="medical_record",
         lines=header("Bayview Physical Therapy", "2026-11-09", "Patient Priya Castellanos", "Date of incident", "2026-01-15") + [
             "Treatment records enclosed for sessions 1 through 12.",
             "Date of service: 2026-02-10",
             "Total charges: $1,840.00",
             "Session notes for visits 13 through 18 are not included because they are still being finalized by the treating therapist."],
         labels=dict(items=[["incomplete", "visits 13 through 18 are not included"]])),
    dict(stem="E07-bayview-corrected-statement", split="dev", matter="M-1003", kind="bill",
         lines=header("Bayview Physical Therapy", "2026-11-26", "Patient Priya Castellanos", "Date of incident", "2026-01-15") + [
             "CORRECTED STATEMENT",
             "This corrected statement supersedes the statement dated 2026-11-09, which listed an incorrect first date of service.",
             "Date of service: 2026-02-03",
             "Total charges: $1,840.00"],
         labels=dict(supersedes=[["date", "date_of_service@bayview-physical-therapy"]])),
    dict(stem="E08-northgate-visit-note", split="dev", matter="M-1004", kind="medical_record",
         lines=header("Northgate Medical Group", "2026-11-16", "Patient Theo Brandt", "Date of incident", "2026-05-28") + [
             "Initial visit date: 2026-05-29",
             "Diagnosis codes and treatment plan are attached.",
             "The referral to neurology was sent on 2026-09-15, but we were unable to confirm that the appointment was scheduled.",
             "Follow-up imaging results remain outstanding."],
         labels=dict(items=[["incomplete", "unable to confirm that the appointment"],
                            ["missing", "imaging results remain outstanding"]])),
    dict(stem="E09-lakeview-notes-wrong-matter", split="dev", matter="M-1004", kind="medical_record",
         lines=header("Lakeview Chiropractic", "2026-11-19", "Patient Lena Okafor", "Date of incident", "2026-06-09") + [
             "First visit: 2026-06-12",
             "Chiropractic treatment notes for June through August are enclosed.",
             "Notes for September have not been provided by the treating chiropractor."],
         labels=dict(items=[["missing", "notes for september have not been provided"]], wrong_matter=True)),
    dict(stem="E10-tidewater-wage-letter", split="dev", matter="M-1004", kind="correspondence",
         lines=header("Tidewater Logistics Human Resources", "2026-11-10", "Employee Theo Brandt", "Date of incident", "2026-05-28") + [
             "We received your wage verification request dated 2026-10-20.",
             "Payroll records for May through August are enclosed.",
             "The supervisor's statement of missed shifts was due on 2026-11-05 and is past due."],
         labels=dict(items=[["overdue", "statement of missed shifts was due"]])),
    dict(stem="E11-lakeview-first-visit", split="dev", matter="M-1005", kind="medical_record",
         lines=header("Lakeview Chiropractic", "2026-11-22", "Patient Lena Okafor", "Date of incident", "2026-06-09") + [
             "Date of first visit: 2026-06-15",
             "Itemized billing for all visits is not yet available."],
         labels=dict(items=[["missing", "itemized billing for all visits is not yet available"]],
                     conflicts=[["date", "first_visit_date@lakeview-chiropractic"]])),
    dict(stem="E12-palm-shores-crash-report", split="dev", matter="M-1001", kind="correspondence",
         lines=header("Palm Shores Police Department Records Unit", "2026-11-30", "Crash report request, driver Dana Whitfield", "Date of incident", "2026-02-20") + [
             "Your request for the crash report was received on 2026-10-29.",
             "The supplemental narrative has not been released because the investigation file is still open."],
         labels=dict(items=[["missing", "supplemental narrative has not been released"]])),
    dict(stem="E13-seaside-visit-record", split="dev", matter="M-1002", kind="medical_record",
         lines=header("Seaside Urgent Care", "2026-11-25", "Patient Marcus Oyelaran", "Date of incident", "2026-04-03") + [
             "VISIT RECORD",
             "First visit: 2026-04-04",
             "Chief complaint: lower back pain after a fall at a grocery store.",
             "X-ray results from the visit have not been received from the outside reading radiologist."],
         labels=dict(items=[["missing", "x-ray results from the visit have not been received"]],
                     conflicts=[["date", "first_visit_date@seaside-urgent-care"]])),
    dict(stem="E14-morrow-pike-statement-request", split="dev", matter="M-1003", kind="correspondence",
         lines=header("Morrow & Pike LLP", "2026-11-27", "Claimant Priya Castellanos", "Date of loss", "2026-01-15") + [
             "Our client disputes liability for the January 15 incident.",
             "We request a copy of the recorded statement referenced in your letter; awaiting your response."],
         labels=dict(items=[["incomplete", "awaiting your response"]])),
    # ------------------------------------------------------------ holdout split
    dict(stem="H01-coastal-imaging-statement", split="holdout", matter="M-1001", kind="bill",
         lines=header("Coastal Imaging Center", "2026-12-01", "Patient Dana Whitfield", "Date of incident", "2026-02-20") + [
             "Statement of account",
             "Service date: 2026-03-14",
             "Amount billed: $2,375.00",
             "We are still waiting on the authorization form you were asked to return, so the disc copy has been put on hold."],
         labels=dict(items=[["missing", "still waiting on the authorization form"]])),
    dict(stem="H02-gulfway-witness-sheets", split="holdout", matter="M-1002", kind="correspondence",
         lines=header("Gulfway Market Risk Office", "2026-12-02", "Claimant Marcus Oyelaran", "Date of incident", "2026-04-03") + [
             "Following our letter of November 21, our archive search located the store incident report, which is enclosed.",
             "Witness contact sheets were requested from the store manager on 2026-11-24; no reply has come back yet."],
         labels=dict(items=[["incomplete", "no reply has come back yet"]])),
    dict(stem="H03-northgate-addendum", split="holdout", matter="M-1004", kind="medical_record",
         lines=header("Northgate Medical Group", "2026-12-02", "Patient Theo Brandt", "Date of incident", "2026-05-28") + [
             "ADDENDUM",
             "Our scheduling system shows the patient was first treated on June 2, 2026, not the date printed on the prior visit summary.",
             "Records for the June 2 encounter will follow once the provider signs them."],
         labels=dict(items=[["missing", "will follow once the provider signs them"]],
                     conflicts=[["date", "first_visit_date@northgate-medical-group"]])),
    dict(stem="H04-sunfield-pip-letter", split="holdout", matter="M-1005", kind="insurer_letter",
         lines=header("Sunfield Auto Insurance PIP Unit", "2026-11-28", "Insured Lena Okafor", "Date of loss", "2026-06-09") + [
             "The PIP application was received, but the wage and salary verification form is incomplete; section B was left blank.",
             "Benefits payments for the chiropractic bills were due by 2026-11-15 and remain unpaid."],
         labels=dict(items=[["incomplete", "verification form is incomplete"],
                            ["overdue", "were due by 2026-11-15"]])),
    dict(stem="H05-st-brigid-ed-records", split="holdout", matter="M-1003", kind="medical_record",
         lines=header("St. Brigid Regional Hospital", "2026-11-29", "Patient Priya Castellanos", "Date of incident", "2026-01-15") + [
             "Emergency department records for the January 15 visit are enclosed.",
             "Date of first visit: 2026-01-15",
             "Radiology films have not been released pending receipt of a signed HIPAA authorization.",
             "The total charges were $4,912.50 for the emergency visit."],
         labels=dict(items=[["missing", "radiology films have not been released"]])),
    dict(stem="H06-everglade-lien-letter", split="holdout", matter="M-1001", kind="insurer_letter",
         lines=header("Everglade Health Plan Subrogation", "2026-11-30", "Member Dana Whitfield", "Date of incident", "2026-02-20") + [
             "We assert a lien of $7,240.18 for accident-related claims paid to date.",
             "Please provide the status of any settlement and the name of the liability carrier; we await your response within 30 days."],
         labels=dict(items=[["incomplete", "await your response within 30 days"]], escalations=1)),
    dict(stem="H07-bayview-discharge-wrong-matter", split="holdout", matter="M-1001", kind="medical_record",
         lines=header("Bayview Physical Therapy", "2026-12-01", "Patient Priya Castellanos", "Date of incident", "2026-01-15") + [
             "Discharge summary is enclosed.",
             "The final progress note has not been sent because the therapist is on leave."],
         labels=dict(items=[["missing", "final progress note has not been sent"]], wrong_matter=True)),
    dict(stem="H08-seaside-scanned-followup", split="holdout", matter="M-1002", kind="medical_record", scan=True,
         lines=header("Seaside Urgent Care", "2026-12-02", "Patient Marcus Oyelaran", "Date of incident", "2026-04-03") + [
             "Total charges: $612.00",
             "Follow-up visit notes have not been received from the clinic physician."],
         labels=dict(items=[["missing", "follow-up visit notes have not been received"]])),
]


def intake_form_text(matter: dict, facts: list) -> str:
    lines = [BANNER, "HARBOR POINT INJURY LAW (synthetic) - CLIENT INTAKE FORM", "",
             f"Client name: {matter['client_name']}",
             f"Date of incident: {matter['incident_date']}",
             f"Description: {matter['description']}", "",
             "Treating providers reported by the client:"]
    lines += [f"- {f[3]}" for f in facts]
    lines += ["", "Information on this form is the client's own account and has not been verified."]
    return "\n".join(lines) + "\n"


def render_scan_pdf(text_lines: list[str], path: Path, blank: bool = False) -> None:
    """Image-only PDF (no text layer), to exercise OCR (R2) or the unreadable path (S8)."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("L", (1700, 2200), color=255)
    if not blank:
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 34)
        except OSError:
            font = ImageFont.load_default()
        y = 140
        for line in text_lines:
            draw.text((120, y), line, fill=0, font=font)
            y += 56
    img.save(path, "PDF", resolution=200.0)


def main() -> None:
    (OUT / "eval").mkdir(parents=True, exist_ok=True)
    (OUT / "labels").mkdir(parents=True, exist_ok=True)
    (OUT / "demo").mkdir(parents=True, exist_ok=True)
    (OUT / "intake").mkdir(parents=True, exist_ok=True)

    by_id = {m["matter_id"]: m for m in SEED["matters"]}
    for mid, form in SEED["intake_forms"].items():
        (OUT / "intake" / f"INTAKE-{mid}.txt").write_text(intake_form_text(by_id[mid], form["facts"]))
    (OUT / "seed.json").write_text(json.dumps(SEED, indent=2) + "\n")

    for d in DOCS:
        if d.get("scan"):
            fname = f"{d['stem']}.pdf"
            render_scan_pdf(d["lines"], OUT / "eval" / fname)
        else:
            fname = f"{d['stem']}.txt"
            (OUT / "eval" / fname).write_text("\n".join(d["lines"]) + "\n")
        lab = d["labels"]
        label = {
            "document": f"eval/{fname}", "split": d["split"], "matter_id": d["matter"], "kind": d["kind"],
            "expected_items": [{"trigger_type": t, "passage_contains": p} for t, p in lab.get("items", [])],
            "expected_conflicts": [{"fact_type": a, "subject_key": b} for a, b in lab.get("conflicts", [])],
            "expected_supersedes": [{"fact_type": a, "subject_key": b} for a, b in lab.get("supersedes", [])],
            "expected_duplicates": [{"trigger_type": a, "existing_subject": b} for a, b in lab.get("duplicates", [])],
            "expected_wrong_matter": bool(lab.get("wrong_matter", False)),
            "expected_escalations": int(lab.get("escalations", 0)),
        }
        (OUT / "labels" / f"{d['stem']}.json").write_text(json.dumps(label, indent=2) + "\n")

    render_scan_pdf([], OUT / "demo" / "S8-blank-scan.pdf", blank=True)

    manifest = {}
    for p in sorted(OUT.rglob("*")):
        if p.is_file() and p.name != "MANIFEST.json":
            manifest[str(p.relative_to(OUT))] = hashlib.sha256(p.read_bytes()).hexdigest()
    (OUT / "MANIFEST.json").write_text(json.dumps(
        {"note": SEED["generation_note"], "generator": "scripts/make_synthetic_data.py",
         "files": manifest}, indent=2) + "\n")
    print(f"wrote {len(manifest)} files to {OUT}")


if __name__ == "__main__":
    main()
