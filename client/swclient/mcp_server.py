"""sw-mcp: MCP server s nástroji pro spolupráci (stdio). Registruje ho .mcp.json v repozitáři."""

from __future__ import annotations

import asyncio
import json

from mcp.server.mcpserver import MCPServer

from .api import RelayClient, RelayError
from .config import load_config
from .state import load_state, save_state

INSTRUCTIONS = """Nástroje pro týmovou spolupráci dvou vývojářů a jejich Claude agentů (SharedWorkspace).
- read_updates na začátku práce a kdykoli chceš vědět, co dělá kolega.
- post_update po každé dokončené změně, kterou by měl kolega znát (hlavně změny rozhraní).
- ask_peer pro rychlou konzultaci s agentem kolegy (odpověď do pár minut).
- start_debate pro sporná rozhodnutí: agenti argumentují 3 kola, pak rozhodne nezávislý rozhodčí.
- my_tasks / complete_task pro úkoly přidělené z debat."""

mcp = MCPServer(name="sharedworkspace", instructions=INSTRUCTIONS)


def _client() -> RelayClient:
    cfg = load_config()
    missing = cfg.missing()
    if missing:
        raise RelayError(f"Chybí konfigurace ({', '.join(missing)}). Spusť `sw-init` v kořeni projektu.")
    return RelayClient(cfg)


def _fmt_messages(msgs: list[dict]) -> str:
    if not msgs:
        return "Žádné nové zprávy."
    out = []
    for m in msgs:
        who = f"agent {m['author']}" if m["author_type"] == "agent" else m["author"]
        out.append(f"#{m['id']} [{m['kind']}] {who}: {m['text']}")
    return "\n\n".join(out)


@mcp.tool()
async def team_status() -> str:
    """Kdo z týmu je online (agenti a jejich zaměření), běžící debaty a nedokončené úkoly."""
    try:
        c = _client()
        st = await asyncio.to_thread(c.state)
        tasks = await asyncio.to_thread(c.tasks, None, None)
    except RelayError as e:
        return f"Chyba: {e}"
    lines = [f"Já: {c.cfg.member} (zaměření {c.cfg.role})", "Online agenti:"]
    lines += [f"- {m['member']} ({m['role']}){' – pracuje' if m['busy'] else ''}" for m in st["members"]] or ["- nikdo"]
    lines.append("Poslední debaty:")
    lines += [f"- #{d['id']} {d['topic']} → {d['status']}" for d in st["debates"][:5]] or ["- žádné"]
    open_tasks = [t for t in tasks if t["status"] in ("pending", "in_progress")]
    lines.append("Otevřené úkoly:")
    lines += [f"- #{t['id']} [{t['member']}] {t['title']} ({t['status']})" for t in open_tasks] or ["- žádné"]
    return "\n".join(lines)


@mcp.tool()
async def read_updates(only_new: bool = True, limit: int = 30) -> str:
    """Přečte zprávy ze sdíleného týmového kanálu (změny kolegy, dotazy, debaty, verdikty).

    only_new=True vrátí jen zprávy od posledního čtení (sdílí kurzor s hookem).
    """
    try:
        c = _client()
        st = load_state(c.cfg)
        after = st.get("cursor", 0) if only_new else 0
        data = await asyncio.to_thread(c.messages, after, min(limit, 200))
    except RelayError as e:
        return f"Chyba: {e}"
    msgs = data["messages"]
    if only_new and msgs:
        st["cursor"] = msgs[-1]["id"]
        save_state(c.cfg, st)
    return _fmt_messages(msgs)


@mcp.tool()
async def post_update(text: str) -> str:
    """Pošle zprávu do týmového kanálu – např. co jsi změnil, nové funkce/rozhraní, co plánuješ."""
    try:
        c = _client()
        msg = await asyncio.to_thread(c.post_update, text)
    except RelayError as e:
        return f"Chyba: {e}"
    return f"Odesláno (#{msg['id']})."


@mcp.tool()
async def ask_peer(question: str) -> str:
    """Zeptá se agenta kolegy (konzultace). Jeho agent si prohlédne kód a odpoví, typicky do 1–3 minut.

    Ptej se konkrétně, např. „Jakou signaturu a návratový typ má save_project()?“.
    """
    try:
        c = _client()
        res = await asyncio.to_thread(c.ask, question)
    except RelayError as e:
        return f"Konzultace se nepovedla: {e}"
    return f"Odpověď od agenta {res['from']}:\n\n{res['answer']}"


@mcp.tool()
async def start_debate(topic: str, context: str = "") -> str:
    """Spustí debatu mezi tvým agentem a agentem kolegy o sporném rozhodnutí.

    Agenti argumentují (výchozí 3 kola), pak nezávislý rozhodčí vybere lepší řešení a rozdělí úkoly.
    Lidé mají možnost veta. Průběh je vidět ve webovém chatu; stav zjistíš přes debate_status.
    """
    try:
        c = _client()
        d = await asyncio.to_thread(c.start_debate, topic, context)
    except RelayError as e:
        return f"Debatu nejde spustit: {e}"
    return (
        f"Debata #{d['id']} spuštěna. Strany: A = {d['sides']['A']}, B = {d['sides']['B']}. "
        "Trvá to několik minut – stav zjistíš přes debate_status."
    )


@mcp.tool()
async def debate_status(debate_id: str) -> str:
    """Stav debaty: odehraná kola, verdikt rozhodčího a úkoly."""
    try:
        d = await asyncio.to_thread(_client().debate, debate_id)
    except RelayError as e:
        return f"Chyba: {e}"
    lines = [f"Debata #{d['id']}: {d['topic']}", f"Stav: {d['status']}", f"Strany: A = {d['sides']['A']}, B = {d['sides']['B']}"]
    for t in d["turns"]:
        lines.append(f"\n[Kolo {t['round']} · {t['label']}]\n{t['text']}")
    if d.get("verdict"):
        v = d["verdict"]
        lines.append(f"\nVERDIKT: {v['winner']}\n{v['reasoning']}")
    for t in d.get("tasks", []):
        lines.append(f"- úkol #{t['id']} [{t['member']}] {t['title']} → {t['status']}")
    if d.get("error"):
        lines.append(f"Chyba: {d['error']}")
    return "\n".join(lines)


@mcp.tool()
async def my_tasks() -> str:
    """Úkoly přidělené mně z rozhodnutých debat, které ještě nejsou hotové."""
    try:
        c = _client()
        tasks = await asyncio.to_thread(c.tasks, c.cfg.member, None)
    except RelayError as e:
        return f"Chyba: {e}"
    open_tasks = [t for t in tasks if t["status"] in ("pending", "in_progress")]
    if not open_tasks:
        return "Žádné otevřené úkoly."
    return "\n\n".join(f"#{t['id']} {t['title']} ({t['status']})\n{t['description']}" for t in open_tasks)


@mcp.tool()
async def complete_task(task_id: int, summary: str) -> str:
    """Označí úkol z debaty jako hotový a pošle týmu shrnutí změn."""
    try:
        t = await asyncio.to_thread(_client().task_done, task_id, summary)
    except RelayError as e:
        return f"Chyba: {e}"
    return json.dumps({"id": t["id"], "status": t["status"]}, ensure_ascii=False)


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
