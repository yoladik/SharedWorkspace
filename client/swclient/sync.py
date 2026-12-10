"""Automatická git synchronizace mezi dvěma členy týmu.

Tok:
1. Když se soubory „usadí“ (agent přestal psát), změny se commitnou lokálně.
   Předtím kontrola tajných údajů – soubor s heslem/klíčem se nikdy necommitne.
2. Stáhnou se změny kolegy (rebase). Pokud kolegovy commity mění soubory, které
   ovlivňují chování agentů nebo testů (.claude/, .mcp.json, CLAUDE.md, conftest.py…),
   synchronizace se zastaví, dokud je člověk neschválí příkazem `sw-approve`.
3. Testová brána: na sdílenou větev jdou jen změny, se kterými projdou testy.
   Když neprojdou, uloží se na osobní větev `wip/<jméno>` (nic se neztratí, kolega je vidí)
   a na sdílenou větev půjdou, až testy zezelenají.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import shlex
import sys
import time
from pathlib import Path
from typing import Awaitable, Callable

from .config import Config
from .state import load_state

log = logging.getLogger("sw.sync")

Notify = Callable[[str], Awaitable[None]]

# soubory, které nesmí do gitu ani omylem
SECRET_NAME_RE = re.compile(
    r"(^|/)(\.env(\..*)?|.*\.pem|.*\.key|id_rsa.*|id_ed25519.*|\.sharedworkspace/.*|credentials\.json)$"
)
SECRET_CONTENT_RE = re.compile(
    r"(sk-ant-[A-Za-z0-9_\-]{20,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{30,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_\-]{35}"
    r"|sk-(proj-)?[A-Za-z0-9]{32,})"
)
# příchozí změny těchto cest se nepřevezmou bez schválení člověkem
SENSITIVE_PREFIXES = (".claude/", ".mcp.json", "CLAUDE.md", "client/", "relay/", ".github/", ".githooks/")
SENSITIVE_NAMES = ("conftest.py", "pyproject.toml", "setup.py", "setup.cfg", "pytest.ini", "tox.ini", "requirements.txt")


def is_sensitive(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith(SENSITIVE_PREFIXES) or name in SENSITIVE_NAMES or name.startswith("requirements")


class GitSync:
    def __init__(self, cfg: Config, notify: Notify) -> None:
        self.cfg = cfg
        self.notify = notify
        self.lock = asyncio.Lock()
        self._last_sig = ""
        self._last_change = 0.0
        self._conflict = False
        self._held_sha = ""
        self._secret_sig = ""
        self._gate_failing = False
        self._gate_failed_head = ""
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

    @property
    def wip_branch(self) -> str:
        return f"wip/{self.cfg.member}"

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
            slow = self._conflict or self._held_sha
            await asyncio.sleep(self.cfg.sync_interval * (6 if slow else 1))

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
                await self._commit(self._auto_message(files))
            await self._integrate()

    async def commit_and_push(self, message: str) -> None:
        """Okamžitý commit + integrace (např. po dokončení úkolu z debaty)."""
        async with self.lock:
            if self._operation_in_progress():
                return
            if await self._changed_files():
                await self._commit(message)
            await self._integrate()

    async def pull_only(self) -> None:
        async with self.lock:
            await self._pull()

    def _auto_message(self, files: list[str]) -> str:
        shown = ", ".join(f.split(" -> ")[-1] for f in files[:3])
        more = f" (+{len(files) - 3})" if len(files) > 3 else ""
        return f"[sw] {self.cfg.member}: {shown}{more}"

    # --- commit -----------------------------------------------------------
    async def _commit(self, message: str) -> bool:
        await self.git("add", "-A")
        _, staged, _ = await self.git("diff", "--cached", "--name-only")
        files = [f for f in staged.splitlines() if f]
        if not files:
            return False
        problems = await self._secret_problems(files)
        if problems:
            await self.git("reset", "-q")
            sig = "|".join(problems)
            if sig != self._secret_sig:
                self._secret_sig = sig
                log.error("necommitnuto, nalezeny tajné údaje: %s", problems)
                await self.notify(
                    f"⚠ {self.cfg.member}: změny NEBYLY odeslány, obsahují tajné údaje "
                    f"({', '.join(problems[:5])}). Přidej soubor do .gitignore nebo údaj odstraň."
                )
            return False
        self._secret_sig = ""
        code, _, err = await self.git("commit", "-m", message)
        if code != 0:
            if "nothing to commit" not in err:
                log.warning("commit selhal: %s", err)
            return False
        self._last_sig = ""
        foreign = [f for f in files if any(f.startswith(p + "/") for p in self.cfg.peer_paths)]
        if foreign:
            await self.notify(
                f"⚠ {self.cfg.member} upravil soubory v kolegově části: {', '.join(foreign[:5])}"
            )
        return True

    async def _secret_problems(self, files: list[str]) -> list[str]:
        problems = [f for f in files if SECRET_NAME_RE.search(f)]
        _, diff, _ = await self.git("diff", "--cached", "-U0", "--no-color")
        current = ""
        for line in diff.splitlines():
            if line.startswith("+++ b/"):
                current = line[6:]
            elif line.startswith("+") and not line.startswith("+++") and SECRET_CONTENT_RE.search(line):
                if current and current not in problems:
                    problems.append(current)
        return problems

    # --- integrace: pull → testy → push -----------------------------------
    async def _integrate(self) -> None:
        if not await self._pull():
            return
        branch = await self.branch()
        code, ahead, _ = await self.git("rev-list", "--count", f"origin/{branch}..HEAD")
        if code != 0 or ahead in ("", "0"):
            return
        _, head, _ = await self.git("rev-parse", "HEAD")
        if self._gate_failing and head == self._gate_failed_head:
            return  # stejný stav už testy neprošel, nespouštěj je znovu dokola
        ok, report = await self._run_gate()
        if not ok:
            self._gate_failed_head = head
            # na sdílenou větev nic rozbitého; práce se uloží na osobní wip větev
            await self.git("push", "--force", "origin", f"HEAD:refs/heads/{self.wip_branch}")
            if not self._gate_failing:
                self._gate_failing = True
                await self.notify(
                    f"⚠ {self.cfg.member}: testy neprošly, změny jsou zatím jen na větvi "
                    f"{self.wip_branch} a na {branch} půjdou po opravě.\n{report}"
                )
            return
        await self._push(branch, int(ahead))

    async def _push(self, branch: str, ahead: int) -> None:
        _, log_out, _ = await self.git("log", "--format=%s", f"origin/{branch}..HEAD")
        for attempt in range(2):
            code, _, err = await self.git("push", "origin", f"HEAD:{branch}")
            if code == 0:
                if self._gate_failing:
                    self._gate_failing = False
                    await self.notify(f"✓ {self.cfg.member}: testy znovu procházejí, změny jsou na {branch}.")
                titles = "\n".join(f"- {t}" for t in log_out.splitlines()[:10])
                log.info("pushnuto %d commitů", ahead)
                await self.notify(f"Pushnuto na {branch} ({ahead} commit{'y' if ahead > 1 else ''}):\n{titles}")
                return
            if "No such remote" in err or "does not appear to be a git repository" in err:
                self._log_no_remote(err)
                return
            if attempt == 0 and not await self._pull():  # mezitím pushnul kolega
                return
        log.warning("push selhal: %s", err)

    def _gate_command(self) -> list[str] | None:
        g = self.cfg.gate_cmd.strip()
        if g.lower() in ("none", "off", "vypnuto"):
            return None
        if g:
            return shlex.split(g, posix=os.name != "nt")
        app = Path(self.cfg.repo) / "app"
        if app.is_dir() and any(app.rglob("test_*.py")):
            return [sys.executable, "-m", "pytest", "-x", "-q", "app"]
        return None

    async def _run_gate(self) -> tuple[bool, str]:
        cmd = self._gate_command()
        if not cmd:
            return True, ""
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, cwd=self.cfg.repo, env=dict(os.environ, SW_HEADLESS="1"),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=300)
        except asyncio.TimeoutError:
            proc.kill()
            return False, "testy nedoběhly do 5 minut"
        except FileNotFoundError as e:
            return False, f"testový příkaz nejde spustit: {e}"
        tail = "\n".join(out.decode(errors="replace").strip().splitlines()[-15:])
        return proc.returncode == 0, tail

    # --- stažení změn kolegy ----------------------------------------------
    async def _pull(self) -> bool:
        branch = await self.branch()
        code, _, err = await self.git("fetch", "--quiet", "origin", branch)
        if code != 0:
            self._log_no_remote(err)
            return True
        code, behind, _ = await self.git("rev-list", "--count", f"HEAD..origin/{branch}")
        if code != 0 or behind == "0":
            self._resolved()
            return True
        if not await self._incoming_allowed(branch):
            return False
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
        if await self._unmerged_or_stash_conflict():
            return False
        self._resolved()
        print(f"[sw] staženo od kolegy:\n{incoming}", flush=True)
        return True

    async def _unmerged_or_stash_conflict(self) -> bool:
        """--autostash může nechat konflikt při vracení rozpracovaných změn."""
        _, out, _ = await self.git("diff", "--name-only", "--diff-filter=U")
        if out.strip():
            if not self._conflict:
                self._conflict = True
                await self.notify(
                    f"KONFLIKT: {self.cfg.member} má po stažení změn nevyřešené soubory ({out.strip()[:200]}). "
                    "Auto-sync čeká na ruční vyřešení."
                )
            return True
        return False

    async def _incoming_allowed(self, branch: str) -> bool:
        """Zadrží kolegovy commity, které mění konfiguraci agentů/testů, do schválení `sw-approve`."""
        _, upstream, _ = await self.git("rev-parse", f"origin/{branch}")
        approved = load_state(self.cfg).get("approved_upstream", "")
        base = "HEAD"
        if approved:
            code, _, _ = await self.git("merge-base", "--is-ancestor", approved, f"origin/{branch}")
            if code == 0:
                code2, _, _ = await self.git("merge-base", "--is-ancestor", "HEAD", approved)
                base = approved if code2 == 0 else "HEAD"
        if base == "HEAD":
            _, names, _ = await self.git("diff", "--name-only", f"HEAD...origin/{branch}")
        else:
            _, names, _ = await self.git("diff", "--name-only", base, f"origin/{branch}")
        risky = [n for n in names.splitlines() if n and is_sensitive(n)]
        if not risky:
            self._held_sha = ""
            return True
        if self._held_sha != upstream:
            self._held_sha = upstream
            log.warning("zadrženo: příchozí změny citlivých souborů %s", risky)
            print(
                "[sw] ⚠ Kolega změnil soubory, které ovlivňují chování agentů nebo testů:\n  "
                + "\n  ".join(risky[:20])
                + "\n[sw] Zkontroluj je a schval příkazem `sw-approve` (do té doby se nic nestahuje).",
                flush=True,
            )
            await self.notify(
                f"⏸ {self.cfg.member}: stahování pozastaveno, příchozí změny mění citlivé soubory "
                f"({', '.join(risky[:5])}). {self.cfg.member} je musí schválit příkazem sw-approve."
            )
        return False

    def _resolved(self) -> None:
        if self._conflict:
            self._conflict = False
            log.info("konflikt vyřešen, synchronizace pokračuje")

    def _log_no_remote(self, err: str) -> None:
        if not self._no_remote_logged:
            self._no_remote_logged = True
            log.warning("git remote 'origin' není dostupný, synchronizace jen lokálně: %s", err)
