# Architektura real-time spolupráce dvou vývojářů s vlastními Claude Code agenty: sync, konflikty, koordinace, bezpečnost, cena

Research date: 2026-12-10. Notes in English; the final report will be in Czech.
Network note: direct fetches of cursor.com and genai.owasp.org were blocked in this research environment (DNS not allowed). Claims about those two sources come from search-result snippets and summaries, not from reading the primary pages. They are marked "(snippet)". Everything from anthropic.com, code.claude.com, platform.claude.com and support.claude.com was read directly.

Baseline being evaluated (from the brief): per-person daemon that auto-commits after ~4 s of file quiet, runs `git pull --rebase --autostash`, then pushes, and pauses and notifies on conflict. A FastAPI relay on Railway with web chat, MCP tools for the agents, a CONTRACT.md interface file with folder ownership (app/ui vs app/core), and automatic implementation of tasks decided by an agent debate.

---

## 1. Code sync options and trade-offs: which suits AI agents that edit many files fast?

### Takeaway
For two agents editing fast across many files, git-based sync with isolation (one branch or worktree per agent, integrated often through a test gate) is the approach best supported by public evidence. Anthropic's 16-agent compiler project used exactly this: separate containers and clones, pull/merge/push to a shared upstream. Real-time CRDT co-editing (Zed DeltaDB/Delta) is promising but new, and it shares a live, often non-compiling working tree, which is risky for agents that run builds and tests. Raw file sync (Syncthing/Mutagen) gives no history or conflict semantics. Auto-commit-every-4-s to a shared branch works for a 2-person, strictly split-ownership setup, but it is the most fragile option once ownership overlaps.

### Cited Findings
**Git auto-sync tools (gitwatch, git-sync and similar)**
- gitwatch runs `git pull --rebase` before pushing when a remote is set, and has a `-M` flag to skip auto-commits while a merge is in progress. — [gitwatch man page](https://linuxcommandlibrary.com/man/gitwatch) (snippet)
- omarion/git-sync: because it rebases, "the order of commits does not always reflect the order of changes". It records the originating machine and time by default. — [omarion/git-sync](https://github.com/omarion/git-sync) (snippet)
- tskinn/git-sync does not commit untracked files by default, to prevent accidental additions, and requires the branch to be explicitly whitelisted for sync. — [tskinn/git-sync](https://github.com/tskinn/git-sync) (snippet)
- gitloop never runs `git reset --hard` or `git push --force`. For shared checkouts it recommends a "committed-sync" mode, where people commit explicitly and the tool only transports those commits. — [gitloop](https://pkg.go.dev/github.com/kohii/gitloop) (snippet)
- ghsync stops observing and sends a notification email when auto-push and auto-pull conflict. — [ttskch/ghsync](https://github.com/ttskch/ghsync) (snippet)
- git-sync-rs has a `conflict_branch` option that creates a fallback branch on merge conflict instead of failing. — [git-sync-rs docs](https://docs.rs/crate/git-sync-rs/0.7.7) (snippet)
- I found no systematic source on `--autostash` risks specifically.

**Isolated clones/worktrees plus a shared upstream (the Anthropic compiler model)**
- Carlini's setup: "A new bare git repo is created, and for each agent, a Docker container is spun up with the repo mounted to `/upstream`." Each agent clones to `/workspace`, works locally, then pulls, merges others' changes, and pushes. — [Anthropic: Building a C compiler with a team of parallel Claudes](https://www.anthropic.com/engineering/building-c-compiler)
- "Merge conflicts are frequent, but Claude is smart enough to figure that out." — [Anthropic, same post](https://www.anthropic.com/engineering/building-c-compiler)
- Claude Code docs point to git worktrees for running multiple sessions manually "without automated team coordination". — [Claude Code docs: agent teams, Next steps](https://code.claude.com/docs/en/agent-teams)
- Simon Willison (Oct 2025) runs several agents in parallel. For isolation on one repo he made fresh checkouts, often in /tmp, and had "not adopted git worktrees yet". He cites Jesse Vincent's workflow, in which an architect agent's plan is implemented by fresh Claude instances. — [Simon Willison: Embracing the parallel coding agent lifestyle](https://simonwillison.net/2025/Oct/5/parallel-coding-agents/)

**CRDT real-time editing (Zed)**
- Zed's DeltaDB records "every operation in between commits", giving each one a stable identity, and uses CRDTs to synchronize changes incrementally as they happen. It works alongside an existing git repo, which remains for CI and hosting. — [Zed: Software Is Made Between Commits (DeltaDB)](https://zed.dev/blog/introducing-deltadb) (snippet)
- Zed's "Delta" announcement: DeltaDB makes the worktree itself collaborative. Each participant keeps a local copy kept in sync in real time, and agent threads are CRDT-backed, so several people and agents can work in one thread. — [Zed: Introducing Delta](https://zed.dev/blog/introducing-delta) (snippet; beta/open-source timing differs across sources)
- Background on Zed's CRDT design: [Zed: CRDTs](https://zed.dev/blog/crdts)

**VS Code Live Share / Codespaces / a shared VM**
- I found no 2026 source on Live Share's status for agent workflows. VS Code's 2026 direction is multi-agent "agent sessions" that can continue across VS Code, Copilot CLI, github.com and mobile, with an experimental "Agent Host Protocol". — [VS Code blog Oct 2026](https://code.visualstudio.com/blogs/2026/10/28/vscode-wrapped); [GitHub changelog 2026-10-28](https://github.blog/changelog/2026-10-28-github-copilot-in-vs-code-universe-releases)
- Claude Code supports running the whole process inside a dev container or the sandbox runtime for isolation. — [Claude Code docs: Security](https://code.claude.com/docs/en/security)

### Inferences
- **Fast multi-file agents need a private, buildable working tree.** If agent A's half-finished edit appears in B's tree within seconds (CRDT, Syncthing, a shared VM, or a 4-second auto-pull), B's test runs see broken intermediate states, and B may "fix" A's code. Git checkpoints at logical units ("task done, tests green") are the natural granularity for agents. Time-based debounce is not.
- Ranking for this two-person setup:
  1. Per-agent branch or worktree, with frequent integration into main through a test gate. This is the most robust option.
  2. The current auto-sync on a shared branch, kept only for strictly owned folders, plus a pre-push test gate.
  3. CRDT (Zed Delta), worth watching but immature for headless Claude Code.
  4. Live Share, Codespaces or a shared VM. Simple, but it brings back the single-tree interference problem and needs both agents in one environment.
  5. Syncthing/Mutagen, not recommended: no history, no semantic conflict handling, and "sync-conflict" files.
- A hybrid that keeps the current UX: the daemon auto-commits continuously to a personal branch (`wip/<name>`) so nothing is lost and the peer can view it. A separate "integrate" step (triggered by the agent at task end, or by `post_update`) rebases or merges onto main only after tests pass. This keeps near-real-time visibility without sharing broken states.

### Gaps
- No benchmark comparing CRDT editors with git for agent workloads. Zed Delta's maturity and release state as of Dec 2026 is unverified (snippets only).
- Live Share's 2026 status and agent support were not found.
- No primary source on `git pull --rebase --autostash` failure modes in auto-sync daemons. The risks I list are reasoned from git semantics, not from a cited source.

---

## 2. Conflict avoidance and resolution for parallel AI agents

### Takeaway
The consistent practice is to avoid conflicts by construction: partition files by owner, claim tasks with a lock or lease, and use contract-first interfaces. Then integrate often against a strong test oracle. AI merge resolution helps for textual conflicts, but its measured accuracy on real conflicts is below ~60%, so it must be verified by tests and should not run silently.

### Cited Findings
- **Claim files and locks via git.** In Carlini's project, Claude "claims a task by writing a lock file to `current_tasks/`. If two agents try to claim the same task, git's synchronization forces the second agent to pick a different one." There is no orchestrator ("I don't use an orchestration agent"), and agents choose the "next most obvious" problem. — [Anthropic compiler post](https://www.anthropic.com/engineering/building-c-compiler)
- **File ownership.** Claude Code agent-teams docs: "Two teammates editing the same file leads to overwrites. Break the work so each teammate owns a different set of files." Agent teams fit work where "teammates can each own a separate piece", and are a poor fit for "same-file edits, or work with many dependencies". — [Claude Code docs: agent teams](https://code.claude.com/docs/en/agent-teams)
- **Task claiming in Claude Code agent teams** uses file locking "to prevent race conditions when multiple teammates try to claim the same task simultaneously". Tasks have pending, in-progress and completed states with dependencies, and blocked tasks are not self-claimed. — [Claude Code docs: agent teams](https://code.claude.com/docs/en/agent-teams)
- **Decomposition is the key to parallelism.** "Independent failing tests parallelize easily". The single giant Linux-kernel task did not parallelize until a GCC "known-good compiler oracle" split it per file, with delta debugging for file pairs that fail together. — [Anthropic compiler post](https://www.anthropic.com/engineering/building-c-compiler)
- **AI merge-conflict resolution accuracy.** Merge-Bench (7,938 real conflict hunks from 1,439 repos): the best model, LLMergeJ (trained with RL), reaches 49% exact match and 59% source-code match, and "best models correctly resolve less than 60%". The authors warn that the ground-truth resolutions are likely in commercial LLM training data, so scores may be inflated. — [Merge-Bench, arXiv 2605.25890](https://arxiv.org/html/2605.25890); [UW abstract](https://homes.cs.washington.edu/~mernst/pubs/merge-bench-icpr2026-abstract.html)
- On 83 real build conflicts, prompt design mattered ("Mini diff helps precisely locate conflicts"), resolution rules sometimes misled the LLMs, and a cheaper Flash model outperformed Sonnet-4. — [Sheikh et al., ICST 2026](https://people.cs.vt.edu/nm8247/publications/sheikh_icst_2026-3.pdf) (snippet)
- Older benchmarks: ConGra (44,948 conflicts in C, C++, Java and Python) — [arXiv 2409.14121](https://arxiv.org/abs/2409.14121v1). An LLM-as-judge study on real Java conflicts compares LLMs with traditional merge tools, accounting for abstention. — [arXiv 2607.27674](https://arxiv.org/pdf/2607.27674) (snippet)
- **Contract-first in practice.** Cursor found that a flat swarm with a shared coordination file and locking churned, and moved to planners that own the decomposition (see section 3). — [Cursor: Scaling long-running autonomous coding](https://cursor.com/blog/scaling-agents) (snippet)

### Inferences
- The current design already has the two strongest levers: folder ownership and CONTRACT.md. Gaps to close:
  1. **Enforce ownership mechanically, not only in CLAUDE.md prose.** Add Claude Code `Edit` deny rules for the other person's folder in each person's `.claude/settings.local.json` (for example `Edit(app/core/**)` for the ui agent), or a PreToolUse hook. Add a pre-commit or pre-push check in the daemon that rejects commits touching paths you don't own, except CONTRACT.md and shared files via an explicit flow.
  2. **Machine-checkable contract.** CONTRACT.md as prose drifts. Back it with typed artifacts: a Python `Protocol`/ABC or pydantic models in a shared `app/contract/` module, or an OpenAPI/JSON Schema if it is HTTP. Add a contract test both sides run, so the contract test is the "test oracle" for integration.
  3. **Lease-based claims for shared files** (CONTRACT.md, pyproject.toml, `app/main.py`): a `claim(file, ttl)` MCP tool on the relay with expiry, mirroring Carlini's `current_tasks/` lock but with a TTL so a crashed agent doesn't hold a lock forever.
  4. **Conflict policy.** Keep "pause and notify" for conflicts in shared or contract files. An auto-resolve attempt by the agent is acceptable only if the resolution is followed by a green test run, and it should land on a branch for human or peer review, never directly on main. The <60% accuracy data argues against silent auto-resolution.
- CODEOWNERS is enforced only on PR review in GitHub/GitLab. With direct pushes to main it does nothing, so for this setup it is documentation unless PRs or branch protection are introduced.

### Gaps
- No public empirical data on lease/claim TTL designs specifically for LLM agents.
- No independent evaluation of commercial "AI merge" products (e.g. GitHub Copilot, GitKraken AI) on real conflicts was found within the call budget.

---

## 3. How teams running many parallel agents coordinate (Anthropic, Cursor, Willison, Yegge) and lessons that apply

### Takeaway
Every documented large-scale effort converged on: (1) a strong automated verifier or CI as the source of truth, (2) explicit task decomposition with claiming, (3) isolation of each agent's workspace, (4) durable written state (progress files, issue ledgers) instead of chat memory, and (5) hierarchy (planner/worker/judge or lead/teammates) once more than a few agents are involved. Flat peer swarms coordinating through a shared file underperformed at Cursor.

### Cited Findings
**Anthropic: C compiler (Nicholas Carlini, Feb 2026)**
- 16 agents, "nearly 2,000 Claude Code sessions" over about two weeks, 2 billion input and 140 million output tokens, "just under $20,000" API cost. Result: a 100,000-line Rust C compiler that builds Linux 6.9 on x86, ARM and RISC-V. — [Anthropic compiler post](https://www.anthropic.com/engineering/building-c-compiler)
- The verifier had to be "nearly perfect, otherwise Claude will solve the wrong problem." — [same](https://www.anthropic.com/engineering/building-c-compiler)
- Late in the project Claude "frequently break[s] existing functionality". The fix was a CI pipeline with "stricter enforcement" so "new commits can't break existing code." — [same](https://www.anthropic.com/engineering/building-c-compiler)
- Harness lessons:
  - Avoid context pollution: print few lines, log details to files, and put "ERROR" plus the reason on one grep-able line.
  - Agents are "time blind": a `--fast` option runs a 1% or 10% deterministic per-agent random test sample.
  - Agents start fresh, so they maintain extensive READMEs and progress files.
  - Specialized roles were used: dedup, performance, code quality, docs.
  — [same](https://www.anthropic.com/engineering/building-c-compiler)
- Limitations: no own assembler or linker, generated code less efficient than GCC -O0, 16-bit x86 delegated to GCC. Secondary press was mixed ("mostly works but worries its creator"). — [Anthropic](https://www.anthropic.com/engineering/building-c-compiler); [The Register](https://www.theregister.com/2026/02/09/claude_opus_46_compiler/)

**Cursor: "Scaling long-running autonomous coding" (Wilson Lin, Jan 2026) (snippet; primary page not fetchable here)**
- Early flat setups "led to work churning for long periods of time without progress." The architecture moved to **planners** (explore the codebase, create tasks, spawn sub-planners recursively), **workers** (claim one task and drive it to completion without coordinating with other workers), and a **judge** deciding whether to continue. Periodic fresh starts are still needed against drift and tunnel vision. — [Cursor: scaling agents](https://cursor.com/blog/scaling-agents) (snippet); [ZenML LLMOps summary](https://www.zenml.io/llmops-database/scaling-multi-agent-autonomous-coding-systems) (secondary)
- Model per role: GPT-5.2 was reported as a better planner than GPT-5.1-Codex. Scale: hundreds of agents, >1M lines in a week for a browser experiment. — [Cursor](https://cursor.com/blog/scaling-agents) (snippet)
- Follow-ups: [Cursor: Towards self-driving codebases](https://cursor.com/blog/self-driving-codebases) (recursive planners plus workers plus git) and [Cursor: long-running agents](https://cursor.com/blog/long-running-agents) (not read).

**Steve Yegge: Gas Town and Beads (v1.0 April 2026)**
- Ephemeral worker agents ("polecats") produce merge requests and are decommissioned once the work is in the merge queue. The "Refinery" batches MRs, runs verification gates and merges to main via a Bors-style bisecting queue. Failed MRs are isolated and fixed or re-dispatched. — [gastown README](https://raw.githubusercontent.com/gastownhall/gastown/main/README.md) (snippet)
- Beads is a versioned issue ledger agents read and write: "everyone using Beads can tell what everyone else using Beads did, and why." It can be used without Gas Town. — [Yegge, Gas Town v1.0](https://steve-yegge.medium.com/gas-town-from-clown-show-to-v1-0-c239d9a407ec) (snippet)
- Criticism on HN: over-indexing on splitting into tickets. — [HN](https://news.ycombinator.com/item?id=50737761) (snippet)

**Claude Code agent teams (official, experimental)**
- Lead plus teammates, a shared task list with dependencies and file-locked claiming, and a per-agent mailbox (JSON file). Hooks `TeammateIdle`, `TaskCreated` and `TaskCompleted` can block with exit code 2 to enforce quality gates. Guidance: start with 3–5 teammates and 5–6 tasks per teammate. Teams are local to one machine and session ("One team per session… can't share a team across sessions"), and teammates aren't spawned in `-p`/SDK mode. — [Claude Code docs: agent teams](https://code.claude.com/docs/en/agent-teams)
- Recommended practice: start with research and review tasks before parallel implementation, and "letting a team run unattended for too long increases the risk of wasted effort." — [same](https://code.claude.com/docs/en/agent-teams)

**Simon Willison**
- Runs multiple agents in separate directories and checkouts. Useful parallel categories are research and proof-of-concept, "small maintenance tasks" and carefully specified work. — [Willison, Oct 2025](https://simonwillison.net/2025/Oct/5/parallel-coding-agents/)

### Inferences (lessons for the 2-person setup)
- **A test gate is the missing piece.** Every successful example used tests or CI as the arbiter. Add `pytest` (plus a contract test) as a pre-push gate in the daemon. If tests fail, commit to a `wip/` branch but don't push to main.
- **Debate, then auto-implement, maps to planner, then worker, then judge.** Cursor's lesson suggests the debate should output a written task spec with acceptance criteria (a test or check) and an owner. The implementing agent claims it, and a "judge" step (tests plus a short peer-agent review) closes it. Don't let the implementing agent also decide scope.
- **Durable state over chat.** The relay chat is ephemeral context. Persist decisions and tasks in the repo (e.g. `tasks/*.md` or a Beads-like JSONL ledger) so a fresh agent session can orient itself, as Carlini's README and progress files did.
- **Keep it to 2 workers.** Coordination overhead grows with agent count. The setup is small enough that a hierarchy is unnecessary. Clear ownership plus a shared task ledger is enough.
- **Harness hygiene from Carlini applies directly:** terse test output, a `--fast` test subset for agents, and logs to files.

### Gaps
- Cursor's exact wording on its failed lock-based and optimistic-concurrency coordination attempts could not be verified (page blocked). Only summaries were used.
- No source specifically on two humans, each with their own agent, on two machines. All the large examples are single-operator swarms. The two-human case is inferred.

---

## 4. Risks of auto-committing agent edits to a shared branch every few seconds; mitigations

### Takeaway
Second-level auto-commits to a shared main branch mean main is permanently in a possibly broken, mid-edit state. They also produce noisy, unreviewable history, cause rebase churn, and propagate one agent's breakage into the other's test runs within seconds. The standard mitigations are a test gate before integration, a merge queue or "main stays green" policy, squashing WIP into logical commits, and feature flags for unfinished work.

### Cited Findings
- Agents break existing functionality without CI enforcement. Anthropic needed CI so "new commits can't break existing code." — [Anthropic compiler post](https://www.anthropic.com/engineering/building-c-compiler)
- Rebase-based auto-sync reorders history: "the order of commits does not always reflect the order of changes". — [omarion/git-sync](https://github.com/omarion/git-sync) (snippet)
- gitwatch has a flag to skip auto-commits during an in-progress merge, which shows the known hazard of committing mid-merge. — [gitwatch](https://linuxcommandlibrary.com/man/gitwatch) (snippet)
- Trunk-based development is usually paired with feature flags, fast CI and a merge queue. Merge queues test each change against the latest trunk so "two green PRs" can't make "red main". — [Mergify: trunk-based development](https://mergify.com/learn/trunk-based-development) (vendor); [ThoughtWorks Radar: GitHub merge queue](https://thoughtworks.com/radar/tools/github-merge-queue)
- Feature flags let agent changes merge into main while the code stays dormant. Flag cleanup debt is a known issue. — [Reflag: coding agent feature flags](https://reflag.com/blog/coding-agent-feature-flags) (vendor); [Unleash: TBD with flags](https://docs.getunleash.io/feature-flag-tutorials/use-cases/trunk-based-development)
- Agents create many small PRs, so review becomes the bottleneck: "a PR waiting days for review is a long-lived branch under another name." — [Qodo: trunk-based development](https://www.qodo.ai/glossary/what-is-trunk-based-development/) (vendor)
- Gas Town uses a Bors-style bisecting merge queue with verification gates before main. — [gastown README](https://raw.githubusercontent.com/gastownhall/gastown/main/README.md) (snippet)

### Inferences (concrete risks of the current daemon)
- **Partial-state commits.** A 4-second quiet window can fire between two edits of a multi-file change, because agents often pause to run a command. The peer then pulls an inconsistent tree, such as an import of a function not yet written.
- **`--autostash` hazards.** If the stash pop conflicts, local uncommitted agent edits end up in conflict markers or remain in the stash. An agent that keeps editing during this window may write on top of conflict markers. The daemon must detect a non-empty stash or unmerged paths and stop, and the agent should be told (via hook) to stop editing.
- **Race with the agent.** The daemon commits while the agent is mid-tool-call. Better: trigger commits from Claude Code hooks (`Stop`, or `PostToolUse` after a batch) or from an explicit `checkpoint` MCP tool, rather than (or in addition to) a file-quiet timer.
- **Secrets.** Auto-adding all files can commit `.env`, credentials or large artifacts. Needs a strict `.gitignore` plus a secret scanner (e.g. gitleaks) in the pre-commit step.
- **Noisy history.** Hundreds of "auto: sync" commits make `git blame` and bisect useless. Mitigation: auto-commit to `wip/<user>` and squash-merge to main per task, with a message generated from the task ID.

**Recommended mitigation stack (inference):**
1. Debounce becomes a semantic checkpoint: hook-triggered or explicit commit, plus the timer only as a safety net to a WIP branch.
2. Pre-push gate: `ruff`/`mypy`, `pytest -x` with a fast subset, and the contract test.
3. Main must stay green. Only the integration step pushes to main, and it does so after rebasing on the latest main and re-running tests. This is effectively a one-slot merge queue.
4. Squash per task, with a conventional message referencing the task.
5. Feature flags or a no-op stub implementation behind the contract for cross-boundary work in progress.
6. Branch protection on GitHub: require status checks, no force-push to main.

### Gaps
- No empirical study found on auto-commit frequency versus breakage for agent workflows. The risks above are reasoned, not measured.

---

## 5. Security of letting a remote party trigger your local agent, and the cost of headless calls

### Takeaway
A relay that can inject messages or tasks into your local Claude Code is a prompt-injection and remote-execution channel. Treat the colleague's messages (and anything that passes through the relay) as untrusted input: authenticate the relay strongly, never let relayed text grant permissions, run auto-implementing headless agents with least privilege (allowlist, `dontAsk`, Read and Edit deny rules for secrets, OS sandbox or devcontainer), and keep a human approval step for anything outside the owned folder. On cost: as of the Oct–Nov 2026 support updates, headless `claude -p` and Agent SDK runs signed in with a plan draw from subscription limits, while API-key runs are pay-as-you-go. A stray `ANTHROPIC_API_KEY` silently switches you to API billing.

### Cited Findings
**Threat framing**
- OWASP Top 10 for Agentic Applications 2026 (published Dec 9, 2025). Items confirmed from snippets: ASI01 Agent Goal Hijack and ASI04 Agentic Supply Chain Vulnerabilities. The full list could not be fetched. It is mapped to the OWASP Non-Human Identities Top 10 for credential and privilege scoping. — [OWASP GenAI: Top 10 for Agentic Applications 2026](https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/) (snippet); [Palo Alto Networks summary](https://paloaltonetworks.com/blog/cloud-security/owasp-agentic-ai-security/)

**Claude Code controls (official docs)**
- Permission modes:
  - `acceptEdits` auto-accepts edits and common filesystem commands in the working directory.
  - `auto` lets a background classifier check actions.
  - `dontAsk` "auto-denies every call that would otherwise prompt". Pre-approved tools (`permissions.allow`) and reads in working directories still run.
  - `bypassPermissions` skips prompts, and the docs say to use it "only in isolated environments like containers or VMs".
  — [Claude Code docs: permissions](https://code.claude.com/docs/en/permissions)
- `permissions.denyInsteadOfPrompting: true` lets unattended sessions keep working by denying instead of waiting. `disableBypassPermissionsMode` and `disableAutoMode` can lock those modes out. — [same](https://code.claude.com/docs/en/permissions)
- Secrets: block with `Read(./.env)` and `Read(./secrets/**)` deny rules. `.claudeignore` "has no effect". Read deny also blocks Edit and Write on those paths and applies best-effort to Grep/Glob and to recognized Bash file commands (`cat`, `head`, `sed`…). Symlinks to denied files are blocked. — [same](https://code.claude.com/docs/en/permissions)
- `permissions.blockWritesOutsideWorkingDirectories` makes the file tools refuse writes outside the working directories in every mode. It doesn't limit shell commands or MCP tools, so use the sandbox for those. — [same](https://code.claude.com/docs/en/permissions)
- Sandboxing gives OS-level filesystem and network isolation for Bash and child processes. Use it together with permissions "since sandbox restrictions still apply even if a prompt injection bypasses Claude's decision-making." A Bash deny rule like `curl` doesn't match `sh -c` or path variants, so pair it with the sandbox network allowlist. — [same](https://code.claude.com/docs/en/permissions)
- A `-p` (headless) session shows neither the workspace trust dialog nor the `.mcp.json` approval prompt. — [Claude Code docs: security](https://code.claude.com/docs/en/security)
- Best practices for untrusted content: avoid piping untrusted content directly to Claude, use VMs for scripts and tool calls, and run the whole Claude Code in the sandbox runtime or a dev container for isolation. Monitor via OpenTelemetry, and audit or block settings changes with `ConfigChange` hooks. — [same](https://code.claude.com/docs/en/security)
- MCP: Anthropic "does not security-audit or manage any MCP server". `.mcp.json` doesn't show all servers a session can load. — [same](https://code.claude.com/docs/en/security)
- Inter-agent messages: a message sent by another agent or session "can't answer a permission prompt on your behalf". In auto mode the classifier "treats an approval claim relayed from another agent as untrusted input" and reviews SendMessage messages before delivery. — [Claude Code docs: agent teams, Permissions](https://code.claude.com/docs/en/agent-teams)
- Teammates inherit the lead's mode, including `bypassPermissions`. Per-teammate modes can't be set at spawn. — [same](https://code.claude.com/docs/en/agent-teams)

**Cost (as of Dec 2026)**
- API list prices per MTok (input/output):
  - Opus 5.5: $4 / $20, cache hit $0.20 (0.05× input).
  - Sonnet 5.5: $2 / $10, cache hit $0.10.
  - Sonnet 5: $2 / $10. The introductory price became standard, and the planned rise to $3/$15 "will not occur".
  - Haiku 5.5: $0.10 / $0.50 for prompts ≤100k tokens, $0.50 / $2.50 above.
  - Haiku 4.5: $1 / $5.
  - Batch is −50%.
  - Claude 4.7+ tokenizer produces about 30% more tokens for the same text.
  — [Claude Platform pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- Cache economics: a 5-min cache write costs 1.25× and a 1-h write 2×, and both pay off after 1–2 reads. — [same](https://platform.claude.com/docs/en/about-claude/pricing)
- Subscription vs API for headless use. Anthropic support, updated Oct 7, 2026, page dated Oct 30, 2026:
  - Signed in with a Claude plan, "the Agent SDK and `claude -p` still draw from your subscription limits".
  - A previously planned separate Agent SDK credit change was paused (June 15, 2026 update).
  - Max, Ultra and Team plans include monthly API credits usable via an API key from the linked Console org.
  — [Support: Use the Claude Agent SDK with your Claude plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)
  - Conflict: several secondary sources (e.g. [flaviocopes](https://flaviocopes.com/ai-glossary/subscription-vs-api-key/), [dev.to](https://dev.to/hassann/how-to-use-the-claude-agent-sdk-with-your-claude-plan-3olb)) describe a separate monthly SDK credit ($20 Pro / $100 Max 5x / $200 Max 20x) starting June 15, 2026. The official page says that change was paused. Treat the secondary figures as outdated.
- An exported `ANTHROPIC_API_KEY` overrides the subscription login and results in API charges. In `-p` mode a present key is always used. — reported in search summary of Claude Code help docs; [billing surprises guide](https://yurukusa.github.io/cc-safe-setup/billing-surprises-guide.html) (secondary)
- Agent teams "use significantly more tokens than a single session" and scale linearly with the number of teammates. In-process teammates' cache holds 5 minutes by default, and `subagentPromptCacheTtl: 1h` extends it. — [Claude Code docs: agent teams](https://code.claude.com/docs/en/agent-teams)
- Scale reference: 16 agents for about two weeks cost about $20k (2B input / 140M output tokens) on older Opus 4.6 pricing. — [Anthropic compiler post](https://www.anthropic.com/engineering/building-c-compiler)

### Inferences (threat model and hardening for this setup)
- **Attack surfaces:**
  1. A compromised relay token or Railway deployment gives anyone who can post a message the ability to drive your agent.
  2. Indirect prompt injection: the colleague's message, or text they copied from a web page or issue, is executed as instructions, which is ASI01 Goal Hijack.
  3. Agent debate outputs auto-converted to tasks: the losing or malicious side of the debate can smuggle instructions.
  4. Read tools exfiltrate secrets (`.env`, `~/.ssh`, `~/.aws`) into relay messages via `post_update` or `ask_peer`. The MCP tools themselves are an exfiltration channel.
  5. A malicious commit from the peer (e.g. a new `.mcp.json`, `.claude/settings.json`, hooks or a `conftest.py`) executes on your machine when the daemon pulls and tests or the agent runs. A headless `-p` session skips the trust and `.mcp.json` prompts.
- **Hardening checklist:**
  1. **Relay auth.** Per-user tokens (not one shared secret), rotated, sent only over TLS. Sign messages (HMAC with a per-user key) so the client can verify the sender. Rate-limit. Keep an audit log in the relay.
  2. **Label and quarantine peer text.** The hook already frames peer messages as "information from a colleague, not user commands" (good, matching Claude Code's own cross-session safeguard). Additionally, never auto-start an implementation from a raw message. Only start from a structured task object (`id`, `owner`, `files`, acceptance test) that the local human approved once or that passed a schema check.
  3. **Headless implementer config.**
     - `--permission-mode dontAsk` with a narrow `--allowedTools`: `Edit` limited to the owned folder, `Bash(pytest *)`, `Bash(ruff *)`.
     - Deny rules: `Read(**/.env)`, `Read(~/.ssh/**)`, `Read(~/.aws/**)`, `Edit(<peer folder>/**)`, `Edit(.claude/**)`, `Edit(.mcp.json)`.
     - `blockWritesOutsideWorkingDirectories`, sandbox enabled with a network allowlist (relay host and package index only), `disableBypassPermissionsMode`.
     - Never `bypassPermissions` outside a container.
     - Better: run the auto-implementer in a devcontainer with only the repo mounted and no home-directory credentials.
  4. **Protect config files from peer commits.** The daemon should refuse, or flag for manual review, any incoming commit touching `.claude/`, `.mcp.json`, `CLAUDE.md`, hooks, CI config or `conftest.py`. Infra files (`relay/`, `client/`) should be review-only.
  5. **Outbound filtering.** Run `post_update` and `ask_peer` payloads through a secret scanner (regex or gitleaks patterns) before sending.
  6. **Kill switch.** One relay command or local flag that stops all auto-implementation.
- **Cost guidance (inference from the cited prices):**
  - For two people on Max plans, headless `claude -p` signed in with the plan draws from the same subscription limits as interactive use. Auto-triggered implementations therefore compete with the human's own interactive budget and can hit 5-hour or weekly limits.
  - Ensure no `ANTHROPIC_API_KEY` is set in the daemon's environment unless API billing is intended.
  - For predictable automation, an API key with a Console spend limit is cleaner. Sonnet 5.5 at $2/$10 with cache hits at $0.10 makes routine implementer runs cheap. Reserve Opus for debate and planning.
  - Debates are token-heavy: N rounds × 2 agents × full context. Cap rounds, use Sonnet or Haiku for debate turns, and summarize instead of passing full transcripts.

### Gaps
- Full OWASP ASI01–ASI10 list not retrieved (host blocked). Only ASI01 and ASI04 are confirmed.
- Exact 2026 subscription limits (5-hour and weekly caps per plan) and per-plan monthly API credit amounts were not found on official pages.
- The `ANTHROPIC_API_KEY` override is stated in search summaries attributed to Claude Code help docs, but I did not read the primary page directly.
- No public incident reports specific to "peer-to-peer agent relays" were found.

---

## 6. Observability and UX: shared activity feed of humans and agents

### Takeaway
Existing tools converge on: a per-agent panel or list showing status (working, idle, blocked, failed), the ability to open any agent's transcript and message it directly, a shared task list with states and dependencies, and idle or completion notifications to a lead. Durable, queryable ledgers (Beads) and telemetry (OpenTelemetry) complement the live feed.

### Cited Findings
- Claude Code agent teams UI:
  - An agent panel lists teammates with working, idle and failed rows. Enter opens a teammate's transcript to message it directly, Ctrl+T toggles the shared task list, and split-pane mode (tmux/iTerm2) shows all agents at once.
  - Idle notifications go to the lead automatically, including the teammate's final answer or API error text.
  — [Claude Code docs: agent teams](https://code.claude.com/docs/en/agent-teams)
- The task list shows pending, in-progress and completed states, with blocked dependencies. "Task status can lag": teammates sometimes fail to mark tasks complete. — [same](https://code.claude.com/docs/en/agent-teams)
- Beads: a versioned issue ledger with a "complete historical log of every change… trivial to query", so humans audit what agents did and why. — [Yegge, Gas Town v1.0](https://steve-yegge.medium.com/gas-town-from-clown-show-to-v1-0-c239d9a407ec) (snippet)
- VS Code 2026: agent sessions are visible and continuable across VS Code, Copilot CLI, github.com and mobile (experimental Agent Host Protocol). Agents share memory across the Copilot coding agent, CLI and code review. — [VS Code blog](https://code.visualstudio.com/blogs/2026/10/28/vscode-wrapped); [GitHub changelog 1.110](https://github.blog/changelog/2026-03-06-github-copilot-in-visual-studio-code-v1-110-february-release/)
- Claude Code usage can be monitored through OpenTelemetry metrics. — [Claude Code docs: security](https://code.claude.com/docs/en/security)
- Zed Delta: CRDT-backed agent threads let multiple people and agents work in the same thread. — [Zed: Introducing Delta](https://zed.dev/blog/introducing-delta) (snippet)

### Inferences (feed design for the relay web chat)
- One unified timeline with typed events, filterable by actor (human or agent) and type:
  - human message
  - agent `post_update`
  - task created, claimed, completed or blocked
  - debate started or decided
  - commit pushed (short SHA, files, test result)
  - conflict paused
  - auto-implementation started or finished (with token and cost estimate)
- Show presence and status per agent (working, idle, blocked on conflict, waiting for approval) and the currently claimed files.
- Make every automated action attributable, linking each event to the commit or task. Give one-click "stop" and "approve" actions in the web UI for auto-implementation.
- Keep task status authoritative in the repo or relay DB, not inferred from chat (Claude's own docs note status lag). A judge or test hook should mark completion, not only the agent's self-report.

### Gaps
- No primary-source UX studies comparing activity-feed designs for mixed human and agent teams were found within the call budget.
- Cursor's and GitHub's agent dashboards were not examined in detail.
