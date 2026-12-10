"""Texty promptů pro agenty a rozhodčího."""

from __future__ import annotations

from typing import Any

AGREE_YES = "SHODA: ano"
AGREE_NO = "SHODA: ne"


def ask_prompt(question: str, asker: str, asker_role: str, my_role: str) -> str:
    return f"""Jsi agent člena týmu se zaměřením na „{my_role}“ ve sdíleném projektu.
Agent kolegy ({asker}, zaměření „{asker_role}“) se tě ptá na konzultaci.

OTÁZKA:
{question}

Než odpovíš, podívej se do relevantního kódu v repozitáři (Read/Grep/Glob) a do CONTRACT.md.
Odpověz věcně a konkrétně (odkazy na soubory, názvy funkcí, signatury), maximálně ~250 slov.
Pokud si nejsi jistý nebo by šlo o zásadní změnu rozhraní, řekni to otevřeně a doporuč spustit debatu.
Nic neupravuj, jen odpovídej."""


def _transcript(turns: list[dict[str, Any]]) -> str:
    if not turns:
        return "(zatím nic)"
    parts = []
    for t in turns:
        parts.append(f"--- Kolo {t['round']}, strana {t['label']} ---\n{t['text'].strip()}")
    return "\n\n".join(parts)


def debate_turn_prompt(
    topic: str,
    context: str,
    label: str,
    role: str,
    round_no: int,
    max_rounds: int,
    turns: list[dict[str, Any]],
) -> str:
    opponent = "B" if label == "A" else "A"
    if round_no == 1:
        task = (
            "Toto je první kolo: nezávisle navrhni své řešení a zdůvodni ho. "
            "Návrh protistrany zatím neznáš."
        )
    else:
        task = (
            f"Reaguj na argumenty strany {opponent} z předchozího kola: kde má pravdu, kde ne a proč. "
            "Protistrana teď píše souběžně s tebou, její aktuální tah neuvidíš. "
            "Můžeš svůj návrh upravit nebo spojit s jejím."
        )
    return f"""Účastníš se technické debaty o sdíleném projektu jako STRANA {label}.
Tvoje zaměření v týmu: „{role}“. Debatu na konci posoudí nezávislý rozhodčí.

TÉMA: {topic}
KONTEXT: {context or "(žádný)"}

Kolo {round_no} z {max_rounds}. {task}

DOSAVADNÍ PRŮBĚH:
{_transcript(turns)}

Pravidla:
- Nejdřív si prohlédni relevantní kód (Read/Grep/Glob) a CONTRACT.md, argumentuj konkrétně (soubory, funkce, dopady).
- Maximálně ~250 slov. Nic v repozitáři neupravuj.
- Hájíš potřeby své části projektu („{role}“): co musí platit, aby tvoje část fungovala a šla rozumně udržovat.
- Drž svůj názor, dokud tě protistrana věcně nepřesvědčí. Zdvořilost ani sebejistota protistrany nejsou důvod ustoupit.
- Pokud tě přesvědčila, napiš KONKRÉTNĚ který argument nebo důkaz (soubor, funkce, test) a proč. Bez toho souhlas neplatí.
- Pokud to jde, podlož tvrzení odkazem na konkrétní soubor nebo navrhni test, který spor rozhodne.
- Úplně poslední řádek odpovědi musí být přesně „{AGREE_YES}“ (souhlasíš s protistranou / máte společné řešení) nebo „{AGREE_NO}“."""


def parse_agreement(text: str) -> bool:
    lines = [l.strip().lower() for l in text.strip().splitlines() if l.strip()]
    if not lines:
        return False
    return lines[-1].replace("*", "").startswith(AGREE_YES.lower())


JUDGE_SYSTEM = """Jsi nezávislý rozhodčí technických debat ve dvoučlenném vývojářském týmu.
Strany jsou anonymizované jako A a B. Neznáš jejich autory a nesmíš se snažit je odhadnout.
Hodnoť podle: správnosti, jednoduchosti, souladu s existujícím kódem a CONTRACT.md,
dopadu na uživatele a rizika (konflikty, rozbití rozhraní). Délka ani sebejistota argumentu nejsou kritérium.
Tvrzení podložené odkazem na konkrétní soubor, funkci nebo test má větší váhu než obecná úvaha.
Můžeš zvolit A, B, nebo „kombinace“. Kombinaci vol jen tehdy, když je to soudržné řešení,
ne kompromis „napůl“ – a v zdůvodnění napiš, proč do sebe části zapadají.
Nejdřív napiš zdůvodnění (reasoning), teprve pak rozhodni.
Pak napiš konkrétní plán: krátké, samostatně proveditelné úkoly, každý přiřazený straně A nebo B
(úkoly patří té straně, jejíž zaměření odpovídá – viz zaměření stran). needs_approval nastav na true,
pokud rozhodnutí mění veřejné rozhraní mezi částmi, strukturu dat, mazání souborů nebo je jinak riskantní."""


def judge_user_prompt(debate: dict[str, Any], side_roles: dict[str, str]) -> str:
    return f"""TÉMA: {debate['topic']}
KONTEXT: {debate.get('context') or '(žádný)'}
ZAMĚŘENÍ STRAN: A = „{side_roles['A']}“, B = „{side_roles['B']}“

PŘEPIS DEBATY:
{_transcript(debate['turns'])}"""


JUDGE_JSON_INSTRUCTIONS = """
Odpověz POUZE jedním JSON objektem (bez dalšího textu, bez markdownu) v tomto tvaru:
{"reasoning": "zdůvodnění, max ~200 slov",
 "winner": "A" | "B" | "kombinace",
 "tasks": [{"side": "A" | "B", "title": "krátký název", "description": "co přesně udělat"}],
 "needs_approval": true | false}"""

VERDICT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        # pořadí je záměrné: model nejdřív zdůvodní, pak rozhodne
        "reasoning": {"type": "string"},
        "winner": {"type": "string", "enum": ["A", "B", "kombinace"]},
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "side": {"type": "string", "enum": ["A", "B"]},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["side", "title", "description"],
                "additionalProperties": False,
            },
        },
        "needs_approval": {"type": "boolean"},
    },
    "required": ["reasoning", "winner", "tasks", "needs_approval"],
    "additionalProperties": False,
}


def implement_prompt(debate: dict[str, Any], task: dict[str, Any], role: str) -> str:
    verdict = debate.get("verdict") or {}
    return f"""Tým rozhodl debatou o tématu: {debate['topic']}
Zdůvodnění rozhodčího: {verdict.get('reasoning', '')}

Tvůj úkol (zaměření „{role}“): {task['title']}
{task['description']}

Pravidla:
- Drž se CONTRACT.md a pracuj jen ve své části projektu (jiné soubory ti stejně nepůjde upravit).
- CONTRACT.md ani cizí část NEMĚŇ. Pokud úkol vyžaduje změnu rozhraní, nic nevymýšlej a v shrnutí napiš,
  jakou změnu kontraktu navrhuješ – lidé ji musí schválit zvlášť.
- Udělej co nejmenší změnu, která úkol splní. Pokud existují testy, spusť je (pytest) a přidej test na novou funkci.
- Necommituj, o git se stará automatická synchronizace.
- Na konci napiš stručné shrnutí (2–5 vět), co jsi změnil a v jakých souborech."""
