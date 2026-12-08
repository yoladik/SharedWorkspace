"""Malý HTTP klient pro relay server (jen standardní knihovna)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .config import Config


class RelayError(Exception):
    pass


class RelayClient:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg

    def _request(self, method: str, path: str, body: Any = None, timeout: float = 15) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.cfg.http_url + path,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.cfg.token}",
                "X-SW-Member": self.cfg.member,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                return json.loads(res.read().decode() or "null")
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read().decode()).get("detail", e.reason)
            except Exception:
                detail = e.reason
            raise RelayError(f"{e.code}: {detail}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise RelayError(f"Relay server nedostupný ({self.cfg.http_url}): {e}") from e

    def get(self, path: str, timeout: float = 15, **params: Any) -> Any:
        q = {k: v for k, v in params.items() if v is not None}
        if q:
            path += "?" + urllib.parse.urlencode(q)
        return self._request("GET", path, timeout=timeout)

    def post(self, path: str, body: Any, timeout: float = 15) -> Any:
        return self._request("POST", path, body, timeout=timeout)

    # --- pohodlné metody ---------------------------------------------------
    def messages(self, after: int = 0, limit: int = 50, timeout: float = 15) -> dict[str, Any]:
        return self.get("/api/messages", after=after, limit=limit, timeout=timeout)

    def post_update(self, text: str, kind: str = "update", author_type: str = "agent") -> dict[str, Any]:
        return self.post("/api/messages", {"text": text, "kind": kind, "author_type": author_type})

    def ask(self, question: str, to: str | None = None, timeout: float = 330) -> dict[str, Any]:
        return self.post("/api/ask", {"question": question, "to": to}, timeout=timeout)

    def start_debate(self, topic: str, context: str = "") -> dict[str, Any]:
        return self.post("/api/debates", {"topic": topic, "context": context})

    def debate(self, debate_id: str) -> dict[str, Any]:
        return self.get(f"/api/debates/{urllib.parse.quote(debate_id)}")

    def state(self) -> dict[str, Any]:
        return self.get("/api/state")

    def tasks(self, member: str | None = None, status: str | None = None, timeout: float = 15) -> list[dict[str, Any]]:
        return self.get("/api/tasks", member=member, status=status, timeout=timeout)["tasks"]

    def task_done(self, task_id: int, summary: str, status: str = "done") -> dict[str, Any]:
        return self.post(f"/api/tasks/{task_id}/done", {"summary": summary, "status": status})
