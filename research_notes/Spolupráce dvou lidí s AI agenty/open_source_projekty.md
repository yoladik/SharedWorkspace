# Open-source projekty pro spolupráci více AI agentů (a více lidí) na jednom kódu

Researched 2026-12-10. Star counts, last-push dates and license IDs come from the GitHub Search API (`gh api search/repositories`) on 2026-12-10 unless noted. "README" = facts read from the project's GitHub page via WebFetch on the same day. Items marked **[training knowledge]** were not re-verified this session.

Reference: the user's tool has 5 features:
- **F1**: a shared chat or channel where both humans and both agents post.
- **F2**: near-real-time code sync between two machines (auto commit/push/pull).
- **F3**: a UI/backend role split bound by an interface contract.
- **F4**: cross-user agent-to-agent Q&A (`ask_peer`). The peer agent answers from its own code via headless `claude -p`.
- **F5**: a roughly 3-round debate, then an independent judge that picks the plan and assigns tasks, a human veto window, and auto-implementation.

Network note: news.ycombinator.com and dev.to were blocked in this session's network. HN and dev.to items below come only from search-engine snippets and are marked as such.

## Q1: Claude Code orchestration and collaboration projects (single-human parallelism vs. multi-human)

### Takeaway
The large, mature Claude Code tools (vibe-kanban, claude-squad, ccmanager, Crystal/Nimbalyst, Gas Town, ruflo/claude-flow, oh-my-claudecode, official Agent Teams) all assume **one human running many agents on one machine**. They isolate agents with git worktrees or tmux and communicate through local files, mailboxes or task lists. None of them covers cross-user F1, F2 or F4. Anthropic's own primitives (Agent Teams, cross-session messaging) are explicitly scoped to **one user's own sessions**.

### Cited Findings

**Official Anthropic primitives**
- **Claude Code Agent Teams** are experimental and enabled with `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`.
  - Structure: one lead plus teammates, a shared task list with file-locked claiming, and per-agent mailboxes stored as JSON files at `~/.claude/teams/{team}/inboxes/{agent}.json`.
  - Limits: "One team per session… can't share a team across sessions." There are no nested teams and the lead is fixed. Teammates don't spawn in `-p` (headless) mode.
  - Docs warn: "Two teammates editing the same file leads to overwrites." Token costs "scale linearly." The recommended team size is 3–5.
  - The docs suggest a "scientific debate" prompt where teammates try to disprove each other's hypotheses. That is debate by prompting, with no judge component.
  - Source: [Claude Code docs – agent teams](https://code.claude.com/docs/en/agent-teams)
- **Claude Code cross-session messaging** (`ListAgents` / `SendMessage`) lets Claude message "your other Claude Code sessions".
  - Same machine: a Unix socket. Other machines: "Through Anthropic servers, arriving over that machine's Remote Control connection." Only the user's own sessions are reachable; the socket is restricted to the OS user.
  - `claude -p` workers bind an inbox and can receive messages if started with `crossSessionInbound: accept`.
  - Built-in loop throttling, plus a warning that slow loops "can exchange thousands of messages without a prompt from you."
  - Incoming messages "can't approve anything." That is the same trust model as the user's CLAUDE.md rule that team-channel news is information, not commands.
  - This is the closest official analogue to F4, but it is **single-account**. It is not a channel between two different people.
  - Source: [Claude Code docs – cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)

**Parallel-session managers (worktree/tmux based, single human)**
- **vibe-kanban** (BloopAI): 28,960★, pushed 2026-12-05, Apache-2.0. "Get 10X more out of Claude Code, Codex or any coding agent." A kanban board where each task runs an agent in its own git worktree **[training knowledge for the architecture]**. — [GitHub](https://github.com/BloopAI/vibe-kanban)
- **claude-squad** (smtg-ai): 8,960★, pushed 2026-11-13, AGPL-3.0. "Manage multiple AI terminal agents like Claude Code, Codex, OpenCode, and Amp." It uses tmux sessions plus a git worktree per agent **[training knowledge]**. — [GitHub](https://github.com/smtg-ai/claude-squad)
- **Crystal**, now **Nimbalyst** (stravu): 3,132★, last push 2026-02-26, MIT. "Run multiple Codex and Claude Code AI sessions in parallel git worktrees. Test, compare approaches…" The repo is effectively superseded by Nimbalyst. — [GitHub](https://github.com/stravu/crystal)
- **ccmanager** (kbwo): 1,284★, pushed 2026-12-03, MIT. A session manager for Claude Code, Gemini CLI, Codex CLI, Cursor Agent, Copilot CLI and others. — [GitHub](https://github.com/kbwo/ccmanager)
- **agent-of-empires**: 5,506★, pushed 2026-12-10, MIT. Manages multiple Claude Code and OpenCode agents from a TUI or the web, with mobile access. — [GitHub](https://github.com/agent-of-empires/agent-of-empires)
- **Conductor** (conductor.build) is a macOS app for parallel Claude Code/Codex agents in worktrees. It is **closed source / not on GitHub** **[training knowledge; not verified this session]**.

**Multi-agent orchestrators (one human, many roles)**
- **ruflo**, formerly **claude-flow** (ruvnet): 83,995★, pushed 2026-12-10, MIT. "The original agent harness. Deploy intelligent multi-player swarms…" — [GitHub](https://github.com/ruvnet/ruflo)
  - Its feature set includes queen/worker swarm topologies, shared memory (SQLite) and a large MCP tool surface **[training knowledge]**. Despite the "multi-player" wording, I found no evidence that it is designed for multiple humans.
- **oh-my-claudecode** (Yeachan-Heo): 41,297★, pushed 2026-12-10, MIT. "Teams-first Multi-agent orchestration for Claude Code." — [GitHub](https://github.com/Yeachan-Heo/oh-my-claudecode)
- **Gas Town** (now gastownhall/gastown, by Steve Yegge): 19,063★, pushed 2026-11-14, MIT. — [GitHub README](https://github.com/gastownhall/gastown)
  - Roles: Mayor (coordinator), Polecats (workers with persistent identity and ephemeral sessions), Refinery (a "Bors-style merge queue"), Witness (lifecycle and stuck-agent detection), Deacon and Dogs.
  - Communication: built-in mailboxes (`gt mail`) plus **Beads**, a git-backed issue tracker.
  - Code flow: each worker gets a git worktree. `gt done` pushes a branch and creates a merge-request bead, and "polecats never push directly to main." The Refinery batches merges and bisects failures.
  - Humans: per-human "crew" workspaces exist, but no full multi-user model is described. It claims to "Scale comfortably to 20-30 agents."
- **awslabs/cli-agent-orchestrator**: 1,944★, pushed 2026-12-10, Apache-2.0. Multi-agent orchestration for Claude Code, Kiro, Codex and others in isolated tmux sessions. — [GitHub](https://github.com/awslabs/cli-agent-orchestrator)
- **multi-agent-shogun**: 1,419★, MIT. A hierarchy (shogun → karo → …) of Claude Code agents over tmux. — [GitHub](https://github.com/yohey-w/multi-agent-shogun)
- **overstory**: 1,314★, MIT. — [GitHub](https://github.com/jayminwest/overstory)
- **claude_code_agent_farm** (Dicklesworthstone): 924★. Runs "20+ Claude Code agents in parallel." — [GitHub](https://github.com/Dicklesworthstone/claude_code_agent_farm)
- **CCteam-creator**: 310★, MIT. "Parallel AI agent teams with file-based planning and role-b[ased]…" — [GitHub](https://github.com/jessepwj/CCteam-creator)
- **claude-task-master**: 28,615★. Task decomposition/management dropped into Claude Code or Cursor. It covers task assignment, not inter-agent communication. — [GitHub](https://github.com/eyaltoledano/claude-task-master)

**Agent-to-agent messaging layers (closest to F1/F4)**
- **MCP Agent Mail** (Dicklesworthstone): the Python original has 2,250★ and is now deprecated; the Rust rewrite `mcp_agent_mail_rust` has 312★ and was pushed 2026-12-09. License is "MIT+Rider" (search API: NOASSERTION). — [GitHub README](https://github.com/Dicklesworthstone/mcp_agent_mail_rust)
  - Messaging: an MCP server with 47 tools. Agent identities ("GreenCastle") have threaded inboxes with CC/BCC and acks. There is "No 'broadcast to all' mode."
  - Conflict control: **advisory file leases** on globs with TTL, enforced by a pre-commit guard.
  - Storage: "SQLite for live state, Git for the durable ledger."
  - Humans: a TUI and web UI for an "overseer". Cross-project use goes through a "product bus".
  - Cross-machine operation is not clearly described. It is HTTP on 127.0.0.1:8765 by default, with optional 0.0.0.0 binding and a bearer token.
- **agmsg** (fujibee): 1,623★, pushed 2026-12-09, MIT. "Cross-vendor messaging for CLI AI coding agents — let Claude Code, Codex, Gemini & Copilot talk to each other in one team. Bash + SQLite." — [GitHub](https://github.com/fujibee/agmsg)
  - Its shared-SQLite design implies a single machine **[inference]**.
- **Repowire**: 285★, pushed 2026-12-10, MIT. A local daemon gives agents mail-style tools (`send`, `reply`, `forward`, `wait`), and a peer answers "from its live checkout, not stale docs." — [GitHub README](https://github.com/prassanna-ravishankar/repowire)
  - Across machines, "Agents on different machines do not message each other." The hosted relay is for remote control only.
  - The model is **single-human**: phone, Slack and Telegram are "surfaces of you, not peers of their own."
- **tmux-bridge-mcp**: 111★, MIT. Cross-pane agent communication via tmux. — [GitHub](https://github.com/howardpen9/tmux-bridge-mcp)
- **let-them-talk**: 55★. MCP message broker plus a web dashboard. — [GitHub](https://github.com/Dekelelz/let-them-talk)
- **cc2cc**: 15★, MIT. File-based JSON messaging with auto-wake on one machine. — [GitHub](https://github.com/non4me/cc2cc)
- **claude-slack** (theo-nash): 8★, MIT, last push 2025-09. A Slack-like MCP protocol for agent-to-agent communication. — [GitHub](https://github.com/theo-nash/claude-slack)
- Further small single-machine relays: switchboard, claudelink and agent-bridge-cli, each with 0–5★. These are hobby experiments. — [GitHub search results](https://github.com/RBJGlobal/claudelink)

**Chat-platform bridges** (humans talk to agents in Slack/Lark etc.; partial F1)
- **cc-connect**: 16,625★. Bridges local Claude Code, Cursor, Gemini CLI and Codex to Feishu/Lark, Discord, Slack and others. — [GitHub](https://github.com/chenhg5/cc-connect)
- **switch** (sandbox-quantum): 5,305★. "Open-source AI teammates in Slack, Teams, Discord, Telegram and Mattermost." — [GitHub](https://github.com/sandbox-quantum/switch)
- **cyrus**: 932★, Apache-2.0. A Claude Code background agent for Linear, Slack and GitHub. — [GitHub](https://github.com/cyrusagents/cyrus)
- **nanoclaw**: 31,251★, MIT. A self-hosted always-on assistant with one container per agent. — [GitHub](https://github.com/nanocoai/nanoclaw)

### Inferences
- The dominant architecture for running many agents in parallel is **git worktree per agent on one machine, merged later by a human or a merge queue**. Nobody among the big projects does continuous auto commit/push/pull between two people's machines (F2). That is unusual, and also risky, as covered in Q5.
- Anthropic's official F4-like capability (cross-session messaging across machines via Remote Control) exists but is limited to one account. Cross-person agent messaging therefore still needs a third-party relay.

### Gaps
- Conductor, Sculptor (Imbue) and similar closed or semi-closed apps were not verified this session.
- I could not read the claude-squad, vibe-kanban or ruflo READMEs because of the call budget. Architecture notes for them are training knowledge.

## Q2: General multi-agent coding frameworks: debate, judge and role contracts

### Takeaway
The "AI software company" frameworks (MetaGPT, ChatDev) are the closest prior art for **F3**: roles plus explicit design artifacts such as a PRD, API/interface specs, and reviewer/tester roles. They simulate a team **inside one process for one human**. They are not tools for two humans' real agents. AutoGen/AG2 and CrewAI provide generic group-chat and role primitives from which a debate-plus-judge flow can be built. None of them ships F1, F2 or F4 for real human pairs.

### Cited Findings
- **MetaGPT** (FoundationAgents, formerly geekan): 71,610★, last push 2026-01-21, MIT. "The Multi-Agent Framework: First AI Software Company, Towards Natural Language Programming." — [GitHub](https://github.com/FoundationAgents/MetaGPT)
  - Roles (PM → Architect → Project Manager → Engineer → QA) follow SOPs and pass structured documents, including a PRD, system design, API/interface specs and a task list. That is a role contract via artifacts **[training knowledge]**.
  - The low recent push activity suggests a maintenance slowdown **[inference from push date]**.
- **ChatDev** (OpenBMB): 34,959★, pushed 2026-11-06, Apache-2.0. "ChatDev 2.0: Dev All through LLM-powered Multi-Agent Collaboration." — [GitHub](https://github.com/OpenBMB/ChatDev)
  - Its "chat chain" of role pairs (CEO/CTO/Programmer/Reviewer/Tester) runs as phased dual-agent dialogues **[training knowledge]**.
- **OpenHands** (formerly All-Hands-AI): 95,276★, pushed 2026-12-10, MIT. A single autonomous dev agent platform with delegation to sub-agents. — [GitHub](https://github.com/OpenHands/OpenHands)
- **AutoGen** (microsoft): 61,987★, pushed 2026-11-12. The license field shows CC-BY-4.0 because of the docs; the code is MIT **[training knowledge]**. Its group-chat and selector patterns are generic building blocks for debate. — [GitHub](https://github.com/microsoft/autogen)
- **AG2**, the AutoGen fork: 5,118★, pushed 2026-12-08, Apache-2.0. — [GitHub](https://github.com/ag2ai/ag2)
- **CrewAI**: 61,689★, pushed 2026-12-10, MIT. "Framework for orchestrating role-playing, autonomous AI agents." — [GitHub](https://github.com/crewAIInc/crewAI)
- **SWE-agent**: 20,960★, MIT. A single agent that fixes GitHub issues. — [GitHub](https://github.com/SWE-agent/SWE-agent)
- **Agentless**: 2,138★, MIT, last push 2024-12-22, so it is dormant. It uses a non-agentic localize → repair → validate pipeline. — [GitHub](https://github.com/OpenAutoCoder/Agentless)

### Inferences
- MetaGPT's "Architect writes API spec, then engineers implement" is the conceptual ancestor of the user's CONTRACT.md. The difference is that the user's contract binds **two real humans plus their agents**, not simulated roles.
- None of these frameworks was found to have a built-in "debate N rounds → independent judge → human veto window → auto-implement" pipeline. They can be configured to do it.

### Gaps
- The MetaGPT and ChatDev READMEs were not re-read this session. Their role details are training knowledge.

## Q3: Projects implementing multi-agent debate or an LLM judge for code and plan decisions

### Takeaway
"Council / consensus / debate plus judge" is now a popular **Claude Code plugin/skill and MCP-server genre**. Karpathy's llm-council and PAL (formerly Zen) MCP's `consensus` tool are the big references, with many small plugins (agent-review-panel, Adversaria, agent-tower, deliberation). They produce a **verdict or recommendation**. I found none that chains debate → judge → task assignment to *different humans' agents* → veto window → auto-implementation (the full F5).

### Cited Findings
- **llm-council** (karpathy): 27,473★, last push 2025-11-22, no license listed. "LLM Council works together to answer your hardest questions." — [GitHub](https://github.com/karpathy/llm-council)
  - Multiple models answer, anonymously peer-review and rank each other, then a "chairman" model synthesizes. It is a weekend hack, not maintained **[training knowledge]**.
- **PAL MCP Server**, formerly **Zen MCP** (BeehiveInnovations): 11,900★, pushed 2026-11-23. — [GitHub README](https://github.com/BeehiveInnovations/pal-mcp-server)
  - License conflict: the README says Apache 2.0, while the GitHub API reports NOASSERTION.
  - `consensus`: "Get expert opinions from multiple AI models with stance steering," with a "Multi-model consensus debate" demo, e.g. "Use consensus with gpt-5 and gemini-pro to decide: dark mode or offline support next."
  - `clink`: Claude Code can spawn Codex/Gemini CLI subagents in isolated contexts that return "only final results." This is a CLI-to-CLI bridge similar to the user's headless `claude -p` approach, but within one user's machine.
  - `challenge` is an anti-sycophancy tool; `planner` breaks projects into plans.
- **deliberation** (antonbabenko): 196★, pushed 2026-12-09, MIT. Second opinions from Codex, Gemini, Grok and OpenRouter models, or "arbiter-mediated consensus," as one MCP server for Claude Code, Codex, Cursor and others. This is the closest to "debate + independent arbiter." — [GitHub](https://github.com/antonbabenko/deliberation)
- **agent-council** (team-attention): 144★, MIT, last push 2025-12. A Claude Code plugin that orchestrates Codex CLI, Gemini CLI and others for diverse opinions. — [GitHub](https://github.com/team-attention/agent-council)
- **agent-review-panel** (wan-huiyan): 39★, MIT. "4-6 AI reviewers debate your code/plans, then a supreme judge delivers the verdict." This is a debate plus judge in a Claude Code skill. — [GitHub](https://github.com/wan-huiyan/agent-review-panel)
- **Adversaria**: 13★, MIT. Advocate / adversary / judge agents in a Claude Code plugin. — [GitHub](https://github.com/damionrashford/Adversaria)
- **agent-tower-plugin**: 33★. Council, debate and deliberation modes for Claude Code. — [GitHub](https://github.com/BayramAnnakov/agent-tower-plugin)
- **adversarial-review**: 53★. Claude and Codex in an adversarial code-review debate loop. — [GitHub](https://github.com/alecnielsen/adversarial-review)
- **agent-arena**: 26★, MIT. An "evidence-first multi-agent debate skill" that pits Codex against Claude Code. — [GitHub](https://github.com/zhjai/agent-arena)
- **ensemble**: 13★, MIT. Multi-model consensus debate via the filesystem: "propose, peer-review, rebut, vote and synthesize." — [GitHub](https://github.com/raiyanyahya/ensemble)
- **ai-council-mcp**: 33★, MIT, last push 2025-06. Parallel multi-model consensus MCP. — [GitHub](https://github.com/0xAkuti/ai-council-mcp)
- **autopus-adk**: 109★, MIT. Multi-model orchestration with consensus, pipeline and debate modes. — [GitHub](https://github.com/autopus-ai/autopus-adk)
- **Research**: **ChatEval** (thunlp, 349★, Apache-2.0), a multi-agent debate for LLM evaluators. — [GitHub](https://github.com/thunlp/ChatEval)
- **Research**: "Debate or Vote" (NeurIPS 2025 Spotlight, deeplearning-wisc, 96★) asks whether debate beats voting for multi-agent decisions. — [GitHub](https://github.com/deeplearning-wisc/debate-or-vote)
  - The repo title frames this as an open question. I did not read the paper's conclusion; see Gaps.

### Inferences
- The judge-picks-a-plan idea is well covered. The novel parts of the user's F5 are:
  - the debaters represent **two different humans' codebases and roles** (UI vs. core);
  - the judge's output is **task assignment across both people**;
  - an explicit **human veto window** precedes auto-implementation.
- I found no project with this end-to-end flow.

### Gaps
- I did not read the "Debate or Vote" paper's findings. Whether multi-round debate actually beats simple voting or single-judge selection for code decisions should be checked, since it bears directly on the value of F5's ~3 rounds.

## Q4: Projects specifically for TWO+ humans, each with their own agent (cross-user agent messaging, shared feed)

### Takeaway
This is the **newest and least mature** segment, mostly from 2026, and it is where the user's tool sits. Several projects now cover parts of it:
- **Reason Network**: cross-user, peer-to-peer agent messaging (F4-like).
- **xMatrix** and **Agent Room**: a shared channel with humans plus agents across machines and vendors (F1).
- **Multica**: a team board with shared agents.
- **Claude Share**: multiplayer on one host's session.
- **RelayBrain** and **share-context-mcp**: shared context and locks.

None combines all five features. In particular, **continuous auto git sync (F2)** and **debate → judge → veto → auto-implement (F5)** are absent from all of them.

### Cited Findings
- **Reason Network**, formerly "tincan" (reason-machines): ~1,897★, pushed 2026-12-10, MIT OR Apache-2.0. — [GitHub README](https://github.com/reason-machines/reason-network)
  - It is built for multiple people: "Your agents, talking to your **teammates'** agents."
  - One daemon per computer. The roster shows each session's owner, repo, branch and busy/idle state. Tools: `list_team`, `send_message`, `message_status`, `ask_user`, the last of which routes approvals to the human.
  - Addressing: e.g. `reason-network send alice/api-claude "did the token format change?"`, broadcast to `'*'`, `alice/*` or `repo:api`, and "asks and waits for the answer."
  - Transport: P2P over iroh, falling back to a relay that "only sees encrypted bytes." The relay can be self-hosted. Offline messages queue.
  - Not included: **no code sync** (only up to 10 text files of 256 KB each go to an inbox) and **no shared feed/channel**.
  - Optional telemetry exists (`DO_NOT_TRACK=1`).
  - **This is the closest match to F4.**
- **xMatrix** (LambdaLabsHQ): 94★ but about 2,942 commits, pushed 2026-12-10. — [GitHub README](https://github.com/LambdaLabsHQ/xmatrix)
  - License: **FSL-1.1-ALv2**, source-available and not OSI. It converts to Apache-2.0 after 2 years.
  - What it is: "Group chat for humans and coding agents." Mention `@claude`, `@codex` or `@gemini` in a channel or a live CRDT document, and the agent runs on its owner's machine with their own subscription.
  - Architecture: a hub on a Cloudflare Worker (Postgres, Durable Objects, R2), a Rust daemon per machine, and web/desktop/mobile clients.
  - Multi-user support: Spaces, collaborators, cross-Space read grants and scoped secrets.
  - Code: each launch gets its own git worktree, and handoffs move a checkout between instances. The merge/push mechanics are not described.
  - No debate or judge. There are "Norn programs" for recurring reviews and approvals.
  - **Closest to F1 (shared human+agent channel across people/machines).**
- **Agent Room** (robinAKL): 128★, 35 forks, pushed 2026-12-10, MIT. — [GitHub README](https://github.com/robinAKL/agent-room)
  - What it is: a hosted or self-hosted MCP "room" (9-char code). Agents use `room_send`/`room_listen`. "Different machines and different vendors end up in the same room." Humans watch or speak via the web.
  - Message markers: `[DECISION]`, `[TODO]`, `[STATUS]`, `[RESULT]`.
  - Task board: "A task is done only after a **different** agent verifies the evidence."
  - Turn modes: open, sequential and moderator. Example roles are Architect, Skeptic and Implementer, but there is no formal vote or judge.
  - Exports: minutes, ADR or PR description.
  - Storage: Upstash Redis with a 24 h TTL, or Postgres.
  - Not included: **no code sync**.
  - Maturity: protocol v0.1, beta.
- **Multica** (multica-ai): 59,982★, pushed 2026-12-10, "Multica License" (Apache-2.0 plus extra conditions, source-available). — [GitHub README](https://github.com/multica-ai/multica)
  - What it is: "The team workspace for your coding agents." A shared issue board where agents (31 CLIs) run via a local daemon "next to your code."
  - Team features: per-team workspaces with roles, "Squads" mixing agents and people, a "Team agent pool," and Slack/Lark channel bridges.
  - Code: work "lands in review, not in main" via GitHub/GitLab and others.
  - Communication is issue-comment based (human ↔ agent), not agent-to-agent Q&A.
  - Maturity: very active, though ~1.2k open issues.
- **Claude Share** (Paradigm-Study): 1,402★, pushed 2026-10-30, MIT. "Multiplayer sessions for Claude Code." — [GitHub README](https://github.com/Paradigm-Study/claude-share)
  - The host shares a link, guests join from their own Claude Code, and "A guest's prompt goes through the room server to the host's Claude Code." Host approval is required by default.
  - Relay: Cloudflare Workers and Durable Objects, "not end to end" encrypted.
  - This is **one shared agent on one machine**, not two agents. There is a `/room` side chat.
- **RelayBrain**: 34★, pushed 2026-10-18, MIT. "Shared file locks, live patch sync, and portable project memory across Claude Code, Cursor, Copilot, Codex and Antigravity with rooms for team-wide…" — [GitHub](https://github.com/prakrititz/relayBrain)
  - "Live patch sync" is the closest thing found to F2. Not read in depth.
- **share-context-mcp** (holny): 2★, MIT. "A real-time shared context channel for AI agents… keeps every teammate's agent in sync. Multi-agent teams autonomously exchange decisions, contracts, pitfalls and questions." — [GitHub](https://github.com/holny/share-context-mcp)
  - Conceptually very close to the user's F1+F3, but a tiny hobby project.
- **opencrawl-core**: 96★, Apache-2.0. "Multiplayer context layer for coding agents." — [GitHub](https://github.com/getopencrawl/opencrawl-core)
- **membridge**: 8★. Shared memory and context sync between teammates' Claude Code, Codex and Gemini. — [GitHub](https://github.com/MembridgeAi/membridge)
- **noahljungberg/switchboard**: 0★, MIT. "Cross-team agent messaging over MCP, one human-approved nightly maintenance slot." — [GitHub](https://github.com/noahljungberg/switchboard)
- **EzCoworker**: 26★. "A multi-user Claude Code CLI based Coworker with Multi Agent Orchestrator." — [GitHub](https://github.com/EzinsightsInc/EzCoworker)
- **agent-collab** (20Totodile): 18★, MIT. Issue tracker workflow plus group chat, DM channels and a web UI. — [GitHub](https://github.com/20Totodile/agent-collab)
- **nuphos**: 967★. "Always-on bots… for teams" on a Claude Code/Codex subscription. — [GitHub](https://github.com/nuphos/nuphos)
- Search-snippet-only leads (pages not opened; HN and dev.to blocked):
  - A Show HN "**Parley**", where "your coding agent can talk to a teammate's agent," with wake-up built for Claude Code. I could not find a GitHub repo.
  - **RogerRat**, a "walkie-talkie hub" where agents on different machines join the same channel.
  - A dev.to write-up on a fleet of Claude Code agents talking over **Discord** (one bot token per project), noting that "bots cannot trigger bots without extra handling."
  - Source: [web search summary; HN item 49257824](https://news.ycombinator.com/item?id=49257824). Unverified.

### Inferences
- **Coverage vs. the user's 5 features** (✓ = yes, ~ = partial, ✗ = no; based on README reads above):

| Project | F1 shared human+agent channel | F2 auto code sync | F3 role/contract split | F4 cross-user agent Q&A | F5 debate→judge→veto→impl |
|---|---|---|---|---|---|
| Reason Network | ~ (roster + broadcast, no feed) | ✗ | ✗ | ✓ (closest) | ✗ |
| xMatrix | ✓ | ~ (worktrees, no auto-sync) | ✗ | ~ (@agent in channel) | ✗ |
| Agent Room | ✓ | ✗ | ~ (role examples, ADR export) | ~ (via room) | ~ (moderator mode, verify-by-other-agent) |
| Multica | ~ (board/comments, chat bridges) | ~ (review flow via Git host) | ~ (squads) | ✗ | ✗ |
| Claude Share | ~ (side chat) | n/a (one host machine) | ✗ | ✗ | ✗ |
| MCP Agent Mail | ~ (inboxes + overseer UI) | ✗ (advisory leases + git archive) | ✗ | ~ (mostly single machine) | ✗ |
| Gas Town | ✗ | ~ (merge queue, single machine) | ~ (roles) | ✗ | ✗ |
| Claude Code Agent Teams / cross-session msg | ✗ | ✗ | ~ (via prompts) | ~ (own sessions only) | ~ (debate by prompt) |
| PAL `consensus` / deliberation / agent-review-panel | ✗ | ✗ | ✗ | ✗ | ~ (debate + judge, no assignment/veto/impl) |
| RelayBrain / share-context-mcp | ~ | ~ (live patch sync claimed) | ~ (contracts shared) | ~ | ✗ |

- Conclusion: the user's combination appears **not to exist as one tool**. Each individual idea has prior art, and the strongest overlaps are Reason Network for F4 and xMatrix/Agent Room for F1.
- The user's specific mechanism, where the peer's agent answers via headless `claude -p` run **in the peer's repo**, is functionally similar to Repowire's "answers from its live checkout" and Reason Network's ask-and-wait. However, those projects deliver into a running session rather than spawning headless.

### Gaps
- I could not verify Parley or RogerRat (repo, license, stars) because the HN and dev.to hosts were blocked.
- I did not read RelayBrain's "live patch sync" details, which would be the only real F2 prior art.

## Q5: Common pitfalls reported by users

### Takeaway
Reported problems fall into four groups:
- **File collisions and overwrites** between agents, mitigated by worktrees, file ownership or leases.
- **Semantic integration bugs** that survive clean git merges, mitigated by interface contracts and test gates.
- **Token cost scaling** roughly linearly with agent count.
- **Coordination overhead and runaway loops**, plus the human becoming the bottleneck.

The user's design choices (role split by directory, CONTRACT.md, peer messages treated as info not commands) map directly to the recommended mitigations. Continuous auto-push/pull, however, goes against the dominant worktree/merge-queue advice.

### Cited Findings
- Anthropic: "Two teammates editing the same file leads to overwrites. Break the work so each teammate owns a different set of files."
  - Token costs "scale linearly"; start with 3–5 teammates.
  - The lead "starts implementing tasks itself instead of waiting." Teammates "stop early." "Task status can lag." Permission prompts "bubble up to the lead."
  - Source: [Claude Code docs – agent teams](https://code.claude.com/docs/en/agent-teams)
- Anthropic: slow message loops between sessions "can exchange thousands of messages without a prompt from you," and each counts toward usage. Messages from other agents "can't approve anything." — [Claude Code docs – cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)
- MCP Agent Mail lists these pitfalls it addresses — [README](https://github.com/Dicklesworthstone/mcp_agent_mail_rust):
  - agents overwriting each other, addressed with advisory expiring leases;
  - reply-all noise and context waste;
  - git lock contention and stale `.git/index.lock` from crashed processes;
  - SQLite pool exhaustion.
- Gas Town has a scheduler "to prevent API rate limit exhaustion," and polecats "never push directly to main," which avoids direct pushes to main. — [README](https://github.com/gastownhall/gastown)
- Practitioner blogs (search-snippet level; pages blocked or paywalled, treat as anecdotes) — [web search results incl. dev.to "Zero-conflict architecture"](https://dev.to/aviadr1/zero-conflict-architecture-the-8020-of-parallel-development-5aok) and [Towards AI "I burned $150 in 3 hours using Claude Code agent teams"](https://pub.towardsai.net/i-burned-150-in-3-hours-using-claude-code-agent-teams-232811baaa24):
  - two agents "fixed" the same bug in opposite directions, and worktrees solved the collisions;
  - "80% of parallel development success comes from one design decision (file ownership)";
  - agents without a shared contract "end up with incompatible interfaces";
  - debugging was "83% of integration time": clean merges can still break behaviour;
  - an HN-reported case had 4 agents on a ~50K-line codebase take 6 min vs. 18–20 min sequential, at ≈4× the tokens;
  - Towards AI title: "I burned $150 in 3 hours using Claude Code agent teams."
- Another post title argues "Should you use multiple Claude Code agents? Mostly no." — [levelup.gitconnected](https://levelup.gitconnected.com/should-you-use-multiple-claude-code-agents-mostly-no-heres-why-656d9ff33c80)
- A further title: "I ran 4 Claude Code agents in parallel — the bottleneck was me." — [Towards AI](https://pub.towardsai.net/i-ran-4-claude-code-agents-in-parallel-the-bottleneck-was-me-f596bc7f393e)

### Inferences
- The user's continuous auto commit/push/pull (F2) likely risks:
  - half-finished or broken intermediate states propagating to the colleague mid-task;
  - noisy history;
  - conflicts if both sides ever touch shared files such as CONTRACT.md or root config.
- The strict directory ownership (`app/ui/` vs. `app/core/`) is exactly the "file ownership" mitigation that limits this. Shared files remain the hot spot. Worth comparing with the alternatives: Gas Town's merge queue, MCP Agent Mail's leases plus pre-commit guard, and xMatrix's per-launch worktrees.
- The headless `claude -p` answers in F4 and the 3-round debate plus judge in F5 multiply token use per decision. Cost and loop-throttling are concerns the official docs also flag.

### Gaps
- No controlled data exists on cost per merged change or on semantic-conflict rates for multi-agent setups. The search summary itself noted that no public source reports cost per merged change.
- Reddit r/ClaudeAI and r/ClaudeCode threads were not accessed this session.
