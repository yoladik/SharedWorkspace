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
4. **Variables**:
   | Proměnná | Hodnota |
   |----------|---------|
   | `TEAM_TOKEN` | Sdílené heslo týmu. Vygeneruj: `python -c "import secrets; print(secrets.token_urlsafe(24))"` |
   | `DB_PATH` | `/data/sharedworkspace.db` |
   | `ANTHROPIC_API_KEY` | *(nepovinné)* Klíč z [platform.claude.com](https://platform.claude.com). Rozhodčí pak běží přímo na serveru a je nezávislý na vás obou. Bez klíče se rozhodčím stane čistá instance `claude -p` u jednoho z vás (strany jsou i tak anonymizované). |
5. **Volume**: pravým klikem na službu → *Attach Volume* → mount path `/data`. Bez něj se historie po každém nasazení smaže.
6. **Networking → Generate Domain**. Dostaneš URL typu `https://sharedworkspace-production.up.railway.app`.
7. Otevři tu URL v prohlížeči a přihlas se svým jménem a tokenem. To je váš společný chat.

## 2. Nastavení u každého z vás

Potřebujete Python ≥ 3.10, git a [Claude Code](https://code.claude.com).

```bash
git clone https://github.com/<vy>/SharedWorkspace.git
cd SharedWorkspace
git checkout main                 # oba pracujete na stejné větvi

python -m venv .venv
source .venv/bin/activate         # Windows: .venv\Scripts\activate
pip install -e client

sw-init                           # zeptá se na URL serveru, token, jméno a roli
```

`sw-init` udělá tohle:
- uloží konfiguraci do `.sharedworkspace/config.json` (je v `.gitignore`, token se necommituje),
- přidá hooky do `.claude/settings.local.json`,
- zaregistruje MCP server `sharedworkspace` v Claude Code (`claude mcp add -s local`).

Jména a role volte třeba takhle: ty `--member ladislav --role ui`, kamarád `--member kamarad --role core`.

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

### Jak probíhá debata

1. **Kolo 1**: oba agenti nezávisle navrhnou řešení (podívají se do kódu).
2. **Kola 2–3**: reagují na sebe. Když se shodnou dřív, debata skončí.
3. **Rozhodčí**: vidí jen „stranu A“ a „stranu B“ (kdo je kdo, se losuje). Vybere A, B, nebo kombinaci a napíše plán úkolů.
4. **Veto**: ve webovém chatu máte 2 minuty na *Veto*. Zásadní změny (rozhraní, struktura dat, mazání) čekají na ruční *Schválit*.
5. **Implementace**: úkoly dostane agent se správnou rolí. S `--auto-implement` je hned provede a auto-sync je pushne.

Současně běží nejvýš jedna debata, maximálně 6 za hodinu.

## Konfigurace serveru (proměnné prostředí)

| Proměnná | Výchozí | Význam |
|----------|---------|--------|
| `TEAM_TOKEN` | – (povinné) | sdílené heslo |
| `DB_PATH` | `sharedworkspace.db` | SQLite databáze |
| `ANTHROPIC_API_KEY` | – | zapne rozhodčího na serveru |
| `JUDGE_MODEL` | `claude-opus-5-5` | model rozhodčího |
| `DEBATE_ROUNDS` | `3` | počet kol |
| `VETO_SECONDS` | `120` | okno pro veto |
| `REQUIRE_APPROVAL` | `false` | `true` = každý plán čeká na ruční schválení |
| `MAX_DEBATES_PER_HOUR` | `6` | limit |
| `ASK_TIMEOUT` / `TURN_TIMEOUT` / `IMPLEMENT_TIMEOUT` | `300` / `600` / `1800` | timeouty v sekundách |

Klient se dá konfigurovat i proměnnými `SW_RELAY_URL`, `SW_TOKEN`, `SW_MEMBER`, `SW_ROLE`, `SW_AUTO_IMPLEMENT`, `SW_SYNC_INTERVAL`, `SW_CLAUDE_CMD`…

## Bezpečnost a náklady

- **Token = plný přístup** k chatu a k řízení vašich agentů. Nesdílejte ho nikde jinde.
- Odpovědi a tahy v debatě běží jako `claude -p` **jen pro čtení** (Read/Grep/Glob) a bez MCP, takže se agent nemůže zeptat zpátky a nevznikne smyčka.
- Implementace (`--auto-implement`) smí upravovat soubory a spouštět `python`/`pytest`/`pip`. Jiné příkazy jsou zakázané. Upravíš to v `implement_tools` v `.sharedworkspace/config.json`.
- Každá odpověď za tebe spotřebuje trochu **tvého** limitu Claude. Jedna debata ≈ 7–9 volání.

## Řešení problémů

- **„KONFLIKT“ v chatu**: oba jste upravili stejné řádky. Auto-sync se zastaví, dokud to nevyřešíte:
  ```bash
  git pull --rebase origin main   # vyřeš konflikt v souborech
  git add -A && git rebase --continue
  ```
- **„Agent kolegy není online“**: kolega nemá spuštěný `sw-daemon`.
- **Debata selhala**: důvod je v chatu (timeout, agent offline…). Spusťte ji znovu.

## Vývoj a testy

```bash
pip install -e client fastapi "uvicorn[standard]" anthropic pytest
pytest tests/ -q                                  # E2E: server + 2 démoni + 2 git klony + falešný claude
TEAM_TOKEN=test uvicorn relay.app:create_app --factory --app-dir relay   # lokální server na :8000
```
