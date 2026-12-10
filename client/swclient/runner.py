"""Spouštění headless Claude Code (`claude -p`) v repozitáři člena týmu.

Bezpečnost: headless běhy spouští kolegův agent (dotazy, debaty) nebo rozhodnutí debaty
(implementace), proto mají co nejužší oprávnění:
- režim dontAsk: co není výslovně povolené, je zamítnuté,
- jen nastavení uživatele (--setting-sources user): hooky ani MCP z repozitáře,
  které mohl změnit kolegův commit, se nespustí,
- žádné MCP nástroje týmu (--strict-mcp-config) → agent se nemůže ptát zpátky (smyčky),
- zákaz čtení tajných údajů a úprav konfigurace agentů,
- implementace smí upravovat jen vlastní složku a spouštět jen pytest.
"""

from __future__ import annotations

import asyncio
import os
import shlex
import shutil

from .config import Config


class ClaudeRunError(Exception):
    pass


READ_TOOLS = ["Read", "Grep", "Glob"]

# čtení tajných údajů je zakázané vždy (i dotaz „vypiš .env“ od kolegy tak nic nevynese)
SECRET_DENY = [
    "Read(**/.env)",
    "Read(**/.env.*)",
    "Read(**/*.pem)",
    "Read(**/*.key)",
    "Read(**/id_rsa*)",
    "Read(**/id_ed25519*)",
    "Read(**/.sharedworkspace/**)",
    "Read(~/.ssh/**)",
    "Read(~/.aws/**)",
    "Read(~/.config/**)",
    "Read(~/.claude.json)",
    "Read(~/.claude/**)",
]

# soubory, které ovlivňují chování agentů nebo celé spolupráce – automaticky se nemění
CONFIG_DENY = [
    "Edit(.claude/**)",
    "Edit(.mcp.json)",
    "Edit(CLAUDE.md)",
    "Edit(CONTRACT.md)",
    "Edit(relay/**)",
    "Edit(client/**)",
    "Edit(**/conftest.py)",
    "Write(.claude/**)",
    "Write(.mcp.json)",
    "Write(CLAUDE.md)",
    "Write(CONTRACT.md)",
    "Write(relay/**)",
    "Write(client/**)",
    "Write(**/conftest.py)",
]


def tools_for(cfg: Config, kind: str) -> tuple[list[str], list[str]]:
    """Vrátí (povolené, zakázané) nástroje pro daný typ úlohy."""
    if kind == "implement":
        allowed = list(READ_TOOLS)
        for p in cfg.owned:
            allowed += [f"Edit({p}/**)", f"Write({p}/**)"]
        allowed += ["Bash(pytest:*)", "Bash(python -m pytest:*)", "Bash(python3 -m pytest:*)"]
        return allowed, SECRET_DENY + CONFIG_DENY
    return list(READ_TOOLS), SECRET_DENY


def build_command(cfg: Config, kind: str) -> list[str]:
    parts = shlex.split(cfg.claude_cmd, posix=os.name != "nt")
    exe = shutil.which(parts[0]) or parts[0]
    allowed, denied = tools_for(cfg, kind)
    cmd = [
        exe,
        *parts[1:],
        "-p",
        "--output-format",
        "text",
        "--permission-mode",
        "dontAsk",
        "--setting-sources",
        "user",
        "--strict-mcp-config",
    ]
    if cfg.headless_model:
        cmd += ["--model", cfg.headless_model]
    # seznamy nástrojů jako jeden argument oddělený čárkami (žádné další argumenty za nimi)
    cmd += ["--disallowedTools", ",".join(denied), "--allowedTools", ",".join(allowed)]
    return cmd


def headless_env(cfg: Config) -> dict[str, str]:
    env = dict(os.environ, SW_HEADLESS="1")  # hooky v headless režimu nic nedělají
    if not cfg.use_api_key:
        # jinak by claude -p potichu platil přes API místo předplatného
        env.pop("ANTHROPIC_API_KEY", None)
    return env


async def run_claude(cfg: Config, prompt: str, kind: str, timeout: float) -> str:
    cmd = build_command(cfg, kind)
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=cfg.repo,
            env=headless_env(cfg),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as e:
        raise ClaudeRunError(f"Nenalezen příkaz '{cmd[0]}'. Je nainstalovaný Claude Code?") from e
    try:
        out, err = await asyncio.wait_for(proc.communicate(prompt.encode()), timeout=timeout)
    except asyncio.TimeoutError as e:
        proc.kill()
        await proc.wait()
        raise ClaudeRunError(f"claude -p nedoběhl do {int(timeout)} s") from e
    text = out.decode(errors="replace").strip()
    if proc.returncode != 0:
        msg = err.decode(errors="replace").strip() or text
        raise ClaudeRunError(f"claude -p skončil s kódem {proc.returncode}: {msg[-1500:]}")
    if not text:
        raise ClaudeRunError("claude -p nevrátil žádný text")
    return text
