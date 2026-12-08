"""End-to-end test: relay server + dva démoni + dva git klony + falešný claude.

Spuštění:  pytest tests/ -q
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FAKE = Path(__file__).resolve().parent / "fake_claude.py"
TOKEN = "test-token"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def call(base: str, method: str, path: str, member: str = "ladislav", body=None, timeout: float = 30):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {TOKEN}", "X-SW-Member": member, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def wait_for(fn, timeout: float = 30, step: float = 0.3):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = fn()
            if last:
                return last
        except Exception as e:  # server ještě nenaběhl apod.
            last = e
        time.sleep(step)
    raise AssertionError(f"Nedočkal jsem se (poslední: {last!r})")


@pytest.fixture()
def team(tmp_path: Path):
    # git: sdílený „GitHub“ + dva klony
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(origin)], check=True, capture_output=True)
    repos = {}
    for name in ("ladislav", "kamarad"):
        r = tmp_path / name
        subprocess.run(["git", "clone", str(origin), str(r)], check=True, capture_output=True)
        git(r, "config", "user.name", name)
        git(r, "config", "user.email", f"{name}@example.com")
        git(r, "checkout", "-B", "main")
        repos[name] = r
    (repos["ladislav"] / "README.md").write_text("projekt\n")
    (repos["ladislav"] / ".gitignore").write_text(".sharedworkspace/\n")
    git(repos["ladislav"], "add", "-A")
    git(repos["ladislav"], "commit", "-m", "init")
    git(repos["ladislav"], "push", "-u", "origin", "main")
    git(repos["kamarad"], "pull", "origin", "main")

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, TEAM_TOKEN=TOKEN, DB_PATH=str(tmp_path / "relay.db"), VETO_SECONDS="2")
    procs = [
        subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "relay.app:create_app", "--factory", "--port", str(port)],
            cwd=ROOT / "relay", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    ]
    wait_for(lambda: call(base, "GET", "/api/state"))

    logs = {}
    for name, role in (("ladislav", "ui"), ("kamarad", "core")):
        denv = dict(
            os.environ,
            SW_RELAY_URL=base, SW_TOKEN=TOKEN, SW_MEMBER=name, SW_ROLE=role, SW_REPO=str(repos[name]),
            SW_SYNC_INTERVAL="0.5", SW_SYNC_SETTLE="0.5", SW_AUTO_IMPLEMENT="1",
            SW_CLAUDE_CMD=f"{sys.executable} {FAKE}",
        )
        logs[name] = open(tmp_path / f"{name}.log", "w")
        procs.append(
            subprocess.Popen(
                [sys.executable, "-m", "swclient.daemon"], cwd=repos[name], env=denv,
                stdout=logs[name], stderr=subprocess.STDOUT,
            )
        )
    wait_for(lambda: len(call(base, "GET", "/api/state")["members"]) == 2)
    yield {"base": base, "repos": repos, "tmp": tmp_path}
    for p in procs:
        p.terminate()
    for p in procs:
        p.wait(timeout=10)
    for f in logs.values():
        f.close()


def test_ask_peer(team):
    res = call(team["base"], "POST", "/api/ask", "ladislav", {"question": "Jak se volá ukládání?"})
    assert res["from"] == "kamarad"
    assert "save_project" in res["answer"]
    kinds = [m["kind"] for m in call(team["base"], "GET", "/api/messages")["messages"]]
    assert "question" in kinds and "answer" in kinds


def test_git_sync_both_ways(team):
    a, b = team["repos"]["ladislav"], team["repos"]["kamarad"]
    (a / "ui.py").write_text("print('ui')\n")
    wait_for(lambda: (b / "ui.py").exists(), timeout=30)
    (b / "core.py").write_text("def f():\n    return 1\n")
    wait_for(lambda: (a / "core.py").exists(), timeout=30)
    msgs = call(team["base"], "GET", "/api/messages")["messages"]
    assert any(m["kind"] == "update" and "Pushnuto" in m["text"] for m in msgs)


def test_debate_full_flow(team):
    base = team["base"]
    d = call(base, "POST", "/api/debates", "ladislav", {"topic": "localStorage, nebo server?"})
    assert set(d["sides"].values()) == {"ladislav", "kamarad"}

    final = wait_for(
        lambda: (x := call(base, "GET", f"/api/debates/{d['id']}"))["status"] in ("done", "failed") and x,
        timeout=60,
    )
    assert final["status"] == "done", final.get("error")
    assert len(final["turns"]) == 6  # 3 kola × 2 strany
    assert final["verdict"]["winner"] == "kombinace"
    assert [t["status"] for t in final["tasks"]] == ["done", "done"]
    # implementace obou agentů se přes git dostala k oběma
    for repo in team["repos"].values():
        wait_for(lambda r=repo: (r / "app" / "ladislav.txt").exists() and (r / "app" / "kamarad.txt").exists(), timeout=30)


def test_debate_veto(team):
    base = team["base"]
    d = call(base, "POST", "/api/debates", "kamarad", {"topic": "Přejmenovat modul?"})
    wait_for(lambda: call(base, "GET", f"/api/debates/{d['id']}")["status"] == "veto_window", timeout=60, step=0.1)
    call(base, "POST", f"/api/debates/{d['id']}/decision", "ladislav", {"decision": "veto"})
    final = wait_for(
        lambda: (x := call(base, "GET", f"/api/debates/{d['id']}"))["status"] in ("vetoed", "done", "failed") and x
    )
    assert final["status"] == "vetoed"
    assert final["tasks"] == []


def test_auth_required(team):
    req = urllib.request.Request(team["base"] + "/api/state", headers={"Authorization": "Bearer spatne"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 401
