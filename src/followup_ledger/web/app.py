"""WBX: Review Workbench (Human Workbench). Holds no business rules: every change goes
through INT, WFC, CFG or EXP, and every request passes ACC first (One door in).

HTML pages for the three human surfaces (staff, attorney queue, administrator console)
plus a small JSON API that mirrors the interface contracts I-01, I-02, I-08, I-09,
I-11, I-12 for scripted testing.
"""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import __version__, acc, aud, cfg, dlm, doc, exp, ext, intake, que, wfc
from ..core import Actor, Ledger
from ..db import TRIGGERS
from ..errors import Forbidden, Invalid, LedgerError, NotFound
from ..intake import DOC_KINDS
from ..settings import Settings

HERE = Path(__file__).parent
COOKIE = "fl_session"

ACTION_FIELDS = ("owner_id", "due_date", "due_basis", "due_kind", "provenance_label", "reason", "subject", "counterparty",
                 "trigger_type", "fact_value", "resolution_type", "evidence_ref", "decision_text", "disposition",
                 "accepted_fact_id", "basis", "target_matter_id", "link_id")


def available_actions(ledger: Ledger, actor: Actor, item: dict) -> list[str]:
    """Interface convenience only; WFC re-checks every guard."""
    st = item["state"]
    by_state = {
        "CANDIDATE": ["confirm", "correct", "reject", "merge", "keep_both", "reassign_matter"],
        "UNASSIGNED": ["assign", "correct", "flag_escalation", "merge", "keep_both", "clear_rereview"],
        "OPEN": ["assign", "correct", "flag_escalation", "resolve_conflict", "close", "merge", "keep_both", "clear_rereview"],
        "ESCALATED": ["decide"],
        "DECIDED": ["assign"],
    }.get(st, [])
    out = []
    for a in by_state:
        if actor.role not in wfc.ROLE_PERMISSIONS[a]:
            continue
        if a in ("merge", "keep_both") and not item["duplicate_candidate"]:
            continue
        if a == "reassign_matter" and not item["wrong_matter_hold"]:
            continue
        if a == "clear_rereview" and not item["needs_rereview"]:
            continue
        if a == "resolve_conflict" and (item["trigger_type"] != "conflicting" or item["accepted_fact_id"]):
            continue
        if a in ("confirm", "correct") and item["wrong_matter_hold"]:
            continue
        out.append(a)
    return out


def create_app(ledger: Ledger | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    ledger = ledger or Ledger(settings)
    app = FastAPI(title="Follow-Up Ledger", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ledger = ledger
    templates = Jinja2Templates(directory=str(HERE / "templates"))
    templates.env.globals.update(version=__version__, TRIGGERS=TRIGGERS, DOC_KINDS=DOC_KINDS, notice=dlm.NOTICE)
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")

    # ------------------------------------------------------------------ plumbing

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self'; "
                                                       "script-src 'self'; frame-ancestors 'none'; form-action 'self'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    def wants_json(request: Request) -> bool:
        return request.url.path.startswith("/api/")

    @app.exception_handler(LedgerError)
    async def ledger_error(request: Request, exc: LedgerError):
        if wants_json(request):
            return JSONResponse({"error": exc.code, "reason": exc.reason}, status_code=exc.status)
        if isinstance(exc, Forbidden) and exc.reason in ("Sign in required.", "Session expired. Sign in again."):
            return RedirectResponse(f"/login?next={quote(request.url.path)}", status_code=303)
        return templates.TemplateResponse(request, "error.html", {"error": exc, "me": None}, status_code=exc.status)

    def session(request: Request) -> tuple[Actor, str]:
        return acc.authenticate(ledger, request.cookies.get(COOKIE))

    async def form_with_csrf(request: Request, csrf: str) -> dict:
        form = await request.form()
        token = form.get("csrf") or request.headers.get("x-csrf-token")
        if token != csrf:
            raise Forbidden("The form expired or did not come from this site. Reload and try again.")
        return form

    def check_csrf_header(request: Request, csrf: str) -> None:
        if request.headers.get("x-csrf-token") != csrf:
            raise Forbidden("Missing or invalid X-CSRF-Token header.")

    def page(request: Request, name: str, ctx: dict, status: int = 200):
        me, csrf = ctx.get("me"), ctx.get("csrf")
        if me:
            rel = cfg.active_release(ledger)
            ctx.setdefault("release", rel)
            ctx.setdefault("today", ledger.clock.today().isoformat())
        ctx.setdefault("error", request.query_params.get("err"))
        return templates.TemplateResponse(request, name, ctx | {"csrf": csrf, "msg": request.query_params.get("msg")},
                                          status_code=status)

    def users_for(matter_id: str) -> list[dict]:
        with ledger.read() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT u.user_id, u.name, u.role FROM user u JOIN matter_access a USING(user_id)"
                " WHERE a.matter_id=? AND u.active=1 AND u.role<>'administrator' ORDER BY u.name", (matter_id,))]

    def schedule(background: BackgroundTasks, run_id: str | None) -> None:
        if not run_id:
            return
        if settings.sync_extraction:
            ext.process_run(ledger, run_id)
        else:
            background.add_task(ext.process_run, ledger, run_id)

    # ----------------------------------------------------------------- sign in

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz():
        return "ok"

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request, next: str = "/"):
        return page(request, "login.html", {"next": next if next.startswith("/") else "/", "me": None})

    @app.post("/login")
    async def login(request: Request):
        form = await request.form()
        nxt = form.get("next") or "/"
        try:
            token, _ = acc.login(ledger, (form.get("user_id") or "").strip(), form.get("password") or "")
        except Forbidden:
            return page(request, "login.html", {"error": "Sign-in failed.", "next": nxt, "me": None}, status=403)
        resp = RedirectResponse(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/", status_code=303)
        resp.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=settings.cookie_secure,
                        max_age=settings.session_hours * 3600)
        return resp

    @app.post("/logout")
    async def logout(request: Request):
        me, csrf = session(request)
        await form_with_csrf(request, csrf)
        acc.logout(ledger, request.cookies.get(COOKIE))
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(COOKIE)
        return resp

    # ------------------------------------------------------------------ staff

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request):
        me, csrf = session(request)
        queues = {name: len(que.queue(ledger, me, name)) for name in que.QUEUES}
        mine = dlm.scan(ledger, acc.authorized_matters(ledger, me), owner_id=me.actor_id)
        return page(request, "dashboard.html", {"me": me, "csrf": csrf, "matters": que.matters_for(ledger, me),
                                                "queues": queues, "queue_names": que.QUEUES, "mine": mine})

    @app.get("/matters/{matter_id}", response_class=HTMLResponse)
    def matter_view(request: Request, matter_id: str):
        me, csrf = session(request)
        state = que.matter_state(ledger, me, matter_id)
        with ledger.read() as conn:
            docs = [dict(r) for r in conn.execute(
                "SELECT d.document_id, d.filename, d.kind, d.received_date, d.page_count, d.text_method,"
                " (SELECT status FROM extraction_run r WHERE r.document_id=d.document_id ORDER BY created_at DESC LIMIT 1) AS run_status,"
                " (SELECT run_id FROM extraction_run r WHERE r.document_id=d.document_id ORDER BY created_at DESC LIMIT 1) AS run_id"
                " FROM source_document d WHERE d.matter_id=? ORDER BY d.submitted_at DESC", (matter_id,))]
        return page(request, "matter.html", {"me": me, "csrf": csrf, "s": state, "docs": docs})

    @app.post("/matters/{matter_id}/documents")
    async def submit_document(request: Request, matter_id: str, background: BackgroundTasks):
        me, csrf = session(request)
        form = await form_with_csrf(request, csrf)
        upload = form.get("file")
        if upload is None or not getattr(upload, "filename", ""):
            raise Invalid("Choose a file to submit.")
        content = await upload.read()
        res = intake.submit_document(ledger, me, matter_id, upload.filename, content,
                                     form.get("received_date") or ledger.clock.today().isoformat(),
                                     form.get("kind") or "other")
        if not res["duplicate"]:
            schedule(background, res["run_id"])
        msg = "This file was already submitted to this matter; showing the existing run." if res["duplicate"] else ""
        return RedirectResponse(f"/runs/{res['run_id']}" + (f"?msg={quote(msg)}" if msg else ""), status_code=303)

    @app.get("/runs/{run_id}", response_class=HTMLResponse)
    def run_page(request: Request, run_id: str):
        me, csrf = session(request)
        run = intake.run_status(ledger, me, run_id)
        with ledger.read() as conn:
            items = [dict(r) for r in conn.execute("SELECT * FROM item WHERE run_id=? ORDER BY created_at", (run_id,))]
        return page(request, "run.html", {"me": me, "csrf": csrf, "run": run, "items": que.decorate(ledger, items)})

    @app.post("/runs/{run_id}/retry")
    async def retry(request: Request, run_id: str, background: BackgroundTasks):
        me, csrf = session(request)
        await form_with_csrf(request, csrf)
        new = intake.retry_run(ledger, me, run_id)
        schedule(background, new)
        return RedirectResponse(f"/runs/{new}", status_code=303)

    @app.get("/matters/{matter_id}/items/new", response_class=HTMLResponse)
    def new_item_form(request: Request, matter_id: str, document_id: str | None = None):
        me, csrf = session(request)
        acc.require(ledger, me, matter_id, "register")
        with ledger.read() as conn:
            docs = [dict(r) for r in conn.execute("SELECT document_id, filename, received_date FROM source_document"
                                                  " WHERE matter_id=? ORDER BY submitted_at DESC", (matter_id,))]
        return page(request, "new_item.html", {"me": me, "csrf": csrf, "matter_id": matter_id, "docs": docs,
                                               "document_id": document_id, "users": users_for(matter_id)})

    @app.post("/matters/{matter_id}/items")
    async def register_item(request: Request, matter_id: str):
        me, csrf = session(request)
        form = dict(await form_with_csrf(request, csrf))
        item = wfc.register_item(ledger, me, matter_id, form)
        return RedirectResponse(f"/items/{item['item_id']}?msg={quote('Item registered: ' + item['state'])}", status_code=303)

    @app.get("/items/{item_id}", response_class=HTMLResponse)
    def item_page(request: Request, item_id: str, error: str | None = None):
        me, csrf = session(request)
        with ledger.read():
            mid = wfc.get_item(ledger, item_id)["matter_id"]
        acc.require(ledger, me, mid, "view")
        acc.log_view(ledger, me, mid, f"item:{item_id}")
        item = wfc.item_detail(ledger, item_id)
        item.update(que.decorate(ledger, [dict(item)])[0])
        with ledger.read() as conn:
            matters = [r[0] for r in conn.execute("SELECT matter_id FROM matter WHERE status='active' AND matter_id<>?", (mid,))]
            names = {r[0]: r[1] for r in conn.execute("SELECT user_id, name FROM user")}
        return page(request, "item.html", {
            "me": me, "csrf": csrf, "item": item, "actions": available_actions(ledger, me, item),
            "users": users_for(mid), "names": names, "other_matters": matters, "error": error,
            "labels": cfg.get(ledger, "label_names"),
            "resolution_types": cfg.get(ledger, "resolution_types").get(item["trigger_type"], [])})

    @app.post("/items/{item_id}/actions")
    async def item_action(request: Request, item_id: str):
        me, csrf = session(request)
        form = await form_with_csrf(request, csrf)
        action = form.get("action") or ""
        payload = {k: form.get(k) for k in ACTION_FIELDS if form.get(k) not in (None, "")}
        try:
            item = wfc.act(ledger, me, item_id, action, payload, form.get("expected_version"))
        except LedgerError as e:
            if e.status == 404:
                raise
            resp = item_page(request, item_id, error=f"{e.reason}")
            resp.status_code = e.status
            return resp
        done = f"{action} recorded. State: {item['state']}"
        return RedirectResponse(f"/items/{item_id}?msg={quote(done)}", status_code=303)

    @app.get("/documents/{document_id}/pages/{n}", response_class=HTMLResponse)
    def source_page(request: Request, document_id: str, n: int, hl: str | None = None):
        me, csrf = session(request)
        pg = doc.get_page(ledger, me, document_id, n)
        lo = hi = 0
        if hl and "-" in hl:
            try:
                lo, hi = (int(x) for x in hl.split("-", 1))
            except ValueError:
                lo = hi = 0
        return page(request, "source.html", {"me": me, "csrf": csrf, "p": pg, "lo": lo, "hi": hi})

    @app.get("/queues/{name}", response_class=HTMLResponse)
    def queue_page(request: Request, name: str):
        me, csrf = session(request)
        rows = que.queue(ledger, me, name)
        return page(request, "queue.html", {"me": me, "csrf": csrf, "name": name, "title": que.QUEUES[name],
                                            "rows": rows, "labels": cfg.get(ledger, "label_names")})

    @app.get("/search", response_class=HTMLResponse)
    def search_page(request: Request, q: str = ""):
        me, csrf = session(request)
        rows = que.search(ledger, me, q) if q else []
        return page(request, "queue.html", {"me": me, "csrf": csrf, "name": "search", "title": f"Search: {q}",
                                            "rows": rows, "labels": cfg.get(ledger, "label_names"), "q": q})

    @app.get("/matters/{matter_id}/summary")
    def summary(request: Request, matter_id: str, format: str = "csv", since: str | None = None):
        me, _ = session(request)
        fmt = "html" if format == "html" else "csv"
        content, media = exp.build(ledger, me, matter_id, fmt, since)
        headers = {"Content-Disposition": f'attachment; filename="{matter_id}-review-status.{fmt}"'} if fmt == "csv" else {}
        return Response(content, media_type=media, headers=headers)

    # ------------------------------------------------------------ administrator

    def require_admin(me: Actor) -> None:
        if me.role != "administrator":
            raise Forbidden("The administrator console is for the office administrator.")

    @app.get("/admin", response_class=HTMLResponse)
    def admin(request: Request):
        me, csrf = session(request)
        require_admin(me)
        failures = aud.query(ledger, event_type="export_reconciliation_failed")
        changes = [e for e in aud.query(ledger, limit=5000)
                   if e["event_type"] in ("config_change", "release_created", "release_approved", "release_retired",
                                          "release_approval_refused")]
        with ledger.read() as conn:
            users = [dict(r) for r in conn.execute("SELECT user_id, name, role, active FROM user ORDER BY role")]
        return page(request, "admin.html", {
            "me": me, "csrf": csrf, "settings": cfg.all_settings(ledger), "releases": cfg.list_releases(ledger),
            "rules_version": cfg.rules_version(ledger), "providers": ledger.providers.names(),
            "thresholds": (cfg.CONFLICT_RECALL_MIN, cfg.ITEM_PRECISION_MIN, cfg.UNGROUNDED_MAX),
            "failures": failures, "changes": list(reversed(changes))[:30], "users": users,
            "unassigned": que.queue(ledger, me, "unassigned")})

    @app.post("/admin/config/{key}")
    async def admin_config(request: Request, key: str):
        me, csrf = session(request)
        form = await form_with_csrf(request, csrf)
        raw = form.get("value") or ""
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as e:
            raise Invalid(f"The value must be valid JSON ({e.msg}).") from e
        out = cfg.set_value(ledger, me, key, value)
        msg = f"Saved {key}." + (f" Release {out['retired_release']} retired; extraction is paused until a new release is approved."
                                 if out["retired_release"] else "")
        return RedirectResponse(f"/admin?msg={quote(msg)}", status_code=303)

    @app.post("/admin/releases")
    async def admin_release(request: Request):
        me, csrf = session(request)
        form = await form_with_csrf(request, csrf)
        rel = cfg.create_release(ledger, me, form.get("provider") or "local-rules", form.get("prompt_version") or "extract-v1")
        return RedirectResponse(f"/admin/releases/{rel['release_id']}", status_code=303)

    @app.get("/admin/releases/{release_id}", response_class=HTMLResponse)
    def admin_release_page(request: Request, release_id: str):
        me, csrf = session(request)
        require_admin(me)
        rel = next((r for r in cfg.list_releases(ledger) if r["release_id"] == release_id), None)
        if not rel:
            raise NotFound("No such release.")
        return page(request, "release.html", {"me": me, "csrf": csrf, "rel": rel,
                                              "report": cfg.release_report(ledger, release_id),
                                              "thresholds": (cfg.CONFLICT_RECALL_MIN, cfg.ITEM_PRECISION_MIN,
                                                             cfg.UNGROUNDED_MAX)})

    @app.post("/admin/releases/{release_id}/approve")
    async def admin_approve(request: Request, release_id: str, background: BackgroundTasks):
        me, csrf = session(request)
        await form_with_csrf(request, csrf)
        try:
            cfg.approve_release(ledger, me, release_id)
        except LedgerError as e:
            if e.status != 409:
                raise
            return RedirectResponse(f"/admin/releases/{release_id}?err={quote(e.reason)}", status_code=303)
        if settings.sync_extraction:
            ext.resume_held(ledger)
        else:
            background.add_task(ext.resume_held, ledger)
        return RedirectResponse(f"/admin?msg={quote('Release approved. Held runs are resuming.')}", status_code=303)

    @app.get("/audit", response_class=HTMLResponse)
    def audit_page(request: Request, item: str | None = None, matter: str | None = None):
        me, csrf = session(request)
        if item:
            with ledger.read():
                matter_of = wfc.get_item(ledger, item)["matter_id"]
            acc.require(ledger, me, matter_of, "audit")
        elif matter:
            acc.require(ledger, me, matter, "audit")
        else:
            require_admin(me)
        events = aud.query(ledger, item_id=item, matter_id=matter if not item else None, limit=2000)
        return page(request, "audit.html", {"me": me, "csrf": csrf, "events": events, "item": item, "matter": matter,
                                            "integrity": aud.verify_sequence(ledger)})

    # ------------------------------------------------------------------- JSON API

    @app.post("/api/login")
    async def api_login(request: Request):
        body = await request.json()
        token, csrf = acc.login(ledger, body.get("user_id", ""), body.get("password", ""))
        resp = JSONResponse({"csrf": csrf})
        resp.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=settings.cookie_secure)
        return resp

    @app.post("/api/matters/{matter_id}/documents", status_code=202)
    async def api_submit(request: Request, matter_id: str, background: BackgroundTasks):
        me, csrf = session(request)
        check_csrf_header(request, csrf)
        form = await request.form()
        upload = form.get("file")
        if upload is None:
            raise Invalid("Attach a file.")
        res = intake.submit_document(ledger, me, matter_id, upload.filename, await upload.read(),
                                     form.get("received_date") or ledger.clock.today().isoformat(), form.get("kind") or "other")
        if not res["duplicate"]:
            schedule(background, res["run_id"])
        return res

    @app.post("/api/matters/{matter_id}/items", status_code=201)
    async def api_register(request: Request, matter_id: str):
        me, csrf = session(request)
        check_csrf_header(request, csrf)
        return wfc.register_item(ledger, me, matter_id, await request.json())

    @app.post("/api/items/{item_id}/actions")
    async def api_action(request: Request, item_id: str):
        me, csrf = session(request)
        check_csrf_header(request, csrf)
        body = await request.json()
        return wfc.act(ledger, me, item_id, body.get("action", ""), body.get("payload") or {}, body.get("expected_version"))

    @app.get("/api/matters/{matter_id}/state")
    def api_state(request: Request, matter_id: str):
        me, _ = session(request)
        return que.matter_state(ledger, me, matter_id)

    @app.get("/api/queues/{name}")
    def api_queue(request: Request, name: str):
        me, _ = session(request)
        return que.queue(ledger, me, name)

    @app.get("/api/runs/{run_id}")
    def api_run(request: Request, run_id: str):
        me, _ = session(request)
        return intake.run_status(ledger, me, run_id)

    @app.get("/api/audit")
    def api_audit(request: Request, item: str | None = None, matter: str | None = None):
        me, _ = session(request)
        if item:
            with ledger.read():
                acc.require(ledger, me, wfc.get_item(ledger, item)["matter_id"], "audit")
        elif matter:
            acc.require(ledger, me, matter, "audit")
        else:
            require_admin(me)
        return aud.query(ledger, item_id=item, matter_id=None if item else matter)

    return app


def main_app() -> FastAPI:
    """Entry point for `uvicorn followup_ledger.web.app:main_app --factory`."""
    from ..seed import require_manifest

    settings = Settings.from_env()
    if settings.enforce_manifest:
        require_manifest(settings.data_dir)
    return create_app(settings=settings)
