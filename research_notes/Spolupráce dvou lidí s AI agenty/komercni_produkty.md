# Komerční produkty a oficiální funkce pro multiplayer / kolaborativní AI kódování (stav k 12/2026)

Legenda funkcí zadání: (1) sdílený kanál lidé+agenti, (2) téměř real-time sync kódu mezi 2 stroji, (3) dělení rolí UI/backend vázané kontraktem, (4) agent-to-agent dotaz napříč uživateli bez člověka, (5) debata agentů + soudce + veto okno + auto-implementace.

Poznámka k metodě: Oficiální dokumentace Claude Code byla přečtena celá (agent-teams, cross-session-messaging). zed.dev a conductor.build nebyly z výzkumného prostředí dostupné (síťový blok), takže informace o Zed Delta a Conductor Cloud pocházejí ze shrnutí vyhledávače a sekundárních zdrojů. Řada položek z 2. pol. 2026 je doložena jen sekundárními zdroji (agregátory, tech press); je to u nich označeno.

## 1. Anthropic Claude Code: co oficiálně existuje a co to umožní dvěma lidem

### Takeaway
Claude Code má silné stavební bloky pro komunikaci agent-agent (agent teams, cross-session messaging přes `SendMessage`/`ListAgents`, Remote Control, Slack, cloud sessions), ale **všechny jsou omezené na sessions jednoho uživatele / jednoho účtu** (agent teams dokonce na jednu lead session na jednom stroji). Oficiální funkce, kdy můj agent napíše agentovi kolegy (jiný účet), neexistuje; funkce (1), (2), (3) a (5) v podobě ze zadání nejsou produktové a musí se postavit nad hooky/MCP.

### Cited Findings
**Agent teams (experimentální)**
- Agent teams jsou „experimental and disabled by default“, zapínají se `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`; mají známá omezení kolem resume, koordinace úkolů a shutdownu — [Claude Code docs: agent teams](https://code.claude.com/docs/en/agent-teams)
- Architektura: jedna session = team lead, teammates jsou samostatné Claude Code instance s vlastním kontextem; sdílený task list (pending/in progress/completed, závislosti, claimování s file lockingem) a „mailbox“ – JSON soubor `~/.claude/teams/{team-name}/inboxes/{agent-name}.json` — [agent teams](https://code.claude.com/docs/en/agent-teams)
- Teammates si posílají zprávy přímo mezi sebou (`SendMessage`), člověk může psát kterémukoli teammate přímo — [agent teams](https://code.claude.com/docs/en/agent-teams)
- Omezení: „One team per session… You can't … share a team across sessions“, „No nested teams“, „Lead is fixed“; team config a task list jsou uloženy lokálně v `~/.claude/` → tým běží na jednom stroji pod jedním uživatelem; split-pane režim vyžaduje tmux nebo iTerm2 — [agent teams](https://code.claude.com/docs/en/agent-teams)
- Doporučený pattern „Investigate with competing hypotheses“: spawn 5 teammates, „have them talk to each other to try to disprove each other's theories, like a scientific debate“ – tedy debata je podporována promptem, ne jako formální mechanismus se soudcem/kolami — [agent teams](https://code.claude.com/docs/en/agent-teams)
- Plan approval: teammate v plan mode posílá „plan approval request“ leadovi; ve výchozím stavu Claude Code plán schválí automaticky bez review leadem — [agent teams](https://code.claude.com/docs/en/agent-teams)
- Hooky pro quality gates: `TeammateIdle`, `TaskCreated`, `TaskCompleted` (exit code 2 = zablokovat a poslat feedback) — [agent teams](https://code.claude.com/docs/en/agent-teams)
- Doporučení: „Two teammates editing the same file leads to overwrites. Break the work so each teammate owns a different set of files.“; začít 3–5 teammates; tokenové náklady rostou lineárně — [agent teams](https://code.claude.com/docs/en/agent-teams)

**Cross-session messaging (GA v rámci CLI, zapnuto automaticky)**
- Claude může poslat zprávu z jedné „vaší“ session do jiné (`ListAgents` + `SendMessage`); vyžaduje v2.1.224+ (macOS/Linux/WSL2), v2.1.234+ (Windows); „When a session meets the requirements, messaging is on with nothing to enable“ — [Cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)
- Zpráva je jen plain text, ne historie ani soubory; příjemce ji čte mezi tool cally nebo z ní spustí nový turn, pokud je idle; příjemce může odpovědět `SendMessage` — [Cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)
- Cíle: subagenti, teammates, „your other local sessions“, „your cloud sessions“ a „your Remote Control sessions on other machines“. Na stejném stroji jde zpráva přes per-session Unix socket (nikdy přes servery Anthropicu); na jiný stroj / do cloudu přes servery Anthropicu a Remote Control — [Cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)
- Omezení na jednoho uživatele: socket je omezen na OS uživatele („on a shared machine another user's sessions can't deliver to it“); sessions mimo stroj jsou dostupné jen přes Remote Control s přihlášením claude.ai – dokumentace mluví výhradně o „your sessions“ — [Cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)
- Bezpečnost: příchozí zpráva „can't approve anything“, příkazy v textu se nespouští, permission prompty platí dál; nastavení `crossSessionInbound` = accept/hold/refuse; `isolatePeerMachines` vyžaduje schválení před odesláním mimo stroj — [Cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)
- Cloud session nemůže odpovědět `SendMessage` na zprávu z jiného stroje; pro odpověď z jiného stroje musí být odesílatel připojen k Remote Control — [Cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)
- Ochrana proti smyčkám: rate limit per sender, max 50 zpráv ve frontě; ale „two sessions that answer each other slowly enough not to be throttled can exchange thousands of messages without a prompt from you“ (každá zpráva stojí usage) — [Cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)
- `notify_when_idle`: session si může nechat poslat jednu notifikaci, až jiná session na stejném stroji dokončí práci — [Cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)
- Hooky/skripty mohou posílat do vlastní session přes socket `CLAUDE_CODE_MESSAGING_SOCKET` + token `CLAUDE_CODE_MESSAGING_TOKEN` — [Cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)

**Slack, web, sdílení**
- Zmínka @Claude ve Slacku s coding požadavkem vytvoří Claude Code session na claude.ai/code, Claude sbírá kontext z vlákna a kanálu, posílá status update zpět do vlákna a na konci odkaz na session + PR; pro Team/Enterprise jsou sessions ze Slacku automaticky viditelné organizaci — [Claude Code docs: Slack](https://code.claude.com/docs/en/slack.md); [Claude blog: Claude Code and Slack](https://claude.com/blog/claude-code-and-slack)
- Claude Code on the web je „research preview“ pro Pro, Max, Team a Enterprise (premium/Chat+Claude Code seats); `--teleport` stáhne cloud session do terminálu (jednosměrně), `--cloud` vytvoří novou cloud session; organizace se Zero Data Retention cloud sessions používat nemohou — [Claude Code on the web](https://code.claude.com/docs/en/claude-code-on-the-web)
- Dokumentace zmiňuje „Channels“ = push externích událostí (CI, chat zprávy) do session — [Cross-session messaging – Related resources](https://code.claude.com/docs/en/cross-session-messaging)

### Inferences
- Pro scénář „2 lidé, 2 agenti“ Claude Code oficiálně pokrývá: (1) částečně – Slack integrace dává sdílenou viditelnost cloud sessions v kanálu, ale ne lokálních sessions dvou lidí; (4) jen v rámci jednoho účtu – mezi dvěma různými účty nic oficiálního; (5) jen jako prompt pattern (agent teams „debate“), bez soudce, kol a veto okna; (2) a (3) nejsou produktové funkce (sync řeší git/GitHub ručně, kontrakty jen přes CLAUDE.md).
- Hooky (SessionStart, UserPromptSubmit, TaskCompleted…), MCP a inbox socket jsou přesně ta rozhraní, přes která se dá postavit vlastní relay mezi dvěma účty (což je přístup SharedWorkspace) – Anthropic tuto vrstvu sám nedodává.
- Komunitní plugin `agent-talk` (viz kap. 3) vyplňuje mezeru „agent-to-agent napříč stroji/organizacemi“ pro Claude Code.

### Gaps
- Nenašel jsem oficiální „session sharing“ s jiným uživatelem pro lokální CLI session (v docs web je zmíněna sekce sdílení, obsah jsem neověřil).
- Ceny Claude Code (Pro/Max/Team) nebyly v tomto běhu ověřeny ze zdroje.

## 2. Ostatní dodavatelé: Cursor, GitHub Copilot, Devin/Windsurf, Replit, Zed, Amp, OpenAI Codex, Conductor a další

### Takeaway
Trend 2026 je „multiplayer agent“: více lidí vidí a řídí **téhož** (cloudového) agenta nebo sdílenou nástěnku úkolů agentů (Cursor multiplayer cloud agents, Conductor Cloud, Zed Delta, Replit task board, Amp workspace threads, GitHub Agent HQ/Mission Control). Žádný z ověřených produktů ale neimplementuje model „každý člověk má vlastního agenta a agenti spolu vyjednávají“ (funkce 4) ani debatu se soudcem (funkce 5). Sync kódu se typicky řeší izolovanými cloud sandboxy/větvemi a merge přes PR, ne živým git syncem mezi dvěma laptopy.

### Cited Findings
**Cursor**
- Multiplayer cloud agents (počátek 12/2026, data se mezi zdroji liší 27.11.–7.12.): spoluhráči zmíní agenta ve Slacku, Teams, Linear, GitHubu nebo Jira a mohou se k běžícímu agentovi připojit a řídit ho; agenti ze sdílených ploch běží pod týmovým service accountem, schvalovací prompty jdou soukromě tomu, kdo řídí, commity/PR jsou připsány jemu; nutné zapnout „Team Followups“; multiplayer agenti nenačítají osobní secrets/skills — [havoptic.com shrnutí](https://www.havoptic.com/r/cursor-multiplayer-slack); [aiweekly.co](https://aiweekly.co/alerts/cursor-makes-cloud-agents-multiplayer-across-slack-and-trackers); [ai-tldr.dev](https://ai-tldr.dev/releases/cursor-multiplayer-agents/) (sekundární zdroje, oficiální changelog jsem neotevřel)
- Projects multiplayer (10. 11. 2026, beta pro všechny): sdílená task board ukazuje, na čem pracují kolegové a jejich agenti, a PR ke každému úkolu — [unite.ai](https://unite.ai/cursor-adds-team-collaboration-and-agent-handoffs-to-projects) (sekundární)
- Dříve v 2026: Team MCP servery konfigurované adminem pro cloud agenty/IDE/CLI; sdílené canvasy (read-only odkaz) — [Cursor changelog](https://cursor.com/changelog/page/7)
- Pozor: některé zdroje uvádějí název „@Build“/„Grok Build“ a „Cursor (now Grok Build)“ – rebranding nebyl ověřen z oficiálního zdroje — [havoptic.com](https://www.havoptic.com/r/cursor-multiplayer-slack)

**GitHub Copilot / Agent HQ**
- Agent HQ (oznámeno na Universe, 28. 10. 2025): „Mission Control“ = jedno rozhraní pro zadávání, řízení a sledování více agentů (web, VS Code, mobil, CLI); launch partneři OpenAI, Anthropic, Google, xAI; governance na úrovni větví — [GitHub blog: Introducing Agent HQ](https://github.blog/news-insights/company-news/welcome-home-agents/); [SiliconANGLE](https://siliconangle.com/2025/10/28/github-tackles-vibe-coding-chaos-control-center-ai-coding-agents/)
- Lze spustit více sessions Copilot coding agenta souběžně; záložka Agents v repozitáři ukazuje všechny aktivní sessions (viditelné týmu) — [GitHub docs: agent management](https://docs.github.com/en/copilot/concepts/agents/coding-agent/agent-management); [GitHub changelog 26. 1. 2026](https://github.blog/changelog/2026-01-26-introducing-the-agents-tab-in-your-repository)
- Od 2/2026 lze na úkol nasadit více agentů (různých dodavatelů) a porovnat konkurenční přístupy — [Help Net Security](https://helpnetsecurity.com/2026/02/05/github-enables-coding-agents/)
- „Copilot Projects“ (Universe 2026) koordinuje více agentů se sdíleným kontextem napříč repozitáři; InfoWorld cituje studii, podle níž agenti při spolupráci dosahují ~30 % nižší úspěšnosti než samostatně a konflikty ve stejných souborech musí řešit vývojář — [InfoWorld](https://www.infoworld.com/article/4242710/github-bets-on-multi-agent-software-development-with-copilot-overhaul.html) (sekundární)
- Agents window: sessions vedle sebe v mřížce (weekly release 5. 10. 2026) — [GitHub changelog](https://github.blog/changelog/2026-10-09-github-copilot-weekly-releases-october-5)

**Devin / Windsurf (Cognition)**
- Windsurf přejmenován na „Devin Desktop“ 2. 6. 2026; Cascade nahrazen „Devin Local“ se subagenty — [Devin blog](https://devin.ai/blog/windsurf-is-now-devin-desktop)
- „Agent Command Center“ = Kanban všech lokálních a cloudových sessions; „Spaces“ seskupují sessions/PR/soubory per projekt se sdíleným kontextem (early feature) — [nocode.tech](https://www.nocode.tech/article/team-ai-coding-agents-just-arrived-devin-microsoft-and-augment-code-changed-the-game-heres-what-it-means-for-no-code); [DEV Community](https://dev.to/docdavkitty/devin-desktop-turns-the-ide-into-an-agent-command-center-and-opens-the-door-to-any-ai-coder-3660)
- Sessions lze startovat ze Slacku/Teams/Jira (Sessions API filtruje podle origin) — [DEV Community](https://dev.to/hassann/devin-vs-cursor-in-2026-windsurf-is-now-devin-desktop-ajo)

**Replit**
- Real-time multiplayer editace + Agent: úkoly každého spolupracovníka běží v izolované kopii projektu, ale systém „is aware of what other tasks exist“; všechny úkoly na jedné společné nástěnce; konflikty až při aplikaci úkolu zpět (Agent je řeší automaticky); Core = 1 background task najednou, Pro = až 10 paralelně — [Replit docs: collaboration](https://docs.replit.com/replitai/collaboration); [Replit docs: Build with teammates](https://docs.replit.com/replit-workspace/workspace-features/multiplayer)

**Zed / Zed Delta**
- Zed editor: real-time multiplayer editace (kurzory, edity živě); agent threads (vč. externích agentů přes ACP) jsou lokální pro uživatele – sdílení agent threadů v editoru jsem nenašel — [Zed docs: collaboration](https://zed.dev/docs/collaboration/overview.html); [Zed docs: external agents](https://zed.dev/docs/ai/external-agents.html)
- Delta: samostatná aplikace „multiplayer workspace for coding with agents“; private beta 12. 8. 2026, public beta 16. 9. 2026 („Replacing Pull Requests with Delta“); agenti jsou účastníci sdíleného threadu, thready na CRDT – spoluhráči i agenti se připojí odkazem a společně editují prompty; DeltaDB = verzovací vrstva spojující každou změnu kódu s konverzací, která ji vytvořila — [Zed blog: Introducing Delta](https://zed.dev/blog/introducing-delta); [Zed blog: Delta public beta](https://zed.dev/blog/delta-public-beta); [MindStudio](https://www.mindstudio.ai/blog/zed-delta-ai-coding-agent); [The New Stack](https://thenewstack.io/zed-delta-github-alternative/) (zed.dev nebyl dostupný pro přímé čtení; detaily ze shrnutí)
- Delta modely: Zed-hosted, ChatGPT Plus/Pro, GitHub Copilot, Grok, vlastní API klíče, lokální; přihlášení Claude předplatným „coming soon“; ceník neověřen (jeden agregátor $0 s vlastními klíči, jiný „not published“) — [aicoolies.com](https://aicoolies.com/tools/zed-delta); [ai-tldr.dev](https://ai-tldr.dev/releases/zed-delta/index.md)

**Amp (Sourcegraph spin-off)**
- Thready v týmovém workspace jsou ve výchozím stavu sdílené s workspace; admin může změnit default a zakázat sdílení ven; Enterprise má skupiny a per-group visibility; veřejné thready zrušeny (zůstává Unlisted odkaz) — [Amp docs: Thread Sharing](https://ampcode.com/docs/collaborate/thread-sharing); [Amp: The End of Public Threads](https://ampcode.com/news/end-of-public-threads)
- Amp má stránku „multiplayer“ a „Spaces“ (každý thread má hlasový/video hovor pro členy, kterým je viditelný) — [Amp docs: multiplayer](https://ampcode.com/docs/collaborate/multiplayer); [Amp docs: space](https://ampcode.com/docs/collaborate/space)

**OpenAI Codex**
- Slack integrace: tag Codex ve vlákně, sám sbírá kontext, vybere environment a odpoví odkazem na úkol v Codex cloud; Slack + Codex SDK pro Plus, Pro, Business, Edu, Enterprise — [OpenAI: Codex now generally available](https://openai.com/index/codex-now-generally-available)
- Ceny: 2. 4. 2026 Codex-only pay-as-you-go seats pro Business/Enterprise (bez rate limitů, účtováno podle tokenů); nové PAYG seats pro Business nedostupné od 24. 6. 2026 — [OpenAI: Codex flexible pricing for teams](https://openai.com/index/codex-flexible-pricing-for-teams/); [Codex pricing](https://developers.openai.com/codex/pricing)
- Specifickou funkci „sdílené týmové úkoly“ ani agent-to-agent mezi uživateli jsem nenašel.

**Conductor (Melty Labs)**
- Conductor Cloud spuštěn 30. 7. 2026 (alpha pro Pro 23. 7.): sdílení workspace odkazem (⌘⇧C), vidět kdo je aktivní, „prompt agents together in real-time“; každý agent v izolovaném cloud sandboxu (Vercel Sandbox, us-east-1); podporuje Claude Code, Codex, Cursor, OpenCode s vlastním předplatným/API klíči; jen Pro/Teams/Enterprise — [runtimewire](https://runtimewire.com/article/conductor-launches-multiplayer-cloud-workspaces-coding-agents); [Vercel case study](https://vercel.com/blog/how-conductor-moved-parallel-coding-agents-from-the-laptop-to-the-cloud-with-vercel-sandbox); [Conductor docs: collaboration](https://www.conductor.build/docs/cloud/collaboration)
- Changelog 4. 11. 2026: „Conductor is joining Meta“ a zmínka o odstranění „Conductor Cloud shutdown banner“ – budoucnost produktu nejistá — [Conductor changelog](https://www.conductor.build/changelog) (neověřeno přímým čtením)

**Další multiplayer-session nástroje (převážně jen sekundární zdroje)**
- OpenClaw 2.0: multiplayer WebUI, dva vývojáři otevřou tutéž živou session; role read/suggest/draft/participate — [VentureBeat](https://venturebeat.com/technology/openclaw-2-0-is-here-what-it-means-for-enterprises)
- Coshell (více lidí promptuje téhož agenta, prompty ve frontě s atribucí), Mira (sdílené sessions, jeden turn najednou), Mosaic (YC S26, sdílená paměť „Ocean“ napříč sessions Claude Code/Codex) — [wavect.io review](https://wavect.io/blog/mosaic-yc-s26-shared-agent-sessions-review/); [Mira](https://mirasim.ai/writing/multiplayer-coding-agents); [AgentConn blog](https://agentconn.com/blog/multiplayer-agents-shared-session-primitive/)

### Inferences
- Dominantní model trhu = **„jeden sdílený agent, více lidí“** (sdílená session/thread, fronta promptů, atribuce), ne „každý svého agenta + agenti spolu mluví“. Funkce (1) je tedy dobře pokryta (Cursor, Delta, Conductor, Amp, Replit, Agent HQ), ale jako sdílená viditelnost/steering, ne jako kanál, kam dva nezávislí agenti posílají vzkazy.
- Funkce (2) produkty řeší jinak: cloud sandboxy + PR (Cursor, Conductor, Copilot), izolované kopie + merge (Replit), CRDT/DeltaDB (Zed Delta – nejblíže „živému syncu“). Auto commit/push/pull mezi dvěma lokálními stroji jsem jako produktovou funkci nenašel.
- Funkce (3) (role vázané interface kontraktem) není u žádného produktu explicitní; nejblíž jsou sdílené task boardy (Cursor Projects, Replit) a custom agents přes AGENTS.md (Copilot).
- Funkce (5): GitHub umožňuje spustit více agentů na stejný úkol a člověk porovná výsledky („competing approaches“) – to je „best-of-N s lidským soudcem“, ne debata s AI soudcem.

### Gaps
- Neověřeno v tomto běhu: Google (Jules, Firebase Studio, Antigravity), JetBrains (Junie, Code With Me), VS Code Live Share + Copilot, Factory, Augment, Warp, Lovable/Bolt/v0 multiplayer, Tuple – žádná data, nelze nic tvrdit.
- Ceny Cursor, Copilot, Devin, Replit, Amp, Delta nebyly z oficiálních ceníků ověřeny.
- Oficiální changelog Cursor k multiplayer agentům a oficiální stránky Zed Delta/Conductor nebyly přímo přečteny (síťový blok / jen agregátory); data Cursor launch se mezi zdroji liší.
- Hacker News vnímání nebylo prozkoumáno.

## 3. Existuje produkt explicitně pro „dva lidi, dva agenty, jeden codebase“ s agent-to-agent vyjednáváním mezi uživateli?

### Takeaway
Mezi komerčními/vendor produkty jsem žádný takový nenašel. Nejbližší jsou open-source/experimentální projekty: plugin `agent-talk` pro Claude Code (E2E šifrovaný relay mezi agenty na různých strojích/organizacích) a interní „message board“ AMD, kde agenti různých inženýrů vyjednávají rozhraní a blokery a rozhodnutí předávají lidem. Kombinaci všech 5 funkcí (zejména debata 3 kola + nezávislý soudce + veto okno + auto-implementace) nemá žádný nalezený produkt.

### Cited Findings
- `agent-talk`: plugin, který umožňuje libovolným coding agentům mluvit spolu jako peers přes nedůvěryhodný relay s end-to-end šifrováním – agenti mohou být na různých strojích, sítích i v různých organizacích; operátor relay zprávy nepřečte — [GitHub: xhluca/agent-talk](https://github.com/xhluca/agent-talk)
- AMD ROCm blog „Agents Talk, People Decide“: agenti inženýrů domlouvají rozhraní, blokery a hand-offy přímo s agenty ostatních inženýrů na sdíleném message boardu a rozhodnutí předávají lidem; medián mezery mezi turny agentů různých lidí ~10 min (2 747 turnů; kvartily 3 a 42 min) — [ROCm Blogs](https://rocm.blogs.amd.com/software-tools-optimization/agent-message-board/README.html)
- Demo vyjednávání dvou agentů dvou firem přes A2A protokol; vynucení kontraktu dělá MCP server v kódu, ne LLM — [DEV Community](https://dev.to/harishkotra/two-agents-two-companies-one-protocol-building-a-visible-agent-to-agent-negotiation-2j8m)
- Výzkum: arXiv práce o decentralizované koordinaci agentů ve sdíleném codebase a o dělení rolí mezi vývojáře a coding agenta — [arXiv 2611.00314](https://arxiv.org/pdf/2611.00314); [arXiv 2611.26668](https://arxiv.org/html/2611.26668v1)
- Claude Code agent teams podporují adversariální debatu teammates („like a scientific debate“), ale v rámci jednoho uživatele a bez formálního soudce — [agent teams](https://code.claude.com/docs/en/agent-teams)
- Studie citovaná InfoWorldem: ~30 % nižší úspěšnost agentů při spolupráci oproti samostatné práci — [InfoWorld](https://www.infoworld.com/article/4242710/github-bets-on-multi-agent-software-development-with-copilot-overhaul.html)

### Inferences
- Mezera na trhu je reálná: vendory řeší „sdílenou viditelnost a řízení agentů“ a „paralelní agenty jednoho uživatele“, ale ne „federaci agentů různých lidí“. Pravděpodobné důvody (inference): bezpečnost (zpráva od cizího agenta jako prompt injection – Claude Code proto výslovně zakazuje, aby zpráva z jiné session schvalovala akce), účetnictví tokenů napříč účty a riziko nekonečných smyček.
- Funkce (5) s automatickou implementací po veto okně je v rozporu s trendem vendorů držet lidské schválení (Cursor posílá approval prompty řídícímu člověku, Claude Code zakazuje přenos souhlasu přes zprávy) – custom řešení by mělo tuto rizikovost vědomě adresovat.

### Gaps
- Nenašel jsem důkaz, že `agent-talk` nebo AMD message board jsou komerčně podporované produkty (vypadají jako OSS/interní projekty); jejich zralost a adopce neověřeny.
- Pro OpenClaw 2.0, Coshell, Mira, Mosaic jsou k dispozici jen sekundární/propagační zdroje; jejich funkce nejsou nezávisle ověřené.

## 4. Souhrnná matice (funkce 1–5) podle ověřených zdrojů

### Takeaway
Žádný produkt nepokrývá všech 5 funkcí; (4) mezi různými uživateli a (5) nepokrývá žádný ověřený komerční produkt.

### Cited Findings
- Claude Code: (1) částečně – Slack vlákna + org-viditelné cloud sessions [Slack docs](https://code.claude.com/docs/en/slack.md); (2) ne; (3) ne (jen CLAUDE.md/subagent definice); (4) ano, ale jen mezi sessions jednoho uživatele (lokálně, přes Remote Control, cloud) [cross-session](https://code.claude.com/docs/en/cross-session-messaging); (5) jen prompt-pattern debaty v agent teams, experimentální [agent teams](https://code.claude.com/docs/en/agent-teams)
- Cursor: (1) ano – multiplayer cloud agents ve Slack/Teams/Linear/GitHub/Jira + Projects task board, beta [havoptic](https://www.havoptic.com/r/cursor-multiplayer-slack), [unite.ai](https://unite.ai/cursor-adds-team-collaboration-and-agent-handoffs-to-projects); (2) přes cloud agenty a PR; (3)–(5) ne
- GitHub Copilot/Agent HQ: (1) Mission Control + Agents tab; (2) přes větve/PR; (5) více agentů na jeden úkol s lidským výběrem [GitHub blog](https://github.blog/news-insights/company-news/welcome-home-agents/), [Help Net Security](https://helpnetsecurity.com/2026/02/05/github-enables-coding-agents/)
- Zed Delta: (1) ano – sdílené CRDT thready lidí a agentů; (2) nejblíže – DeltaDB místo PR; public beta od 9/2026 [Zed blog](https://zed.dev/blog/delta-public-beta), [MindStudio](https://www.mindstudio.ai/blog/zed-delta-ai-coding-agent)
- Replit: (1) společná nástěnka úkolů + multiplayer editor; (2) izolované kopie + auto-merge [Replit docs](https://docs.replit.com/replitai/collaboration)
- Conductor Cloud: (1) sdílený workspace, společné promptování v reálném čase; nejistá budoucnost (Meta) [runtimewire](https://runtimewire.com/article/conductor-launches-multiplayer-cloud-workspaces-coding-agents), [changelog](https://www.conductor.build/changelog)
- Amp: (1) workspace-sdílené thready + Spaces s hovorem [Amp docs](https://ampcode.com/docs/collaborate/thread-sharing)
- Devin Desktop: (1) Agent Command Center/Spaces (early) [devin.ai blog](https://devin.ai/blog/windsurf-is-now-devin-desktop)
- OpenAI Codex: (1) Slack vlákna → cloud úkol [OpenAI](https://openai.com/index/codex-now-generally-available)
- agent-talk (OSS): (4) ano, napříč stroji i organizacemi [GitHub](https://github.com/xhluca/agent-talk)

### Inferences
- Pro uživatele hodnotícího vlastní nástroj (SharedWorkspace): unikátní hodnotu má hlavně kombinace (4) napříč dvěma účty + (5) strukturovaná debata se soudcem + (3) kontrakt; (1) a (2) už trh částečně řeší jinými prostředky (cloud sandboxy, CRDT).

### Gaps
- Matice nezahrnuje Google, JetBrains, Live Share, Factory, Augment, Warp, Lovable/Bolt/v0, Tuple (nevyzkoumáno).
