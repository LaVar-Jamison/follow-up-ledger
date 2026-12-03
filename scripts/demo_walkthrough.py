"""Drive the demonstration path through the real web interface with a headless browser.

Saves numbered screenshots to docs/evidence/screenshots/ and checks NFR-07 (the five
questions fit on one 1366x768 screen without scrolling). Run against a fresh demo:

    ledger demo --reset --today 2026-12-03 && ledger serve --today 2026-12-03 &
    python scripts/demo_walkthrough.py --base http://127.0.0.1:8000

Requires the dev extra (playwright) and a Chromium install.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "synthetic"


def creds(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text().splitlines():
        m = re.match(r"\s+(u-[\w-]+)\s+(\S+)", line)
        if m:
            out[m[1]] = m[2]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--creds", default=str(ROOT / "var" / "demo_credentials.txt"))
    ap.add_argument("--out", default=str(ROOT / "docs" / "evidence" / "screenshots"))
    args = ap.parse_args()
    pw = creds(Path(args.creds))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    notes: list[dict] = []
    n = [0]

    with sync_playwright() as p:
        browser = p.chromium.launch()

        def session(user: str):
            ctx = browser.new_context(viewport={"width": 1366, "height": 768}, device_scale_factor=2)
            page = ctx.new_page()
            page.goto(f"{args.base}/login")
            page.fill("#u", user)
            page.fill("#p", pw[user])
            page.click("button[type=submit]")
            page.wait_for_url(f"{args.base}/")
            return ctx, page

        def shot(page, name: str, caption: str, full: bool = False) -> None:
            n[0] += 1
            fname = f"{n[0]:02d}-{name}.png"
            page.screenshot(path=str(out / fname), full_page=full)
            notes.append({"file": fname, "caption": caption, "url": page.url.replace(args.base, "")})
            print(fname, "-", caption)

        def upload(page, matter: str, rel: str, kind: str) -> None:
            page.goto(f"{args.base}/matters/{matter}")
            page.set_input_files("input[name=file]", str(DATA / rel))
            page.select_option("select[name=kind]", kind)
            page.click("#submit button.btn")
            page.wait_for_url(re.compile(r".*/runs/RUN-"))
            for _ in range(20):
                if "EXTRACTING" not in page.content() and "RECEIVED" not in page.content():
                    break
                page.wait_for_timeout(500)
                page.reload()

        # ------------------------------------------------------------ paralegal
        ctx, page = session("u-paralegal")
        shot(page, "dashboard", "Paralegal dashboard: authorized matters, queue counts, own due-soon and overdue items")
        page.goto(f"{args.base}/matters/M-1001")
        layout = page.evaluate("""() => {
            const vh = window.innerHeight;
            const qs = [...document.querySelectorAll('.five .q')].map(e => e.getBoundingClientRect());
            return {viewport: [window.innerWidth, vh], sections: qs.length,
                    bottoms: qs.map(r => Math.round(r.bottom)), all_visible: qs.every(r => r.bottom <= vh && r.top >= 0)};
        }""")
        notes.append({"nfr07_layout_check": layout})
        print("NFR-07 layout:", layout)
        shot(page, "matter-five-questions", "Matter M-1001: the five questions as five labeled sections on one 1366x768 screen")

        upload(page, "M-1001", "eval/E01-coastal-imaging-visit-summary.txt", "medical_record")
        shot(page, "run-extracted", "S1: document stored and extracted; candidates listed as not confirmed")
        page.click("text=Conflicting first_visit_date")
        shot(page, "conflict-candidate", "S1: candidate conflict shows both values, each with its own source; nothing overwritten", full=True)
        conflict_url = page.url
        page.select_option("details[open] select[name=owner_id]", "u-paralegal")
        page.fill("details[open] input[name=due_date]", "2026-12-10")
        page.fill("details[open] input[name=due_basis]", "5 business days after conflict confirmed on 2026-12-03")
        page.click("details[open] button.btn")
        shot(page, "conflict-confirmed", "S1: paralegal confirmed; item OPEN with owner and dated basis; both facts relabeled Conflicting", full=True)
        page.click("text=Close")
        page.fill("details[open] input[name=evidence_ref]", "call log 2026-12-03")
        page.click("details[open] button:has-text('Close item')")
        shot(page, "close-refused", "S1: close refused with a named reason until a person records which fact is accepted")
        src = page.locator("a[href*='/documents/']").first.get_attribute("href")
        page.goto(f"{args.base}{src}")
        shot(page, "source-highlight", "Source opens in one action with the passage highlighted (NFR-03)")
        page.goto(conflict_url)

        upload(page, "M-1002", "eval/E05-bayline-settlement-offer.txt", "insurer_letter")
        page.click("text=Please respond to this offer")
        page.click("details[open] button:has-text('Confirm')")
        shot(page, "escalated", "S3: offer item matched the escalation list and went to the attorney queue on confirmation", full=True)
        esc_url = page.url

        upload(page, "M-1004", "eval/E09-lakeview-notes-wrong-matter.txt", "medical_record")
        page.click("table a[href^='/items/']")
        shot(page, "wrong-matter-hold", "S5: wrong-matter hold shows both client names; confirm is not offered", full=True)

        upload(page, "M-1002", "demo/S8-blank-scan.pdf", "other")
        shot(page, "run-failed-unreadable", "S8: unreadable scan fails with a named reason; retry and manual registration offered")

        page.goto(f"{args.base}/matters/M-1001")
        shot(page, "matter-after", "M-1001 after review: conflict is OPEN with owner, due date, label and source")
        page.goto(f"{args.base}/matters/M-1001/summary?format=html")
        shot(page, "summary-export", "Review-status summary: confirmed and candidate sections separate, counts reconciled", full=True)
        ctx.close()

        # ------------------------------------------------------------- attorney
        ctx, page = session("u-attorney")
        page.goto(f"{args.base}/queues/attorney")
        shot(page, "attorney-queue", "Attorney queue: escalated items awaiting a recorded decision")
        page.goto(esc_url)
        page.fill("textarea[name=decision_text]", "Attorney will respond to the insurer directly. Ledger item closed.")
        page.select_option("select[name=disposition]", "close")
        page.click("button:has-text('Record decision')")
        shot(page, "attorney-decided", "S3: attorney decision recorded with person and time; only then does the item close", full=True)
        ctx.close()

        # -------------------------------------------------------- administrator
        ctx, page = session("u-admin")
        page.goto(f"{args.base}/admin")
        shot(page, "admin-console", "Administrator console: releases with evaluation scores, settings, unassigned queue", full=True)
        page.click("table a[href^='/admin/releases/']")
        shot(page, "release-evaluation", "Release evaluation report against the NFR-11 thresholds, dev and holdout splits", full=True)
        page.goto(f"{args.base}/admin")
        page.select_option("select[name=provider]", "null")
        page.click("button:has-text('Create and evaluate')")
        page.click("button:has-text('Approve and activate')")
        shot(page, "approval-refused", "S6: a release below threshold cannot be approved")
        page.goto(f"{args.base}/audit?matter=M-1001")
        shot(page, "audit-history", "Append-only audit history with actor, time and before/after values")
        ctx.close()
        browser.close()

    (out / "index.json").write_text(json.dumps(notes, indent=2))
    print(f"Saved {n[0]} screenshots to {out}")


if __name__ == "__main__":
    main()
