# CONTRACT – rozhraní mezi UI a core

Tohle je dohoda mezi oběma částmi aplikace. Oba agenti ho čtou před prací.
**Změna tohoto souboru = změna rozhraní** → domluvte se přes `ask_peer`, nebo spusťte debatu.

## Rozdělení

| Část | Složka | Vlastník (role) |
|------|--------|-----------------|
| Uživatelské rozhraní | `app/ui/` | `ui` |
| Logika, data, ukládání | `app/core/` | `core` |
| Sdílené (jen po dohodě) | `app/main.py`, `CONTRACT.md` | oba |

## Funkce, které core poskytuje UI

<!-- Příklad formátu – smažte a nahraďte skutečnými funkcemi:

### `app.core.storage.save_project(project: Project) -> str`
- Uloží projekt, vrátí jeho id.
- Vyhazuje `ValueError`, když projekt nemá název.
-->

_Zatím žádné._

## Datové typy

_Zatím žádné._
