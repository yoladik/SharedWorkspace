"""Rozhodčí debat.

Dva režimy:
- s ANTHROPIC_API_KEY na serveru: rozhodčí běží přímo na relay serveru přes Claude API
  (nezávislý na obou členech týmu),
- bez klíče: úloha se pošle jednomu z připojených démonů, který spustí čistou
  instanci `claude -p` (bez historie, se stranami anonymizovanými jako A/B).
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

from .prompts import JUDGE_JSON_INSTRUCTIONS, JUDGE_SYSTEM, VERDICT_SCHEMA, judge_user_prompt

log = logging.getLogger("relay.judge")

JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "claude-opus-5-5")


class JudgeError(Exception):
    pass


def api_judge_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


async def judge_via_api(debate: dict[str, Any], side_roles: dict[str, str]) -> dict[str, Any]:
    import anthropic

    client = anthropic.AsyncAnthropic()
    try:
        response = await client.beta.messages.create(
            model=JUDGE_MODEL,
            max_tokens=16000,
            # při odmítnutí bezpečnostním filtrem zkusí API automaticky záložní model
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=JUDGE_SYSTEM,
            output_config={
                "effort": "high",
                "format": {"type": "json_schema", "schema": VERDICT_SCHEMA},
            },
            messages=[{"role": "user", "content": judge_user_prompt(debate, side_roles)}],
        )
    except anthropic.RateLimitError as e:
        raise JudgeError("Claude API: překročen rate limit.") from e
    except anthropic.AuthenticationError as e:
        raise JudgeError("Claude API: neplatný ANTHROPIC_API_KEY.") from e
    except anthropic.APIStatusError as e:
        raise JudgeError(f"Claude API chyba {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise JudgeError("Claude API: chyba spojení.") from e

    if response.stop_reason == "refusal":
        raise JudgeError("Rozhodčí odmítl debatu posoudit.")
    if response.stop_reason == "max_tokens":
        raise JudgeError("Verdikt rozhodčího byl useknutý (max_tokens).")
    text = next((b.text for b in response.content if b.type == "text"), "")
    return validate_verdict(json.loads(text))


def judge_prompt_for_agent(debate: dict[str, Any], side_roles: dict[str, str]) -> str:
    return (
        JUDGE_SYSTEM
        + "\n\nMůžeš si prohlédnout kód v repozitáři (Read/Grep/Glob), nic ale neupravuj.\n\n"
        + judge_user_prompt(debate, side_roles)
        + "\n"
        + JUDGE_JSON_INSTRUCTIONS
    )


def parse_verdict_text(text: str) -> dict[str, Any]:
    """Najde v odpovědi agenta JSON objekt s verdiktem."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    candidates = [fenced.group(1)] if fenced else []
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for c in candidates:
        try:
            return validate_verdict(json.loads(c))
        except (json.JSONDecodeError, JudgeError):
            continue
    raise JudgeError("Rozhodčí nevrátil platný JSON verdikt.")


def validate_verdict(v: Any) -> dict[str, Any]:
    if not isinstance(v, dict):
        raise JudgeError("Verdikt není objekt.")
    winner = v.get("winner")
    if winner not in ("A", "B", "kombinace"):
        raise JudgeError(f"Neplatný vítěz: {winner!r}")
    tasks = v.get("tasks") or []
    if not isinstance(tasks, list):
        raise JudgeError("tasks musí být seznam.")
    clean_tasks = []
    for t in tasks:
        if not isinstance(t, dict) or t.get("side") not in ("A", "B"):
            raise JudgeError(f"Neplatný úkol: {t!r}")
        clean_tasks.append(
            {
                "side": t["side"],
                "title": str(t.get("title") or "Úkol").strip(),
                "description": str(t.get("description") or "").strip(),
            }
        )
    return {
        "winner": winner,
        "reasoning": str(v.get("reasoning") or "").strip(),
        "tasks": clean_tasks,
        "needs_approval": bool(v.get("needs_approval")),
    }


# --- obrana proti zaujatosti rozhodčího a deterministická pravidla ---------------
_SWAP = {"A": "B", "B": "A"}


def swap_sides(debate: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Kopie debaty s prohozenými štítky A↔B (pro druhé, kontrolní hodnocení)."""
    swapped = dict(debate)
    swapped["turns"] = [{**t, "label": _SWAP[t["label"]]} for t in debate["turns"]]
    # v rámci kola nech pořadí A, B, aby se prohodila i pozice v přepisu
    swapped["turns"].sort(key=lambda t: (t["round"], t["label"]))
    roles = {"A": debate["roles"]["B"], "B": debate["roles"]["A"]}
    return swapped, roles


def unswap_verdict(v: dict[str, Any]) -> dict[str, Any]:
    return {
        **v,
        "winner": _SWAP.get(v["winner"], v["winner"]),
        "tasks": [{**t, "side": _SWAP[t["side"]]} for t in v["tasks"]],
    }


_RISK_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("mění kontrakt (CONTRACT.md / rozhraní mezi částmi)", ("contract", "kontrakt", "rozhraní", "signatur", "app/main.py")),
    ("maže kód nebo soubory", ("smaž", "smazat", "odstraň", "odstranit", "delete", "remove ")),
    ("přidává nebo mění závislosti", ("závislost", "dependency", "requirements", "pyproject", "pip install")),
    ("sahá na konfiguraci agentů", (".claude", ".mcp.json", "claude.md", "hook")),
]


def risk_reasons(verdict: dict[str, Any]) -> list[str]:
    """Deterministická pravidla, kdy plán musí ručně schválit člověk (nezávisle na rozhodčím)."""
    text = " ".join(f"{t['title']} {t['description']}" for t in verdict["tasks"]).lower()
    return [label for label, needles in _RISK_PATTERNS if any(n in text for n in needles)]


def touches_contract(verdict: dict[str, Any]) -> bool:
    return any(r.startswith("mění kontrakt") for r in risk_reasons(verdict))
