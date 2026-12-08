"""sw-daemon: drží spojení s relay serverem, odpovídá za tebe kolegovu agentovi,
účastní se debat, implementuje schválené úkoly a synchronizuje git."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import urllib.parse
from typing import Any

from .config import Config, load_config
from .runner import ClaudeRunError, run_claude
from .sync import GitSync

log = logging.getLogger("sw.daemon")

JOB_LABELS = {
    "ask": "dotaz od kolegova agenta",
    "debate_turn": "tah v debatě",
    "judge": "role rozhodčího",
    "implement": "implementace úkolu",
}


class Daemon:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.outbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.claude_slots = asyncio.Semaphore(2)
        self.implement_lock = asyncio.Lock()
        self.sync = GitSync(cfg, self.notify) if cfg.sync else None
        self._jobs: set[asyncio.Task[None]] = set()

    async def notify(self, text: str) -> None:
        await self.outbox.put({"type": "update", "text": text})

    # --- úlohy ------------------------------------------------------------
    async def handle_job(self, job: dict[str, Any]) -> None:
        kind = job.get("kind", "")
        job_id = job.get("job_id")
        print(f"[sw] ▶ {JOB_LABELS.get(kind, kind)}", flush=True)
        try:
            text = await self._run_job(kind, job)
            ok = True
            print(f"[sw] ✓ {JOB_LABELS.get(kind, kind)} hotovo", flush=True)
        except Exception as e:  # chybu vždy vrať serveru, ať nečeká na timeout
            ok, text = False, str(e)
            print(f"[sw] ✗ {JOB_LABELS.get(kind, kind)}: {e}", flush=True)
        await self.outbox.put({"type": "job_result", "job_id": job_id, "ok": ok, "text": text})

    async def _run_job(self, kind: str, job: dict[str, Any]) -> str:
        prompt = str(job.get("prompt", ""))
        if kind in ("ask", "debate_turn", "judge"):
            if kind == "ask" and not self.cfg.auto_reply:
                raise ClaudeRunError("automatické odpovědi jsou vypnuté")
            async with self.claude_slots:
                return await run_claude(self.cfg, prompt, self.cfg.ask_tools, timeout=540)
        if kind == "implement":
            if not self.cfg.auto_implement:
                raise ClaudeRunError("automatická implementace je vypnutá")
            async with self.implement_lock, self.claude_slots:
                if self.sync is None:
                    return await run_claude(self.cfg, prompt, self.cfg.implement_tools, timeout=1700)
                # během implementace auto-sync necommituje rozpracované změny
                async with self.sync.lock:
                    await self.sync._pull()
                    summary = await run_claude(self.cfg, prompt, self.cfg.implement_tools, timeout=1700)
                await self.sync.commit_and_push(
                    f"[sw] {self.cfg.member}: úkol #{job.get('task_id')} {job.get('title', '')}".strip()
                )
                return summary
        raise ClaudeRunError(f"neznámý typ úlohy: {kind}")

    # --- spojení ----------------------------------------------------------
    def url(self) -> str:
        q = urllib.parse.urlencode(
            {
                "token": self.cfg.token,
                "member": self.cfg.member,
                "role": self.cfg.role,
                "auto_reply": str(self.cfg.auto_reply).lower(),
                "auto_implement": str(self.cfg.auto_implement).lower(),
            }
        )
        return f"{self.cfg.ws_url}/ws/daemon?{q}"

    async def _sender(self, ws: Any) -> None:
        while True:
            msg = await self.outbox.get()
            try:
                await ws.send(json.dumps(msg, ensure_ascii=False))
            except Exception:
                await self.outbox.put(msg)  # pošli po znovupřipojení
                raise

    async def connect_forever(self) -> None:
        from websockets.asyncio.client import connect
        from websockets.exceptions import InvalidStatus

        delay = 1.0
        while True:
            try:
                async with connect(self.url(), ping_interval=20, max_size=None, open_timeout=15) as ws:
                    print(f"[sw] připojeno k {self.cfg.http_url} jako {self.cfg.member} ({self.cfg.role})", flush=True)
                    delay = 1.0
                    sender = asyncio.create_task(self._sender(ws))
                    try:
                        async for raw in ws:
                            data = json.loads(raw)
                            if data.get("type") == "job":
                                t = asyncio.create_task(self.handle_job(data))
                                self._jobs.add(t)
                                t.add_done_callback(self._jobs.discard)
                    finally:
                        sender.cancel()
                if getattr(ws, "close_code", None) == 4401:
                    print("[sw] server odmítl token – zkontroluj SW_TOKEN / sw-init", file=sys.stderr)
                    return
            except InvalidStatus as e:
                print(f"[sw] server odmítl spojení: {e}", file=sys.stderr)
            except (OSError, asyncio.TimeoutError) as e:
                print(f"[sw] relay nedostupný ({e}), zkusím znovu za {int(delay)} s", file=sys.stderr)
            except Exception as e:  # ConnectionClosed apod.
                print(f"[sw] spojení přerušeno ({e.__class__.__name__}), znovu za {int(delay)} s", file=sys.stderr)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)

    async def run(self) -> None:
        tasks = [asyncio.create_task(self.connect_forever())]
        if self.sync:
            tasks.append(asyncio.create_task(self.sync.run()))
            print(f"[sw] auto-sync gitu zapnutý (každých {self.cfg.sync_interval:g} s)", flush=True)
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="sw-daemon", description="Démon SharedWorkspace pro člena týmu")
    p.add_argument("--no-sync", action="store_true", help="vypne automatický git commit/push/pull")
    p.add_argument("--auto-implement", action="store_true", help="agent sám implementuje schválené úkoly z debat")
    p.add_argument("--no-auto-reply", action="store_true", help="neodpovídat automaticky na dotazy kolegova agenta")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="[sw] %(message)s")

    cfg = load_config()
    if args.no_sync:
        cfg.sync = False
    if args.auto_implement:
        cfg.auto_implement = True
    if args.no_auto_reply:
        cfg.auto_reply = False
    missing = cfg.missing()
    if missing:
        sys.exit(f"Chybí konfigurace: {', '.join(missing)}. Spusť nejdřív `sw-init` v kořeni projektu.")
    try:
        asyncio.run(Daemon(cfg).run())
    except KeyboardInterrupt:
        print("\n[sw] ukončeno")


if __name__ == "__main__":
    main()
