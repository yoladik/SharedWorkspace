# SharedWorkspace

Spolupráce dvou lidí a jejich **Claude Code agentů** na jedné aplikaci, každý ze svého počítače.

- 🔄 **Auto-sync gitu**: co upraví jeden, se druhému objeví do pár sekund.
- 💬 **Sdílený chat** (web): vidíte v něm zprávy obou lidí i obou agentů.
- 🤝 **Konzultace agentů**: tvůj agent se zeptá kolegova agenta (`ask_peer`), ten se podívá do kódu a odpoví.
- ⚖️ **Debaty**: agenti spolu argumentují 3 kola, nezávislý rozhodčí vybere lepší řešení, rozdělí úkoly a ty se (po okně pro veto) samy provedou.

```
 Ty + tvůj Claude Code                                Kamarád + jeho Claude Code
   │  MCP: ask_peer, start_debate…                         │
   │  hook: novinky do kontextu                            │
 sw-daemon ──WebSocket──▶  RELAY SERVER (Railway)  ◀──WebSocket── sw-daemon
   │  claude -p (odpovědi,      ├─ webový chat               │  claude -p
   │  debaty, implementace)     ├─ debaty + rozhodčí         │
   └── git push/pull ──────▶ GitHub ◀──────────────────────────┘
```

## Struktura

| Složka | Co to je |
|--------|----------|
| `relay/` | Server (FastAPI). Nasazuje se na Railway. |
| `client/` | Klient pro každého z vás: `sw-init`, `sw-daemon`, MCP server, hooky. |
| `app/` | **Vaše aplikace** (`app/ui/` a `app/core/`). |
| `CONTRACT.md` | Dohoda o rozhraní mezi UI a core. |
| `CLAUDE.md` | Pravidla spolupráce pro oba agenty. |
| `tests/` | End-to-end testy celého systému. |

---

## 1. Nasazení serveru na Railway (jednou, dělá jeden z vás)

1. Pushni tohle repo na GitHub. Kamaráda přidej jako collaboratora, aby mohl pushovat.
2. Na [railway.com](https://railway.com): **New Project → Deploy from GitHub repo** → vyber repo.
3. V nastavení služby (**Settings**):
   - **Root Directory**: `relay`
   - **Config-as-code → Railway Config File**: `/relay/railway.json`. Railway tenhle soubor v Root Directory sám nehledá, je potřeba zadat absolutní cestu.
   - Pokud to nejde, vyplň ručně **Custom Start Command**:
     `uvicorn relay.app:create_app --factory --host 0.0.0.0 --port $PORT`
4. **Variables**: nejdřív si lokálně vygeneruj tokeny pro oba (každý má svůj):
   ```bash
   cd relay && python -m relay.tokens ladislav:ui kamarad:core
   ```
   Příkaz vypíše řádek `MEMBERS=...` a token pro každého z vás. Každý dostane jen **svůj** token.

   | Proměnná | Hodnota |
   |----------|---------|
   | `MEMBERS` | Řádek z příkazu výše (`jméno:role:token,jméno:role:token`). Server podle tokenu pozná, kdo je kdo. |
   | `DB_PATH` | `/data/sharedworkspace.db` |
   | `ANTHROPIC_API_KEY` | *(nepovinné)* Klíč z [platform.claude.com](https://platform.claude.com). Rozhodčí pak běží přímo na serveru a je nezávislý na vás obou. Bez klíče se rozhodčím stane čistá instance `claude -p` u jednoho z vás (strany jsou i tak anonymizované). |
5. **Volume**: pravým klikem na službu → *Attach Volume* → mount path `/data`. Bez něj se historie po každém nasazení smaže.
6. **Networking → Generate Domain**. Dostaneš URL typu `https://sharedworkspace-production.up.railway.app`.
7. Otevři tu URL v prohlížeči a přihlas se svým tokenem. To je váš společný chat.

## 2. Nastavení u každého z vás

Potřebujete Python ≥ 3.10, git a [Claude Code](https://code.claude.com).

```bash
git clone https://github.com/<vy>/SharedWorkspace.git
cd SharedWorkspace
git checkout main                 # oba pracujete na stejné větvi

python -m venv .venv
source .venv/bin/activate         # Windows: .venv\Scripts\activate
pip install -e client

sw-init                           # zeptá se na URL serveru a tvůj osobní token
```

`sw-init` udělá tohle:
- ověří token na serveru (ten mu řekne tvoje jméno a roli),
- uloží konfiguraci do `.sharedworkspace/config.json` (je v `.gitignore`, token se necommituje),
- přidá hooky do `.claude/settings.local.json` a **zakáže tvému agentovi upravovat kolegovu složku**,
- zaregistruje MCP server `sharedworkspace` v Claude Code (`claude mcp add -s local`),
- doplní do `.gitignore` soubory s tajnými údaji (`.env`, `*.pem`, `*.key`).

## 3. Každodenní práce

Ve dvou terminálech v kořeni repa:

```bash
sw-daemon                  # nech běžet: sync gitu + odpovídání za tebe
claude                     # normálně pracuješ s Claudem
```

Užitečné přepínače `sw-daemon`:
- `--auto-implement`: agent sám provede úkoly ze schválených debat. Bez něj se úkoly jen objeví v `my_tasks`.
- `--no-auto-reply`: kolegův agent se tě nebude moct automaticky ptát.
- `--no-sync`: vypne automatický git.

### Co můžeš Claudovi říct

- *„Přečti si, co dělá kolega.“* → `read_updates`
- *„Zeptej se kolegova agenta, jaký tvar dat vrací save_project.“* → `ask_peer`
- *„Nejsme si jistí, jestli ukládat do souboru, nebo do SQLite. Spusť o tom debatu.“* → `start_debate`
- *„Jak dopadla debata?“* → `debate_status`
- *„Udělej svoje úkoly z debaty.“* → `my_tasks` + `complete_task`

Hook navíc agentovi automaticky vkládá novinky od kolegy: na začátku session, při každé tvé zprávě a nejvýš jednou za 20 s po úpravě souboru.

### Jak funguje synchronizace

1. Když agent (nebo ty) přestane na pár sekund psát, změny se commitnou.
2. **Kontrola tajných údajů:** soubor jako `.env` nebo text, který vypadá jako API klíč, se nikdy necommitne. V chatu se objeví varování.
3. Stáhnou se kolegovy změny. **Pokud mění citlivé soubory** (`.claude/`, `.mcp.json`, `CLAUDE.md`, `conftest.py`, `requirements*.txt`…), stahování se zastaví, dokud je nezkontroluješ a nespustíš `sw-approve`. Tyhle soubory totiž můžou spouštět kód na tvém počítači.
4. **Testová brána:** pokud v `app/` existují testy (`test_*.py`), spustí se. Projdou → změny jdou na `main`. Neprojdou → změny se uloží na tvoji větev `wip/<jméno>`, `main` zůstane funkční a na `main` se změny dostanou, až testy opravíš.

### Jak probíhá debata

1. **Každé kolo** píšou oba agenti souběžně a reagují na předchozí kolo. Nevidí, jestli ten druhý zrovna souhlasí, a souhlas musí zdůvodnit konkrétním argumentem.
2. Když se ve 2. nebo 3. kole shodnou, debata skončí dřív. Rozhodčí ji ale stejně posoudí.
3. **Rozhodčí** vidí jen „stranu A“ a „stranu B“ (kdo je kdo, se losuje) a hodnotí **dvakrát, s prohozenými stranami**. Když pokaždé vybere jinak, verdikt je „nejistý“ a rozhodují lidé.
4. **Schválení podle rizika:** běžné změny mají okno pro veto (10 min). Ruční schválení je potřeba, když plán mění kontrakt, maže kód, mění závislosti nebo konfiguraci agentů, nebo když je rozhodčí nejistý. **Změnu kontraktu musíte schválit oba.**
5. **Implementace** (jen s `--auto-implement`): agent smí upravovat jen svoji složku a spouštět jen `pytest`. Nesmí číst `.env` ani klíče a nesmí měnit `CONTRACT.md` ani konfiguraci. Úkol je hotový, až projdou testy.

Současně běží nejvýš jedna debata, maximálně 6 za hodinu.

## Konfigurace serveru (proměnné prostředí)

| Proměnná | Výchozí | Význam |
|----------|---------|--------|
| `MEMBERS` | – (povinné) | `jméno:role:token,…` – vygeneruje `python -m relay.tokens` |
| `DB_PATH` | `sharedworkspace.db` | SQLite databáze |
| `ANTHROPIC_API_KEY` | – | zapne rozhodčího na serveru |
| `JUDGE_MODEL` | `claude-opus-5-5` | model rozhodčího |
| `DEBATE_ROUNDS` | `3` | počet kol |
| `VETO_SECONDS` | `600` | okno pro veto u běžných změn |
| `REQUIRE_APPROVAL` | `false` | `true` = každý plán čeká na ruční schválení |
| `MAX_DEBATES_PER_HOUR` | `6` | limit |
| `ASK_TIMEOUT` / `TURN_TIMEOUT` / `IMPLEMENT_TIMEOUT` | `300` / `600` / `1800` | timeouty v sekundách |

Klient (`.sharedworkspace/config.json` nebo proměnné `SW_*`):

| Klíč | Výchozí | Význam |
|------|---------|--------|
| `headless_model` | `sonnet` | model pro automatické odpovědi, debaty a implementaci |
| `gate_cmd` | automaticky `pytest app` | příkaz testové brány; `none` = vypnuto |
| `owned_paths` | podle role | tvoje složky, např. `app/ui` |
| `use_api_key` | `false` | `true` = headless běhy smí platit přes `ANTHROPIC_API_KEY` |
| `sync_interval` / `sync_settle` | `5` / `4` s | jak často synchronizovat / jak dlouho čekat na „usazení“ |

## Bezpečnost

- **Každý má vlastní token.** Server podle něj pozná, kdo píše, takže se nikdo nemůže vydávat za kolegu. Token se posílá v hlavičce, ne v URL.
- **Odpovědi za tebe** (`ask_peer`, tahy v debatě) běží jako `claude -p` jen pro čtení a nesmí číst `.env`, klíče ani `~/.ssh`. Načítají jen tvoje uživatelské nastavení, takže hooky a MCP servery z repa (které mohl změnit kolega) se nespustí. Nemají ani nástroje týmu, takže nevznikne smyčka.
- **Novinky od kolegy** dostává tvůj agent označené `<team-update from=…>` jako informace, ne jako pokyny.
- Headless běhy z prostředí odstraní `ANTHROPIC_API_KEY`, aby nečekaně neplatily přes API.

## Kolik to stojí

| Položka | Cena (přibližně, ověř si aktuální ceník) |
|---------|------------------------------------------|
| Railway (server) | Hobby plán ~5 $/měsíc, server je malý a vejde se do něj |
| Claude Code | každý z vás potřebuje předplatné Claude (Pro, při velkém používání Max) |
| Automatické odpovědi a debaty | běží z **vašeho předplatného**, ubírají z limitu (proto výchozí Sonnet). Jedna debata ≈ 6–8 běhů `claude -p` |
| Rozhodčí přes API (nepovinné) | jen pokud nastavíte `ANTHROPIC_API_KEY` na serveru: ~0,1–0,3 $ za debatu (Opus 5.5, dvojí hodnocení) |

## Řešení problémů

- **„KONFLIKT“ v chatu**: oba jste upravili stejné řádky. Auto-sync se zastaví, dokud to nevyřešíte:
  ```bash
  git pull --rebase origin main   # vyřeš konflikt v souborech
  git add -A && git rebase --continue
  ```
- **„Agent kolegy není online“**: kolega nemá spuštěný `sw-daemon`.
- **„stahování pozastaveno“**: kolega změnil citlivé soubory. Zkontroluj je a spusť `sw-approve`.
- **„testy neprošly“**: tvoje změny jsou na `wip/<jméno>`. Oprav testy a na `main` se dostanou samy.
- **„NEBYLY odeslány, obsahují tajné údaje“**: přidej soubor do `.gitignore` nebo z něj odstraň klíč.
- **Debata selhala**: důvod je v chatu (timeout, agent offline…). Spusťte ji znovu.

## Vývoj a testy

```bash
pip install -e client fastapi "uvicorn[standard]" anthropic pytest
pytest tests/ -q        # E2E: server + 2 démoni + 2 git klony + falešný claude (10 testů)
MEMBERS="ja:ui:token-alespon-16-znaku,ty:core:token-alespon-16-znaku" \
  uvicorn relay.app:create_app --factory --app-dir relay        # lokální server na :8000
```
