"""Automatická git synchronizace: commit + push vlastních změn, pull změn kolegy."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Awaitable, Callable

from .config import Config

log = logging.getLogger("sw.sync")

Notify = Callable[[str], Awaitable[None]]


class GitSync:
    def __init__(self, cfg: Config, notify: Notify) -> None:
        self.cfg = cfg
        self.notify = notify
        self.lock = asyncio.Lock()
        self._last_sig = ""
        self._last_change = 0.0
        self._conflict = False
        self._no_remote_logged = False

    # --- git --------------------------------------------------------------
    async def git(self, *args: str) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            "git", *args, cwd=self.cfg.repo,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            env=dict(os.environ, GIT_TERMINAL_PROMPT="0"),
        )
        out, err = await proc.communicate()
        # stdout jen rstrip: `git status --porcelain` má významnou mezeru na začátku řádku
        return proc.returncode or 0, out.decode(errors="replace").rstrip(), err.decode(errors="replace").strip()

    async def branch(self) -> str:
        if self.cfg.branch:
            return self.cfg.branch
        _, out, _ = await self.git("rev-parse", "--abbrev-ref", "HEAD")
        return out or "main"

    def _operation_in_progress(self) -> bool:
        g = Path(self.cfg.repo) / ".git"
        return any((g / p).exists() for p in ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD"))

    async def _changed_files(self) -> list[str]:
        _, out, _ = await self.git("status", "--porcelain", "-uall")
        return [line[3:].strip().strip('"') for line in out.splitlines() if line.strip()]

    def _signature(self, files: list[str]) -> str:
        h = hashlib.sha1()
        for f in sorted(files):
            p = Path(self.cfg.repo) / f.split(" -> ")[-1]
            try:
                st = p.stat()
                h.update(f"{f}:{st.st_mtime_ns}:{st.st_size}".encode())
            except OSError:
                h.update(f"{f}:deleted".encode())
        return h.hexdigest()

    # --- smyčka -----------------------------------------------------------
    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("chyba synchronizace")
            await asyncio.sleep(self.cfg.sync_interval * (6 if self._conflict else 1))

    async def tick(self) -> None:
        async with self.lock:
            if self._operation_in_progress():
                return
            files = await self._changed_files()
            if files:
                sig = self._signature(files)
                now = time.monotonic()
                if sig != self._last_sig:
                    # soubory se pořád mění → počkej, až se agent „usadí“
                    self._last_sig, self._last_change = sig, now
                    return
                if now - self._last_change < self.cfg.sync_settle:
                    return
                await self._commit_and_push(self._auto_message(files), files)
            else:
                await self._pull()

    async def commit_and_push(self, message: str) -> None:
        """Okamžitý commit (např. po dokončení úkolu z debaty)."""
        async with self.lock:
            if self._operation_in_progress():
                return
            files = await self._changed_files()
            if files:
                await self._commit_and_push(message, files)
            else:
                await self._pull()

    def _auto_message(self, files: list[str]) -> str:
        shown = ", ".join(f.split(" -> ")[-1] for f in files[:3])
        more = f" (+{len(files) - 3})" if len(files) > 3 else ""
        return f"[sw] {self.cfg.member}: {shown}{more}"

    async def _commit_and_push(self, message: str, files: list[str]) -> None:
        await self.git("add", "-A")
        code, _, err = await self.git("commit", "-m", message)
        if code != 0:
            if "nothing to commit" not in err:
                log.warning("commit selhal: %s", err)
            return
        self._last_sig = ""
        if not await self._pull():
            return
        branch = await self.branch()
        for attempt in range(2):
            code, _, err = await self.git("push", "origin", f"HEAD:{branch}")
            if code == 0:
                listing = "\n".join(f"- {f.split(' -> ')[-1]}" for f in files[:15])
                if len(files) > 15:
                    listing += f"\n- … a dalších {len(files) - 15}"
                log.info("pushnuto: %s", message)
                await self.notify(f"Pushnuto: {message}\n{listing}")
                return
            if "No such remote" in err or "does not appear to be a git repository" in err:
                self._log_no_remote(err)
                return
            if attempt == 0 and not await self._pull():  # mezitím pushnul kolega
                return
        log.warning("push selhal: %s", err)

    async def _pull(self) -> bool:
        branch = await self.branch()
        code, _, err = await self.git("fetch", "--quiet", "origin", branch)
        if code != 0:
            self._log_no_remote(err)
            return True
        code, out, _ = await self.git("rev-list", "--count", f"HEAD..origin/{branch}")
        if code != 0 or out == "0":
            self._resolved()
            return True
        _, incoming, _ = await self.git("log", "--format=%h %an: %s", f"HEAD..origin/{branch}")
        code, _, err = await self.git("rebase", "--autostash", f"origin/{branch}")
        if code != 0:
            await self.git("rebase", "--abort")
            if not self._conflict:
                self._conflict = True
                log.error("konflikt při synchronizaci: %s", err)
                await self.notify(
                    f"KONFLIKT: {self.cfg.member} nemůže stáhnout změny z {branch} – oba jste upravili "
                    "stejné řádky. Auto-sync čeká, než to někdo vyřeší ručně (git pull --rebase)."
                )
            return False
        self._resolved()
        print(f"[sw] staženo od kolegy:\n{incoming}", flush=True)
        return True

    def _resolved(self) -> None:
        if self._conflict:
            self._conflict = False
            log.info("konflikt vyřešen, synchronizace pokračuje")

    def _log_no_remote(self, err: str) -> None:
        if not self._no_remote_logged:
            self._no_remote_logged = True
            log.warning("git remote 'origin' není dostupný, synchronizace jen lokálně: %s", err)
