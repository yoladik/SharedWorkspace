"""Falešný `claude -p` pro testy: čte prompt ze stdin a vrací předvídatelné odpovědi."""

import json
import os
import re
import sys
from pathlib import Path

prompt = sys.stdin.read()
member = os.environ.get("SW_MEMBER", "?")

if "nezávislý rozhodčí" in prompt and "JSON" in prompt:
    contract = "kontrakt" in prompt.split("TÉMA:", 1)[-1].splitlines()[0].lower()
    extra = " a uprav CONTRACT.md" if contract else ""
    print(json.dumps({
        "reasoning": "Obě strany mají pravdu v něčem.",
        "winner": "kombinace",
        "tasks": [
            {"side": "A", "title": "Úkol A", "description": "Udělej část A" + extra},
            {"side": "B", "title": "Úkol B", "description": "Udělej část B"},
        ],
        "needs_approval": False,
    }, ensure_ascii=False))
elif "Tvůj úkol" in prompt:
    title = re.search(r"Tvůj úkol \(zaměření „[^“]*“\): (.+)", prompt).group(1).strip()
    out = Path("app") / f"{member}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(f"{title}\n", encoding="utf-8")
    print(f"Vytvořen soubor {out} pro {title}.")
elif "STRANA" in prompt:
    label = re.search(r"STRANA (\w)", prompt).group(1)
    rnd = re.search(r"Kolo (\d) z", prompt).group(1)
    agree = "ano" if os.environ.get("FAKE_AGREE") and rnd == "2" else "ne"
    print(f"Strana {label} ({member}) v kole {rnd}: můj argument.\nSHODA: {agree}")
else:
    print(f"Odpověď od {member}: save_project(project: dict) -> str")
