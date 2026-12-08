"""Správa připojení: démoni (agenti členů týmu) a webové prohlížeče."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket

log = logging.getLogger("relay.hub")


class AgentOffline(Exception):
    """Cílový agent není připojený."""


class JobFailed(Exception):
    """Agent úlohu nedokončil."""


@dataclass
class DaemonConn:
    member: str
    role: str
    ws: WebSocket
    auto_reply: bool = True
    auto_implement: bool = False
    busy: int = 0
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def public(self) -> dict[str, Any]:
        return {
            "member": self.member,
            "role": self.role,
            "online": True,
            "auto_reply": self.auto_reply,
            "auto_implement": self.auto_implement,
            "busy": self.busy,
        }


class Hub:
    def __init__(self) -> None:
        self.daemons: dict[str, DaemonConn] = {}
        self.uis: set[WebSocket] = set()
        self._pending: dict[str, asyncio.Future[str]] = {}

    # --- prohlížeče -------------------------------------------------------
    async def broadcast(self, event: dict[str, Any]) -> None:
        data = json.dumps(event, ensure_ascii=False)
        dead = []
        for ws in list(self.uis):
            try:
                await ws.send_text(data)
            except Exception:  # odpojený prohlížeč
                dead.append(ws)
        for ws in dead:
            self.uis.discard(ws)

    def members(self) -> list[dict[str, Any]]:
        return [d.public() for d in self.daemons.values()]

    async def broadcast_members(self) -> None:
        await self.broadcast({"type": "members", "members": self.members()})

    # --- démoni -----------------------------------------------------------
    async def register(self, conn: DaemonConn) -> None:
        old = self.daemons.get(conn.member)
        if old is not None:
            try:
                await old.ws.close(code=4000, reason="nahrazeno novým připojením")
            except Exception:
                pass
        self.daemons[conn.member] = conn
        await self.broadcast_members()

    async def unregister(self, conn: DaemonConn) -> None:
        if self.daemons.get(conn.member) is conn:
            del self.daemons[conn.member]
        await self.broadcast_members()

    def online(self, member: str) -> DaemonConn | None:
        return self.daemons.get(member)

    def other_online(self, member: str) -> DaemonConn | None:
        for name, conn in self.daemons.items():
            if name != member:
                return conn
        return None

    async def run_job(self, member: str, kind: str, payload: dict[str, Any], timeout: float) -> str:
        """Pošle démonovi úlohu a počká na výsledek (text odpovědi agenta)."""
        conn = self.daemons.get(member)
        if conn is None:
            raise AgentOffline(f"Agent '{member}' není online (neběží mu sw-daemon).")
        job_id = uuid.uuid4().hex
        fut: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        self._pending[job_id] = fut
        conn.busy += 1
        await self.broadcast_members()
        try:
            async with conn.send_lock:
                await conn.ws.send_text(
                    json.dumps({"type": "job", "job_id": job_id, "kind": kind, **payload}, ensure_ascii=False)
                )
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError as e:
            raise JobFailed(f"Agent '{member}' neodpověděl do {int(timeout)} s.") from e
        finally:
            self._pending.pop(job_id, None)
            conn.busy = max(0, conn.busy - 1)
            await self.broadcast_members()

    def resolve_job(self, job_id: str, ok: bool, text: str) -> None:
        fut = self._pending.get(job_id)
        if fut is None or fut.done():
            return
        if ok:
            fut.set_result(text)
        else:
            fut.set_exception(JobFailed(text or "neznámá chyba agenta"))
    # Pozn.: když se démon během úlohy odpojí, úloha zůstává čekat. Démon po
    # znovupřipojení výsledek pošle (job_id se nemění), jinak vyprší timeout.
