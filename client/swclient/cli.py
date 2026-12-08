"""sw-init: jednorázové nastavení klienta v kořeni projektu."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from .api import RelayClient, RelayError
from .config import LOCAL_DIR, find_repo_root, load_config

HOOK_EVENTS = {
    "SessionStart": None,
    "UserPromptSubmit": None,
    "PostToolUse": "Edit|Write|MultiEdit|NotebookEdit",
}


def _ask(label: str, current: str, secret: bool = False) -> str:
    shown = ("*" * 6 if current else "") if secret else current
    value = input(f"{label}{f' [{shown}]' if shown else ''}: ").strip()
    return value or current


def _python_cmd() -> str:
    exe = sys.executable
    return f'"{exe}"' if " " in exe else exe


def _ensure_gitignore(repo: Path) -> None:
    path = repo / ".gitignore"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    wanted = [f"{LOCAL_DIR}/", ".claude/settings.local.json"]
    missing = [w for w in wanted if w not in lines]
    if missing:
        with path.open("a", encoding="utf-8") as f:
            if lines and lines[-1].strip():
                f.write("\n")
            f.write("\n".join(missing) + "\n")


def _install_hooks(repo: Path) -> Path:
    """Hooky do .claude/settings.local.json (lokální, s cestou k tomuto Pythonu)."""
    path = repo / ".claude" / "settings.local.json"
    path.parent.mkdir(exist_ok=True)
    settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    hooks = settings.setdefault("hooks", {})
    command = f"{_python_cmd()} -m swclient.hook"
    for event, matcher in HOOK_EVENTS.items():
        entries = [e for e in hooks.get(event, []) if "swclient.hook" not in json.dumps(e)]
        entry: dict = {"hooks": [{"type": "command", "command": command, "timeout": 10}]}
        if matcher:
            entry["matcher"] = matcher
        entries.append(entry)
        hooks[event] = entries
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _install_mcp(repo: Path) -> str:
    claude = shutil.which("claude")
    if not claude:
        return "Claude Code (příkaz `claude`) nenalezen – MCP server přidej ručně (viz README)."
    subprocess.run([claude, "mcp", "remove", "sharedworkspace", "-s", "local"], cwd=repo, capture_output=True)
    res = subprocess.run(
        [claude, "mcp", "add", "-s", "local", "sharedworkspace", "--", sys.executable, "-m", "swclient.mcp_server"],
        cwd=repo, capture_output=True, text=True,
    )
    if res.returncode != 0:
        return f"Nepodařilo se přidat MCP server: {res.stderr.strip() or res.stdout.strip()}"
    return "MCP server „sharedworkspace“ přidán do Claude Code (scope local)."


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="sw-init", description="Nastaví SharedWorkspace v tomto projektu")
    p.add_argument("--relay-url")
    p.add_argument("--token")
    p.add_argument("--member", help="tvoje jméno, např. ladislav")
    p.add_argument("--role", help="tvoje zaměření, např. ui nebo core")
    p.add_argument("--auto-implement", action="store_true", help="agent sám implementuje schválené úkoly")
    p.add_argument("--no-mcp", action="store_true", help="nepřidávat MCP server do Claude Code")
    args = p.parse_args(argv)

    repo = find_repo_root()
    cfg = load_config(repo)
    interactive = sys.stdin.isatty()
    for name, label, secret in (
        ("relay_url", "URL relay serveru (např. https://xyz.up.railway.app)", False),
        ("token", "Týmový token (TEAM_TOKEN)", True),
        ("member", "Tvoje jméno", False),
        ("role", "Tvoje zaměření (ui / core / …)", False),
    ):
        value = getattr(args, name) or (_ask(label, getattr(cfg, name), secret) if interactive else getattr(cfg, name))
        setattr(cfg, name, value)
    if args.auto_implement:
        cfg.auto_implement = True
    missing = cfg.missing()
    if missing:
        sys.exit(f"Chybí: {', '.join(missing)}")

    saved = cfg.save()
    _ensure_gitignore(repo)
    hooks_path = _install_hooks(repo)
    print(f"✓ konfigurace: {saved}")
    print(f"✓ hooky: {hooks_path}")
    if not args.no_mcp:
        print(f"✓ {_install_mcp(repo)}")
    try:
        st = RelayClient(cfg).state()
        online = ", ".join(m["member"] for m in st["members"]) or "nikdo"
        print(f"✓ relay server odpovídá (online agenti: {online})")
    except RelayError as e:
        print(f"⚠ relay server zatím neodpovídá: {e}")
    print("\nHotovo. Teď spusť v tomto adresáři `sw-daemon` (nech ho běžet) a pak `claude`.")


if __name__ == "__main__":
    main()
