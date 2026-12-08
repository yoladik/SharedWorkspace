"""Spouštění headless Claude Code (`claude -p`) v repozitáři člena týmu."""

from __future__ import annotations

import asyncio
import os
import shlex
import shutil

from .config import Config


class ClaudeRunError(Exception):
    pass


def build_command(cfg: Config, tools: str) -> list[str]:
    parts = shlex.split(cfg.claude_cmd, posix=os.name != "nt")
    exe = shutil.which(parts[0]) or parts[0]
    return [
        exe,
        *parts[1:],
        "-p",
        "--output-format",
        "text",
        # nic se neptá: co není v allowedTools, je zamítnuto
        "--permission-mode",
        "dontAsk",
        # headless instance nemá MCP nástroje týmu → nemůže se ptát zpátky (žádné smyčky)
        "--strict-mcp-config",
        "--allowedTools",
        tools,
    ]


async def run_claude(cfg: Config, prompt: str, tools: str, timeout: float) -> str:
    cmd = build_command(cfg, tools)
    env = dict(os.environ, SW_HEADLESS="1")  # hooky v headless režimu nic nedělají
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=cfg.repo,
            env=env,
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
