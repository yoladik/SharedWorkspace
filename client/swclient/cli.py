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
    wanted = [f"{LOCAL_DIR}/", ".claude/settings.local.json", ".env", ".env.*", "*.pem", "*.key"]
    missing = [w for w in wanted if w not in lines]
    if missing:
        with path.open("a", encoding="utf-8") as f:
            if lines and lines[-1].strip():
                f.write("\n")
            f.write("\n".join(missing) + "\n")


def _install_hooks(repo: Path, peer_paths: list[str]) -> Path:
    """Hooky a vynucené vlastnictví složek do .claude/settings.local.json (lokální, mimo git)."""
    path = repo / ".claude" / "settings.local.json"
    path.parent.mkdir(exist_ok=True)
    settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    # tvůj agent nesmí upravovat kolegovu část (Claude Code to vynutí, nejen CLAUDE.md)
    perms = settings.setdefault("permissions", {})
    deny = [d for d in perms.get("deny", []) if not d.startswith(("Edit(app/", "Write(app/"))]
    for p in peer_paths:
        deny += [f"Edit({p}/**)", f"Write({p}/**)"]
    perms["deny"] = deny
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
    p.add_argument("--token", help="tvůj osobní token (vygeneruje ho ten, kdo nastavuje server)")
    p.add_argument("--auto-implement", action="store_true", help="agent sám implementuje schválené úkoly")
    p.add_argument("--no-mcp", action="store_true", help="nepřidávat MCP server do Claude Code")
    args = p.parse_args(argv)

    repo = find_repo_root()
    cfg = load_config(repo)
    interactive = sys.stdin.isatty()
    for name, label, secret in (
        ("relay_url", "URL relay serveru (např. https://xyz.up.railway.app)", False),
        ("token", "Tvůj osobní token", True),
    ):
        value = getattr(args, name) or (_ask(label, getattr(cfg, name), secret) if interactive else getattr(cfg, name))
        setattr(cfg, name, value)
    if args.auto_implement:
        cfg.auto_implement = True
    if not cfg.relay_url or not cfg.token:
        sys.exit("Chybí URL serveru nebo token.")
    try:
        st = RelayClient(cfg).state()
    except RelayError as e:
        sys.exit(f"Server neověřil token: {e}")
    cfg.member, cfg.role = st["me"]["name"], st["me"]["role"]
    print(f"✓ přihlášen jako {cfg.member} (zaměření {cfg.role}, tvoje složka: {', '.join(cfg.owned)})")

    saved = cfg.save()
    _ensure_gitignore(repo)
    hooks_path = _install_hooks(repo, cfg.peer_paths)
    print(f"✓ konfigurace: {saved}")
    print(f"✓ hooky a zákaz úprav kolegovy části ({', '.join(cfg.peer_paths) or '–'}): {hooks_path}")
    if not args.no_mcp:
        print(f"✓ {_install_mcp(repo)}")
    online = ", ".join(m["member"] for m in st["members"]) or "nikdo"
    print(f"✓ online agenti: {online}")
    print("\nHotovo. Teď spusť v tomto adresáři `sw-daemon` (nech ho běžet) a pak `claude`.")


if __name__ == "__main__":
    main()


def approve_main(argv: list[str] | None = None) -> None:
    """sw-approve: ukáže zadržené změny citlivých souborů od kolegy a po potvrzení je pustí dál."""
    import argparse as _ap

    from .state import load_state, save_state
    from .sync import is_sensitive

    p = _ap.ArgumentParser(prog="sw-approve", description="Schválí zadržené změny citlivých souborů od kolegy")
    p.add_argument("-y", "--yes", action="store_true", help="neptat se")
    args = p.parse_args(argv)
    repo = find_repo_root()
    cfg = load_config(repo)

    def git(*a: str) -> str:
        return subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True).stdout.strip()

    branch = cfg.branch or git("rev-parse", "--abbrev-ref", "HEAD") or "main"
    git("fetch", "--quiet", "origin", branch)
    upstream = git("rev-parse", f"origin/{branch}")
    names = [n for n in git("diff", "--name-only", f"HEAD...origin/{branch}").splitlines() if is_sensitive(n)]
    if not names:
        print("Nic nečeká na schválení.")
        return
    print(f"Příchozí commity z origin/{branch}:\n" + git("log", "--format=  %h %an: %s", f"HEAD..origin/{branch}"))
    print("\nCitlivé soubory, které mění (ovlivňují chování agentů nebo testů):")
    for n in names:
        print(f"  {n}")
    print(f"\nPodívej se na změny:  git diff HEAD...origin/{branch} -- " + " ".join(names[:10]))
    if not args.yes and input("\nSchválit a pustit změny dál? [a/N] ").strip().lower() not in ("a", "ano", "y", "yes"):
        print("Neschváleno, synchronizace zůstává pozastavená.")
        return
    st = load_state(cfg)
    st["approved_upstream"] = upstream
    save_state(cfg, st)
    print("✓ Schváleno. sw-daemon změny stáhne při příští synchronizaci.")
