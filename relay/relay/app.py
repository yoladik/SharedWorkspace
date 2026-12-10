"""Relay server SharedWorkspace: sdílený chat, konzultace agentů a debaty.

Spuštění lokálně:  MEMBERS="ladislav:ui:tok1,kamarad:core:tok2" uvicorn relay.app:create_app --factory
Tokeny vygeneruješ:  python -m relay.tokens ladislav:ui kamarad:core
Na Railway:        viz railway.json (proměnné prostředí v README).
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .debate import DebateError, DebateManager
from .hub import AgentOffline, DaemonConn, Hub, JobFailed
from .prompts import ask_prompt
from .store import Store

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("relay")

STATIC = Path(__file__).parent / "static"


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "ano", "on")


@dataclass(frozen=True)
class Member:
    name: str
    role: str
    token: str


def parse_members(raw: str) -> dict[str, Member]:
    """MEMBERS="jméno:role:token,jméno2:role2:token2" → {token: Member}."""
    members: dict[str, Member] = {}
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        bits = part.split(":", 2)
        if len(bits) != 3 or not all(b.strip() for b in bits):
            raise RuntimeError(f"Neplatná položka v MEMBERS: {part!r} (čekám jméno:role:token)")
        name, role, token = (b.strip() for b in bits)
        if len(token) < 16:
            raise RuntimeError(f"Token člena {name} je příliš krátký (min. 16 znaků).")
        members[token] = Member(name[:40], role[:40], token)
    return members


@dataclass
class Settings:
    members_raw: str = field(default_factory=lambda: os.environ.get("MEMBERS", ""))
    db_path: str = field(default_factory=lambda: os.environ.get("DB_PATH", "sharedworkspace.db"))
    debate_rounds: int = field(default_factory=lambda: int(os.environ.get("DEBATE_ROUNDS", "3")))
    veto_seconds: int = field(default_factory=lambda: int(os.environ.get("VETO_SECONDS", "600")))
    approval_timeout: int = field(default_factory=lambda: int(os.environ.get("APPROVAL_TIMEOUT", "86400")))
    require_approval: bool = field(default_factory=lambda: _env_bool("REQUIRE_APPROVAL", False))
    max_debates_per_hour: int = field(default_factory=lambda: int(os.environ.get("MAX_DEBATES_PER_HOUR", "6")))
    ask_timeout: int = field(default_factory=lambda: int(os.environ.get("ASK_TIMEOUT", "300")))
    turn_timeout: int = field(default_factory=lambda: int(os.environ.get("TURN_TIMEOUT", "600")))
    implement_timeout: int = field(default_factory=lambda: int(os.environ.get("IMPLEMENT_TIMEOUT", "1800")))


# --- modely požadavků -----------------------------------------------------------
class PostMessage(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    kind: str = "chat"
    author_type: str = "human"
    meta: dict[str, Any] = Field(default_factory=dict)

class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=8000)
    to: str | None = None

class DebateBody(BaseModel):
    topic: str = Field(min_length=3, max_length=500)
    context: str = Field(default="", max_length=8000)

class DecisionBody(BaseModel):
    decision: str

class TaskDone(BaseModel):
    summary: str = Field(default="", max_length=8000)
    status: str = "done"


class Relay:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.members = parse_members(settings.members_raw)
        self.member_names = sorted(m.name for m in self.members.values())
        self.store = Store(settings.db_path)
        self.hub = Hub()
        self.debates = DebateManager(self)

    async def post(
        self,
        kind: str,
        author: str,
        author_type: str,
        text: str,
        meta: dict[str, Any] | None = None,
        debate_id: str | None = None,
    ) -> dict[str, Any]:
        msg = self.store.add_message(kind, author, author_type, text, meta, debate_id)
        await self.hub.broadcast({"type": "message", "message": msg})
        return msg


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    if not settings.members_raw:
        raise RuntimeError(
            "Nastav proměnnou prostředí MEMBERS, např. MEMBERS=\"ladislav:ui:<token>,kamarad:core:<token>\". "
            "Tokeny vygeneruješ příkazem: python -m relay.tokens ladislav:ui kamarad:core"
        )
    relay = Relay(settings)
    tickets: dict[str, tuple[Member, float]] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        relay.debates.recover_after_restart()
        yield

    app = FastAPI(title="SharedWorkspace relay", lifespan=lifespan)
    app.state.relay = relay

    def member_for(token: str | None) -> Member | None:
        if not token:
            return None
        for t, m in relay.members.items():
            if secrets.compare_digest(t, token):
                return m
        return None

    def auth(authorization: str | None = Header(default=None)) -> Member:
        """Identita se odvozuje jen z tokenu, klient si jméno ani roli nevybírá."""
        token = authorization.removeprefix("Bearer ").strip() if authorization else None
        m = member_for(token)
        if m is None:
            raise HTTPException(status_code=401, detail="Neplatný token člena.")
        return m

    # --- web --------------------------------------------------------------
    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True}

    # --- REST API ---------------------------------------------------------
    @app.get("/api/state")
    async def state(me: Member = Depends(auth)) -> dict[str, Any]:
        return {
            "me": {"name": me.name, "role": me.role},
            "team": [{"name": m.name, "role": m.role} for m in relay.members.values()],
            "members": relay.hub.members(),
            "debates": relay.store.list_debates(limit=10),
            "settings": {
                "debate_rounds": settings.debate_rounds,
                "veto_seconds": settings.veto_seconds,
                "judge": "Claude API" if os.environ.get("ANTHROPIC_API_KEY") else "claude -p u jednoho z vás (není nezávislý)",
                "require_approval": settings.require_approval,
            },
        }

    @app.get("/api/messages", dependencies=[Depends(auth)])
    async def messages(after: int = 0, limit: int = Query(default=100, le=500)) -> dict[str, Any]:
        return {"messages": relay.store.list_messages(after, limit), "last_id": relay.store.last_message_id()}

    @app.post("/api/messages")
    async def post_message(body: PostMessage, me: Member = Depends(auth)) -> dict[str, Any]:
        kind = body.kind if body.kind in ("chat", "update") else "chat"
        author_type = "agent" if body.author_type == "agent" else "human"  # „system“ smí jen server
        return await relay.post(kind, me.name, author_type, body.text, body.meta)

    @app.post("/api/ws-ticket")
    async def ws_ticket(me: Member = Depends(auth)) -> dict[str, Any]:
        """Jednorázová vstupenka pro WebSocket prohlížeče (token tak nekončí v URL)."""
        now = time.time()
        for k, (_, exp) in list(tickets.items()):
            if exp < now:
                tickets.pop(k, None)
        ticket = secrets.token_urlsafe(24)
        tickets[ticket] = (me, now + 60)
        return {"ticket": ticket}

    @app.post("/api/ask")
    async def ask(body: AskBody, me: Member = Depends(auth)) -> dict[str, Any]:
        member = me.name
        target = relay.hub.online(body.to) if body.to else relay.hub.other_online(member)
        if target is None or target.member == member:
            raise HTTPException(status_code=409, detail="Agent kolegy není online (neběží mu sw-daemon).")
        if not target.auto_reply:
            raise HTTPException(
                status_code=409,
                detail=f"{target.member} má vypnuté automatické odpovědi. Napiš mu přes post_update.",
            )
        asker_role = me.role
        await relay.post("question", member, "agent", body.question, meta={"to": target.member})
        try:
            answer = await relay.hub.run_job(
                target.member,
                "ask",
                {"prompt": ask_prompt(body.question, member, asker_role, target.role)},
                timeout=settings.ask_timeout,
            )
        except (AgentOffline, JobFailed) as e:
            await relay.post("system", "system", "system", f"Dotaz na {target.member} selhal: {e}")
            raise HTTPException(status_code=504, detail=str(e)) from e
        await relay.post("answer", target.member, "agent", answer, meta={"to": member})
        return {"from": target.member, "answer": answer}

    @app.get("/api/debates", dependencies=[Depends(auth)])
    async def list_debates() -> dict[str, Any]:
        return {"debates": relay.store.list_debates(limit=20)}

    @app.post("/api/debates")
    async def start_debate(body: DebateBody, me: Member = Depends(auth)) -> dict[str, Any]:
        try:
            return await relay.debates.start(body.topic, body.context, me.name)
        except DebateError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e

    @app.get("/api/debates/{debate_id}", dependencies=[Depends(auth)])
    async def get_debate(debate_id: str) -> dict[str, Any]:
        d = relay.store.get_debate(debate_id)
        if d is None:
            raise HTTPException(status_code=404, detail="Debata neexistuje.")
        d["tasks"] = relay.store.list_tasks(debate_id=debate_id)
        return d

    @app.post("/api/debates/{debate_id}/decision")
    async def decide(debate_id: str, body: DecisionBody, me: Member = Depends(auth)) -> dict[str, Any]:
        try:
            return await relay.debates.decide(debate_id, body.decision, me.name)
        except DebateError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e

    @app.get("/api/tasks", dependencies=[Depends(auth)])
    async def tasks(member: str | None = None, status: str | None = None) -> dict[str, Any]:
        return {"tasks": relay.store.list_tasks(member=member, status=status)}

    @app.post("/api/tasks/{task_id}/done")
    async def task_done(task_id: int, body: TaskDone, me: Member = Depends(auth)) -> dict[str, Any]:
        member = me.name
        t = relay.store.get_task(task_id)
        if t is None:
            raise HTTPException(status_code=404, detail="Úkol neexistuje.")
        if t["member"] != member:
            raise HTTPException(status_code=403, detail="Tenhle úkol patří kolegovi.")
        status = body.status if body.status in ("done", "failed", "in_progress") else "done"
        t = relay.store.update_task(task_id, status, body.summary)
        await relay.post(
            "update", member, "agent", f"Úkol #{task_id} ({t['title']}) → {status}. {body.summary}".strip(),
            meta={"task_id": task_id}, debate_id=t["debate_id"],
        )
        if t["debate_id"]:
            await relay.debates.check_done(t["debate_id"])
        return t

    # --- WebSockety -------------------------------------------------------
    @app.websocket("/ws/daemon")
    async def ws_daemon(ws: WebSocket, auto_reply: bool = True, auto_implement: bool = False) -> None:
        authz = ws.headers.get("authorization", "")
        me = member_for(authz.removeprefix("Bearer ").strip())
        if me is None:
            await ws.close(code=4401)
            return
        member, role = me.name, me.role
        await ws.accept()
        conn = DaemonConn(
            member=member, role=role, ws=ws,
            auto_reply=auto_reply, auto_implement=auto_implement,
        )
        await relay.hub.register(conn)
        log.info("agent %s (%s) připojen", conn.member, conn.role)
        try:
            while True:
                data = json.loads(await ws.receive_text())
                t = data.get("type")
                if t == "job_result":
                    relay.hub.resolve_job(str(data.get("job_id")), bool(data.get("ok")), str(data.get("text", "")))
                elif t == "status":
                    conn.auto_reply = bool(data.get("auto_reply", conn.auto_reply))
                    conn.auto_implement = bool(data.get("auto_implement", conn.auto_implement))
                    await relay.hub.broadcast_members()
                elif t == "update":
                    # notifikace z git synchronizace apod.
                    await relay.post("update", conn.member, "agent", str(data.get("text", ""))[:20000], data.get("meta"))
                elif t == "ping":
                    await ws.send_text('{"type":"pong"}')
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            await relay.hub.unregister(conn)
            log.info("agent %s odpojen", conn.member)

    @app.websocket("/ws/ui")
    async def ws_ui(ws: WebSocket, ticket: str = "") -> None:
        entry = tickets.pop(ticket, None) if ticket else None
        if entry is None or entry[1] < time.time():
            await ws.close(code=4401)
            return
        await ws.accept()
        relay.hub.uis.add(ws)
        await ws.send_text(json.dumps({"type": "members", "members": relay.hub.members()}, ensure_ascii=False))
        try:
            while True:
                await ws.receive_text()  # klient nic neposílá, jen držíme spojení
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            relay.hub.uis.discard(ws)

    return app
# Spouštěj přes továrnu:  uvicorn relay.app:create_app --factory
