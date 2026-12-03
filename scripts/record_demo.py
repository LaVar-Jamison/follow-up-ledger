"""Record a captioned demonstration video of the running prototype (normal and exception paths).

    ledger demo --reset --today 2026-12-03 && ledger serve --today 2026-12-03 &
    python scripts/record_demo.py            # writes docs/demo/follow-up-ledger-demo.mp4

Captions are drawn on the page by the recorder (they are not part of the application).
Requires Playwright with Chromium, and ffmpeg for the MP4 conversion.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "synthetic"
CAPTION_JS = """(t) => {
  let el = document.getElementById('__demo_caption');
  if (!el) { el = document.createElement('div'); el.id = '__demo_caption'; document.body.appendChild(el); }
  el.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:99999;pointer-events:none;background:rgba(15,43,71,.94);color:#fff;' +
    'font:600 19px/1.35 Inter,Segoe UI,Arial,sans-serif;padding:12px 22px;border-top:3px solid #f4a261';
  el.textContent = t;
}"""


def creds(path: Path) -> dict[str, str]:
    return {m[1]: m[2] for line in path.read_text().splitlines() if (m := re.match(r"\s+(u-[\w-]+)\s+(\S+)", line))}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--creds", default=str(ROOT / "var" / "demo_credentials.txt"))
    ap.add_argument("--out", default=str(ROOT / "docs" / "demo" / "follow-up-ledger-demo.mp4"))
    args = ap.parse_args()
    pw = creds(Path(args.creds))
    out = Path(args.out)
    tmp = out.parent / "_raw"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1366, "height": 768},
                                  record_video_dir=str(tmp), record_video_size={"width": 1366, "height": 768})
        page = ctx.new_page()
        B = args.base

        def say(text: str, secs: float = 4.0) -> None:
            page.evaluate(CAPTION_JS, text)
            page.wait_for_timeout(int(secs * 1000))

        def go(path: str) -> None:
            page.goto(B + path)

        def login(user: str, label: str) -> None:
            page.context.clear_cookies()
            go("/login")
            say(f"Sign in as {label}. Every account, matter and document here is synthetic.", 2.5)
            page.fill("#u", user)
            page.fill("#p", pw[user])
            page.click("button[type=submit]")
            page.wait_for_url(B + "/")

        def upload(matter: str, rel: str, kind: str) -> None:
            go(f"/matters/{matter}")
            page.locator("#submit").scroll_into_view_if_needed()
            page.set_input_files("input[name=file]", str(DATA / rel))
            page.select_option("select[name=kind]", kind)
            say(f"Submit {Path(rel).name} to {matter}. The file is stored and hashed before anything else happens.", 3.5)
            page.click("#submit button.btn")
            page.wait_for_url(re.compile(r".*/runs/RUN-"))
            for _ in range(20):
                if "EXTRACTING" not in page.content() and "RECEIVED" not in page.content():
                    break
                page.wait_for_timeout(500)
                page.reload()

        # ------------------------------------------------------------------ normal path
        login("u-paralegal", "Paige Lowell, paralegal")
        say("Dashboard: only the matters Paige is authorized for, queue counts, and her own overdue and due-soon items.", 4.5)
        go("/matters/M-1001")
        say("Matter M-1001. The five questions are five sections on one screen: missing or uncertain, owner, due date, "
            "evidence, and what awaits review.", 6)
        say("Each row shows its state, its trust label and its source. The crash report is overdue; its owner and the "
            "basis for the date are stored, not remembered.", 6)

        upload("M-1001", "eval/E01-coastal-imaging-visit-summary.txt", "medical_record")
        say("The run finished. The approved release proposed candidates. They are labeled 'Extracted by AI (unverified)' "
            "and none is confirmed until a person acts.", 6)
        page.click("text=Conflicting first_visit_date")
        say("Checking rules found a conflict: the note says first visit 2026-03-14, the intake form says 2026-03-11. "
            "Both values and both sources are kept.", 6)
        page.locator("details[open] select[name=owner_id]").select_option("u-paralegal")
        page.fill("details[open] input[name=due_date]", "2026-12-10")
        page.fill("details[open] input[name=due_basis]", "5 business days after conflict confirmed on 2026-12-03")
        say("Paige confirms it with an owner, a due date and the basis for that date, so the item can be OPEN.", 4)
        page.click("details[open] button.btn")
        say("Confirmed by a named person. Both facts are now labeled Conflicting, and the trail records every change.", 5)

        page.click("text=Close")
        page.fill("details[open] input[name=evidence_ref]", "call log 2026-12-03")
        say("Exception path: try to close the conflict without saying which date is right.", 3)
        page.click("details[open] button:has-text('Close item')")
        say("Refused with a named reason. A conflict stays open until a person records which value stands and why.", 5.5)
        page.locator("input[name=accepted_fact_id]").nth(1).check()
        page.fill("details[open] input[name=basis]", "Provider scheduling record confirms 2026-03-14")
        page.click("button:has-text('Record resolution')")
        say("Resolution recorded with its basis. Neither date was edited or deleted.", 4)
        page.click("text=Close")
        page.fill("details[open] input[name=evidence_ref]", "Coastal Imaging visit summary, page 1")
        page.click("details[open] button:has-text('Close item')")
        say("Now it closes: resolution type, evidence and closer recorded.", 4)
        src = page.locator("a[href*='/documents/']").first.get_attribute("href")
        go(src)
        say("One click opens the stored source page with the passage highlighted.", 4.5)

        # --------------------------------------------------------------- exception paths
        upload("M-1004", "eval/E09-lakeview-notes-wrong-matter.txt", "medical_record")
        page.click("table a[href^='/items/']")
        say("Exception path: this note is about Lena Okafor but was submitted to Theo Brandt's matter. The wrong-matter "
            "hold shows both names; Confirm is not even offered.", 7)

        upload("M-1002", "demo/S8-blank-scan.pdf", "other")
        say("Exception path: a blank scan. The run fails with the reason 'unreadable' before any model call, and "
            "offers retry or registering the item by hand.", 6.5)

        upload("M-1002", "eval/E05-bayline-settlement-offer.txt", "insurer_letter")
        page.click("text=Please respond to this offer")
        say("This candidate mentions an insurer's offer, which is on the administrator's escalation list.", 4)
        page.click("details[open] button:has-text('Confirm')")
        say("On confirmation it goes to the attorney queue. Staff can no longer close, assign or un-escalate it.", 5.5)
        esc = page.url

        login("u-attorney", "Avery Stone, attorney")
        go("/queues/attorney")
        say("The attorney queue: items that touch legal judgment wait here for a recorded decision.", 4.5)
        go(esc.replace(B, ""))
        page.fill("textarea[name=decision_text]", "Attorney will respond to the insurer directly. Ledger item closed.")
        page.select_option("select[name=disposition]", "close")
        say("Only the attorney can record the decision.", 3)
        page.click("button:has-text('Record decision')")
        say("Decision recorded with person and time. Only now does the item leave the attorney queue.", 5)

        login("u-admin", "Odessa Grant, office administrator")
        go("/admin")
        page.click("table a[href^='/admin/releases/']")
        say("The administrator approved this extraction release after it passed the evaluation set: conflict recall, "
            "item precision and zero ungrounded candidates.", 6)
        go("/admin")
        page.select_option("select[name=provider]", "null")
        page.click("button:has-text('Create and evaluate')")
        say("Exception path: a weak release (a provider that returns nothing) is evaluated...", 3)
        page.click("button:has-text('Approve and activate')")
        say("...and approval is refused because it is below the thresholds. A model or rule change cannot slip in.", 5.5)
        go("/audit?matter=M-1001")
        say("Every action, by every person and by the system, is in an append-only audit history.", 5)
        go("/matters/M-1001/summary?format=html")
        say("The review-status summary for carry-over to the case system: confirmed items and AI candidates in "
            "separate sections, counts checked against the matter view.", 6)
        say("End of demonstration. Source, setup and evidence: github.com/LaVar-Jamison/follow-up-ledger", 4)
        video = page.video.path()
        ctx.close()
        browser.close()

    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "28", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"Wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
