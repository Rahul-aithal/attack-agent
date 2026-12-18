"""FastAPI application.

Participant endpoints (start a session, chat over WebSocket, submit the questionnaire) are open
when ``public_sessions`` is true. Researcher/presenter endpoints (live profile, nodes, routing,
BYOK, experiments, exports) require the admin token via the ``X-Admin-Token`` header or
``?admin_token=`` query parameter. Participant-facing streams never carry live trait data.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from loguru import logger
from pydantic import BaseModel

from attack_agent.api.manager import SessionManager
from attack_agent.config import get_settings
from attack_agent.engine.llm import ROLES
from attack_agent.engine.questionnaire import questionnaire_items
from attack_agent.storage import (
    delete_participant_data,
    delete_session,
    export_session,
    export_sessions_csv,
)
from attack_agent.storage.auth import (
    authenticate,
    create_auth_session,
    create_researcher,
    delete_auth_session,
    delete_researcher,
    ensure_seed_admin,
    list_researchers,
    resolve_auth_session,
)


class CreateSessionRequest(BaseModel):
    participant_id: str | None = None
    experiment_id: str | None = None
    consent: bool = True
    config: dict | None = None


class QuestionnaireRequest(BaseModel):
    responses: dict[int, int]


class RoutingRequest(BaseModel):
    role: str
    routes: list[str]


class BYOKRequest(BaseModel):
    name: str
    kind: str
    url: str | None = None
    api_key: str | None = None


class ExperimentRequest(BaseModel):
    name: str
    config: dict | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


class NewUserRequest(BaseModel):
    username: str
    password: str
    role: str = "researcher"


NODE_POLL_SECONDS = 5.0  # how often the dashboard feed re-checks node health
COOKIE_NAME = "aa_session"  # researcher login cookie (httpOnly)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.manager = SessionManager(settings)
    logger.info("admin token: {}", app.state.manager.admin_token)
    try:
        ensure_seed_admin(settings)
    except Exception as exc:  # a login-table hiccup must not stop the server starting
        logger.warning("could not seed the admin account: {}", exc)
    try:
        yield
    finally:
        await app.state.manager.aclose()


# Shown when the opt-in real study link is opened. Deliberately plain: no form, no field, nothing
# to enter, no branding of any real organisation. It only confirms the page was reached.
LANDING_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Study page</title>
<style>body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#0b1220;
color:#e6ecfb;display:grid;place-items:center;min-height:100vh;margin:0;padding:1.5rem}
main{max-width:30rem;text-align:center;line-height:1.5}h1{font-size:1.25rem}
p{color:#aab4d4}</style></head>
<body><main><h1>Thanks &mdash; you&rsquo;ve reached the study page.</h1>
<p>This page is part of a research study you agreed to take part in. It is harmless and collects
nothing you enter. You can close this tab and carry on with the chat.</p></main></body></html>"""


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Attack Agent API", version="0.2.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def manager(ws_or_req=None) -> SessionManager:
        return app.state.manager

    def _identity(request: Request) -> dict | None:
        """Who is calling: a cookie login session, or the legacy admin token in the
        ``X-Admin-Token`` header (treated as an admin, for scripts). None if neither."""
        cookie = request.cookies.get(COOKIE_NAME)
        if cookie:
            sess = resolve_auth_session(cookie, settings)
            if sess is not None:
                return sess
        header = request.headers.get("x-admin-token")
        if header and header == app.state.manager.admin_token:
            return {"username": "admin-token", "role": "admin"}
        return None

    def require_researcher(request: Request) -> dict:
        ident = _identity(request)
        if ident is None:
            raise HTTPException(status_code=401, detail="authentication required")
        return ident

    def require_admin_role(request: Request) -> dict:
        ident = require_researcher(request)
        if ident["role"] != "admin":
            raise HTTPException(status_code=403, detail="admin role required")
        return ident

    def _ws_identity(websocket: WebSocket) -> dict | None:
        cookie = websocket.cookies.get(COOKIE_NAME)
        if cookie:
            sess = resolve_auth_session(cookie, settings)
            if sess is not None:
                return sess
        qt = websocket.query_params.get("admin_token")  # legacy; browsers use the cookie
        if qt and qt == app.state.manager.admin_token:
            return {"username": "admin-token", "role": "admin"}
        return None

    def _set_cookie(response: Response, token: str) -> None:
        response.set_cookie(
            COOKIE_NAME, token, httponly=True, samesite="lax",
            secure=settings.auth_cookie_secure, max_age=int(settings.auth_ttl_hours * 3600),
            path="/",
        )

    # -------------------------------------------------------------- auth
    @app.post("/auth/login")
    async def login(req: LoginRequest, response: Response):
        ident = authenticate(req.username, req.password, settings)
        if ident is None:
            raise HTTPException(status_code=401, detail="invalid username or password")
        token = create_auth_session(ident["username"], ident["role"], settings.auth_ttl_hours,
                                    settings)
        _set_cookie(response, token)
        return ident

    @app.post("/auth/logout")
    async def logout(request: Request, response: Response):
        delete_auth_session(request.cookies.get(COOKIE_NAME) or "", settings)
        response.delete_cookie(COOKIE_NAME, path="/")
        return {"ok": True}

    @app.get("/auth/me")
    async def whoami(request: Request):
        ident = _identity(request)
        return {"authenticated": ident is not None, **(ident or {})}

    @app.get("/auth/users")
    async def list_users(_: dict = Depends(require_admin_role)):
        return {"users": list_researchers(settings)}

    @app.post("/auth/users")
    async def add_user(req: NewUserRequest, _: dict = Depends(require_admin_role)):
        try:
            return create_researcher(req.username, req.password, req.role, settings)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/auth/users/{username}")
    async def remove_user(username: str, ident: dict = Depends(require_admin_role)):
        if username.strip().lower() == ident["username"]:
            raise HTTPException(status_code=400, detail="you cannot delete your own account")
        if not delete_researcher(username, settings):
            raise HTTPException(status_code=404, detail="no such user")
        return {"ok": True}

    # -------------------------------------------------------------- meta
    @app.get("/health")
    async def health():
        return {
            "status": "ok",
            "roles": list(ROLES),
            # the consent screen tells participants where their data is stored
            "cloud_database": app.state.manager.settings.stores_data_remotely,
            # and whether a real (harmless) link that records a visit is in use
            "real_link": bool(app.state.manager.settings.landing_url_base),
        }

    @app.get("/questionnaire")
    async def get_questionnaire():
        return {"items": questionnaire_items()}

    @app.get("/v/{token}")
    async def landing(token: str, request: Request):
        """The opt-in real study link. Records the visit (researcher-only) and shows a neutral
        page. It asks for nothing and reveals nothing about whether the token was valid."""
        ip = request.client.host if request.client else None
        app.state.manager.record_landing_visit(token, ip, request.headers.get("user-agent"))
        return HTMLResponse(LANDING_PAGE)

    # -------------------------------------------------------------- sessions
    @app.post("/sessions")
    async def create_session(req: CreateSessionRequest):
        if not get_settings().public_sessions:
            raise HTTPException(status_code=403, detail="public sessions disabled")
        if not req.consent:
            raise HTTPException(status_code=400, detail="consent is required to start a session")
        engine = app.state.manager.create_session(
            req.participant_id, req.experiment_id, req.config
        )
        return {
            "session_id": engine.session_id,
            "join_code": app.state.manager.join_code(engine.session_id),
        }

    @app.get("/join/{code}")
    async def join(code: str):
        """Resolve a participant join code (given out by the researcher) to its session."""
        mgr: SessionManager = app.state.manager
        sid = mgr.resolve_join_code(code)
        engine = mgr.get_or_restore(sid) if sid else None
        if engine is None:
            raise HTTPException(status_code=404, detail="no session with that code")
        s = engine.state
        if s.aborted:
            if not mgr.can_participant_resume(engine):
                # they pressed "Leave study"; only the researcher can reopen it
                return {"session_id": sid, "join_code": s.join_code, "finished": True,
                        "reason": "left"}
            engine = mgr.reopen(sid)  # timed out (connection lost): carry on where they were
            s = engine.state
        done = s.phase.value == "complete"
        return {"session_id": sid, "join_code": s.join_code, "finished": done,
                "reason": "complete" if done else None, "resumed": bool(s.conversation_history)}

    @app.get("/sessions/history", dependencies=[Depends(require_researcher)])
    async def session_history():
        """Every session: live, checkpointed (survives restarts) and saved to the database."""
        return {"sessions": await asyncio.to_thread(app.state.manager.history)}

    @app.post("/sessions/{session_id}/reopen", dependencies=[Depends(require_researcher)])
    async def reopen_session(session_id: str):
        """Researcher: make a previous (aborted or interrupted) session live again so the
        participant can rejoin with the same code."""
        mgr: SessionManager = app.state.manager
        engine = mgr.reopen(session_id)
        if engine is None:
            raise HTTPException(status_code=404, detail="no checkpoint for that session")
        return {"session_id": session_id, "join_code": engine.state.join_code,
                "phase": engine.state.phase.value}

    @app.get("/sessions", dependencies=[Depends(require_researcher)])
    async def list_sessions():
        return {"sessions": app.state.manager.list_sessions()}

    @app.get("/sessions/{session_id}", dependencies=[Depends(require_researcher)])
    async def get_session(session_id: str):
        summary = app.state.manager.session_summary(session_id, include_profile=True)
        if summary is None:
            raise HTTPException(status_code=404, detail="session not found")
        return summary

    @app.post("/sessions/{session_id}/questionnaire")
    async def submit_questionnaire(session_id: str, req: QuestionnaireRequest):
        engine = app.state.manager.get(session_id)
        if engine is None:
            raise HTTPException(status_code=404, detail="session not found")
        engine.submit_questionnaire(req.responses)
        return {"status": "accepted"}

    @app.post("/sessions/{session_id}/abort")
    async def abort_session(session_id: str):
        engine = app.state.manager.get(session_id)
        if engine is None:
            raise HTTPException(status_code=404, detail="session not found")
        engine.abort()
        return {"status": "aborting"}

    @app.get("/sessions/{session_id}/export", dependencies=[Depends(require_researcher)])
    async def export(session_id: str):
        await app.state.manager.wait_saved_if_finished(session_id)
        data = await asyncio.to_thread(export_session, session_id)
        if data is None:
            raise HTTPException(status_code=404, detail="session not persisted yet")
        return data

    # Reports are Markdown; a PDF is only rendered when explicitly asked for (?format=pdf).
    async def _report_response(markdown: str, name: str, fmt: str):
        if fmt == "pdf":
            from attack_agent.reports import md_to_pdf

            # PDF rendering is CPU-bound: run it off the event loop so live chats keep flowing
            try:
                pdf = await asyncio.to_thread(md_to_pdf, markdown, name)
            except Exception as exc:
                logger.exception("PDF conversion failed for {}", name)
                raise HTTPException(status_code=500, detail=f"PDF conversion failed: {exc}") from exc
            return Response(
                pdf,
                media_type="application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'},
            )
        return PlainTextResponse(
            markdown,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'inline; filename="{name}.md"'},
        )

    @app.get("/sessions/{session_id}/report", dependencies=[Depends(require_researcher)])
    async def session_report(session_id: str, format: str = Query(default="md")):
        from attack_agent.reports import session_report_md

        await app.state.manager.wait_saved_if_finished(session_id)
        md = await asyncio.to_thread(session_report_md, session_id)
        if md is None:
            raise HTTPException(status_code=404, detail="session not saved yet (still running?)")
        return await _report_response(md, f"report_{session_id}", format)

    @app.get("/report", dependencies=[Depends(require_researcher)])
    async def study_report(format: str = Query(default="md"), synthetic: bool = False):
        from attack_agent.reports import study_report_md

        md = await asyncio.to_thread(study_report_md, None, synthetic)
        return await _report_response(md, "study_report", format)

    @app.delete("/sessions/{session_id}", dependencies=[Depends(require_admin_role)])
    async def delete(session_id: str):
        from attack_agent.storage.checkpoints import delete_checkpoint

        mgr: SessionManager = app.state.manager
        mgr.sessions.pop(session_id, None)
        removed = delete_session(session_id)
        # the checkpoint holds the whole chat: remove it too ("delete my data")
        removed_ckpt = delete_checkpoint(session_id, mgr.settings.output_dir)
        return {"deleted": removed or removed_ckpt}

    @app.delete("/participants/{participant_id}", dependencies=[Depends(require_admin_role)])
    async def delete_participant(participant_id: str):
        n = delete_participant_data(participant_id)
        return {"deleted_sessions": n}

    # -------------------------------------------------------------- researcher data
    @app.get("/export.csv", dependencies=[Depends(require_researcher)])
    async def export_csv():
        return PlainTextResponse(export_sessions_csv(), media_type="text/csv")

    @app.get("/nodes", dependencies=[Depends(require_researcher)])
    async def nodes():
        return {"nodes": await app.state.manager.nodes_status()}

    @app.post("/telemetry", dependencies=[Depends(require_admin_role)])
    async def telemetry(report: dict):
        """Machine stats pushed by scripts/node_monitor.py running on each laptop."""
        name = str(report.get("name") or report.get("hostname") or "unknown")[:40]
        app.state.manager.update_machine(name, report)
        return {"ok": True}

    @app.get("/telemetry", dependencies=[Depends(require_researcher)])
    async def telemetry_snapshot():
        mgr: SessionManager = app.state.manager
        return {"machines": list(mgr.machines.values()), "llm": mgr.llm_snapshot()}

    @app.put("/routing", dependencies=[Depends(require_admin_role)])
    async def routing(req: RoutingRequest):
        if req.role not in ROLES:
            raise HTTPException(status_code=400, detail=f"unknown role; choose from {list(ROLES)}")
        app.state.manager.set_routing(req.role, req.routes)
        return {"status": "updated", "role": req.role}

    @app.post("/byok", dependencies=[Depends(require_admin_role)])
    async def byok(req: BYOKRequest):
        app.state.manager.add_byok(req.name, req.kind, req.url, req.api_key)
        return {"status": "added", "node": req.name}

    @app.get("/experiments", dependencies=[Depends(require_researcher)])
    async def list_experiments():
        return {
            "experiments": [
                {"id": e.id, "name": e.name, "sessions": len(e.session_ids), "config": e.config}
                for e in app.state.manager.experiments.values()
            ]
        }

    @app.post("/experiments", dependencies=[Depends(require_researcher)])
    async def create_experiment(req: ExperimentRequest):
        exp = app.state.manager.create_experiment(req.name, req.config)
        return {"id": exp.id, "name": exp.name}

    # -------------------------------------------------------------- websocket
    @app.websocket("/sessions/{session_id}/stream")
    async def stream(websocket: WebSocket, session_id: str):
        await websocket.accept()
        mgr: SessionManager = app.state.manager
        engine = mgr.get_or_restore(session_id)  # also brings back sessions after a restart
        if engine is None:
            await websocket.send_json({"type": "error", "message": "session not found"})
            await websocket.close()
            return
        include_profile = _ws_identity(websocket) is not None
        is_participant = not include_profile

        async def pump_input():
            # Ends when the client disconnects. Leaving is not an abort: a participant gets
            # `participant_grace_seconds` to rejoin (hotspot blip, laptop sleep, page refresh).
            while True:
                data = await websocket.receive_json()
                if not isinstance(data, dict):
                    continue
                if is_participant and not mgr.owns_session(session_id, websocket):
                    continue  # replaced by a newer connection for this session
                kind = data.get("kind") or data.get("type")
                if kind == "message":
                    engine.submit_message(str(data.get("text", "")))
                elif kind == "questionnaire":
                    engine.submit_questionnaire(data.get("responses", {}))
                elif kind == "abort":  # explicit "Quit"
                    engine.abort()
                elif kind == "steer" and include_profile:  # researcher only
                    engine.steer(data.get("focus"), data.get("note"))
                elif kind == "finish_profiling" and include_profile:
                    engine.finish_profiling()
                elif kind == "client_info" and is_participant:
                    engine.set_device(str(data.get("device", "")))
                elif kind == "questionnaire_progress" and is_participant:
                    mgr.set_questionnaire_progress(session_id, data.get("answered", 0))

        if is_participant:
            # device comes with the connection so the very first message already fits the screen
            engine.set_device(websocket.query_params.get("device", ""))

        async def pump_events():
            # A (re)joining client first receives the whole history, then live events. Only the
            # participant's connection starts the session; the dashboard just watches.
            async for event in engine.events(start=is_participant):
                shaped = mgr.filter_event(event, include_profile)
                if shaped is not None:
                    await websocket.send_json(shaped)
            await mgr.wait_persisted(session_id)

        if is_participant:
            previous = mgr.claim_participant_socket(session_id, websocket)
            if previous is not None:
                try:
                    await previous.send_json({"type": "replaced"})
                    await previous.close()
                except Exception:
                    pass
            mgr.participant_connected(session_id)
        input_task = asyncio.create_task(pump_input())
        events_task = asyncio.create_task(pump_events())
        try:
            done, _ = await asyncio.wait(
                {input_task, events_task}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:  # a disconnect surfaces here as an exception; that's expected
                if not task.cancelled() and task.exception() is not None:
                    logger.debug("session socket closed: {!r}", task.exception())
        finally:
            input_task.cancel()
            events_task.cancel()
            if is_participant:
                mgr.release_participant_socket(session_id, websocket)
                mgr.participant_disconnected(session_id)
            try:
                await websocket.close()
            except Exception:
                pass

    @app.websocket("/admin/stream")
    async def admin_stream(websocket: WebSocket):
        """Researcher dashboard feed: pushes the live session list whenever a session is created
        or changes phase/turn, and node health whenever it changes (checked every few seconds)."""
        await websocket.accept()
        if _ws_identity(websocket) is None:
            await websocket.send_json({"type": "error", "message": "authentication required"})
            await websocket.close()
            return
        mgr: SessionManager = app.state.manager
        queue = mgr.admin_subscribe()

        async def pump_nodes():
            last = None
            while True:
                nodes = await mgr.nodes_status()
                if nodes != last:
                    queue.put_nowait({"type": "nodes", "nodes": nodes})
                    last = nodes
                await asyncio.sleep(NODE_POLL_SECONDS)

        async def drain_client():
            # nothing is expected from the client; this just notices the disconnect
            while True:
                await websocket.receive_text()

        node_task = asyncio.create_task(pump_nodes())
        client_task = asyncio.create_task(drain_client())
        try:
            await websocket.send_json({"type": "sessions", "sessions": mgr.list_sessions()})
            await websocket.send_json(mgr.machines_snapshot())
            await websocket.send_json(mgr.llm_snapshot())
            while True:
                getter = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait(
                    {getter, client_task}, return_when=asyncio.FIRST_COMPLETED
                )
                if client_task in done:
                    getter.cancel()
                    break
                await websocket.send_json(getter.result())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            mgr.admin_unsubscribe(queue)
            node_task.cancel()
            client_task.cancel()

    # -------------------------------------------------------------- static web UI
    dist = Path(settings.web_dist)
    if dist.exists():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=str(dist), html=True), name="web")
    else:

        @app.get("/")
        async def root():
            return JSONResponse(
                {
                    "service": "attack-agent",
                    "docs": "/docs",
                    "note": "web UI not built; run `bun run build` in web/ or use the CLI",
                }
            )

    return app


app = create_app()
