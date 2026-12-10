"""Konfigurace klienta.

Pořadí (pozdější přepisuje dřívější):
1. <repo>/.sharedworkspace/config.json  (lokální, není v gitu – vytvoří `sw-init`)
2. proměnné prostředí SW_*
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import asdict, dataclass, fields
from pathlib import Path

LOCAL_DIR = ".sharedworkspace"

# výchozí vlastnictví složek podle role
AREAS = {"ui": "app/ui", "core": "app/core"}


def find_repo_root(start: Path | None = None) -> Path:
    start = start or Path.cwd()
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], cwd=start, capture_output=True, text=True, check=True
        )
        return Path(out.stdout.strip())
    except (subprocess.CalledProcessError, FileNotFoundError):
        return start


@dataclass
class Config:
    relay_url: str = ""
    token: str = ""
    member: str = ""
    role: str = ""
    repo: str = ""
    auto_reply: bool = True
    auto_implement: bool = False
    sync: bool = True
    sync_interval: float = 5.0
    sync_settle: float = 4.0
    branch: str = ""
    claude_cmd: str = "claude"
    # model pro automatické běhy (odpovědi, debaty, implementace) – šetří limit předplatného
    headless_model: str = "sonnet"
    # vlastní složky (oddělené čárkou); prázdné = odvodí se z role (ui → app/ui, core → app/core)
    owned_paths: str = ""
    # testová brána: příkaz, který musí projít, než se změny dostanou na sdílenou větev;
    # prázdné = automaticky `python -m pytest -x -q app`, pokud v app/ existují testy
    gate_cmd: str = ""
    # true = headless claude smí použít ANTHROPIC_API_KEY (platí se přes API, ne předplatné)
    use_api_key: bool = False

    @property
    def local_dir(self) -> Path:
        return Path(self.repo) / LOCAL_DIR

    @property
    def http_url(self) -> str:
        return self.relay_url.rstrip("/")

    @property
    def ws_url(self) -> str:
        u = self.http_url
        if u.startswith("https://"):
            return "wss://" + u[len("https://") :]
        if u.startswith("http://"):
            return "ws://" + u[len("http://") :]
        return u

    def missing(self) -> list[str]:
        return [n for n in ("relay_url", "token", "member", "role") if not getattr(self, n)]

    @property
    def owned(self) -> list[str]:
        if self.owned_paths.strip():
            return [p.strip().strip("/") for p in self.owned_paths.split(",") if p.strip()]
        return [AREAS.get(self.role, "app")]

    @property
    def peer_paths(self) -> list[str]:
        """Složky, které patří kolegovi (podle známých rolí)."""
        mine = set(self.owned)
        return [p for p in AREAS.values() if p not in mine and not any(p.startswith(m + "/") for m in mine)]

    def save(self) -> Path:
        self.local_dir.mkdir(parents=True, exist_ok=True)
        path = self.local_dir / "config.json"
        data = asdict(self)
        data.pop("repo", None)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return path


def _coerce(value: str, typ: type) -> object:
    if typ is bool:
        return value.strip().lower() in ("1", "true", "yes", "ano", "on")
    if typ is float:
        return float(value)
    return value


def load_config(repo: Path | None = None) -> Config:
    root = Path(os.environ.get("SW_REPO") or repo or find_repo_root())
    cfg = Config(repo=str(root))
    path = root / LOCAL_DIR / "config.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        for f in fields(Config):
            if f.name in data and f.name != "repo":
                setattr(cfg, f.name, data[f.name])
    types = {"bool": bool, "float": float, "str": str}
    for f in fields(Config):
        env = os.environ.get("SW_" + f.name.upper())
        if env is not None and f.name != "repo":
            setattr(cfg, f.name, _coerce(env, types.get(str(f.type), str)))
    return cfg
