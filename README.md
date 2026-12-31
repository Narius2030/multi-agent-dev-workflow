# multi-agent-dev-workflow

A development workflow in which AI agents have separate roles and you make the decisions. You talk only to **Claude Code**: it runs the work and writes the code. It calls **Google Antigravity** (Gemini) to plan features and review changes. For a feature, nothing is coded before you approve the plan, and nothing is finished before you accept the result.

It is built from reusable **agent skills**, plus the hooks and the `taskplan` command that enforce the roles. Each skill is a self-contained Markdown file (`SKILL.md`) for one kind of engineering request, from quick one-off tasks to gated feature development, debugging, code review, and research. You can also use the skills on their own.

The skills focus on correctness, data integrity, and safety for software and data-platform work. They share a few rules: understand the system before changing it, work from evidence, make focused changes, and never claim a check passed unless it actually ran.

> You can connect MCP to use via Agensi platform: https://www.agensi.io/skills/gemini-agent-engineering-skills

## Skills

| Skill | Folder | Activation | Purpose |
|---|---|---|---|
| `ad-hoc` | [`ad-hoc/`](ad-hoc/SKILL.md) | `[ad-hoc]` tag or a small request | Simple, discrete, on-demand tasks (explain, inspect, small edit, run a diagnostic) with minimal ceremony. |
| `feature-develop` | [`feature-develop/`](feature-develop/SKILL.md) | `[feature-develop]` tag or an approved plan | Gated feature workflow: gather context → write a task plan → **wait for approval** → implement → review against the plan → fix loop → **wait for user acceptance**. |
| `on-call` | [`on-call/`](on-call/SKILL.md) | `[on-call]` tag, a report, or an alert | Claude Code only. Read-only triage of an incident: likely cause, evidence, and a proposed fix. Implements nothing until you approve. |
| `bug-investigation` | [`bug-investigation/`](bug-investigation/SKILL.md) | By request type | Evidence-driven root-cause analysis for bugs, test failures, regressions, and data-pipeline anomalies. |
| `code-review` | [`code-review/`](code-review/SKILL.md) | By request type | Reviews diffs and PRs/MRs for correctness, data integrity, security, operability, and regression risk. |
| `clean-code-engineering` | [`clean-code/`](clean-code/SKILL.md) | By request type / via `ad-hoc` & `feature-develop` | Pragmatic clean-code and software-design principles: simplest maintainable solution, avoiding unnecessary abstractions, patterns, or dependencies. |
| `research-decision` | [`research-decision/`](research-decision/SKILL.md) | By request type | Technical research, library/version evaluation, architecture trade-offs, and ADRs. |
| `reverse-engineering` | [`reverse-engineering/`](reverse-engineering/SKILL.md) | By request type | Rebuilds a working picture of an unfamiliar codebase or pipeline: entry points, call graphs, config, data flow. |

## Repository layout

```text
.
├── ad-hoc/               SKILL.md, task template
├── bug-investigation/    SKILL.md
├── clean-code/           SKILL.md
├── code-review/          SKILL.md
├── feature-develop/      SKILL.md, plan template
├── on-call/              SKILL.md
├── research-decision/    SKILL.md, note template
├── reverse-engineering/  SKILL.md
├── claude-agents/        Claude Code subagents: agy-reviewer, oncall-planner
├── hooks/                approval gate, decision recorder, read-only guards, tests
├── bin/taskplan          task state, and the calls to Antigravity
├── AGENTS.md             global rules for both agents
├── taskplan.json         example model settings
└── install-skills.sh
```

Each `SKILL.md` starts with YAML frontmatter that the agent uses to discover the skill and decide when to use it:

```markdown
---
name: <skill-name>
description: <when and why the agent should use this skill>
---

# Skill title
...instructions...
```

## Installation

### Skills only

Copy the skill folders you want into Antigravity's skills directory and restart it:

```shell
mkdir -p ~/.gemini/config/skills
cp -R bug-investigation clean-code code-review research-decision reverse-engineering ~/.gemini/config/skills/
```

`ad-hoc`, `feature-develop`, and `on-call` need the full workflow below.

### Full workflow with Claude Code and Antigravity

You need macOS or Linux, Git, Python 3.9 or later, [Claude Code](https://claude.com/claude-code), and the Antigravity CLI (`agy`), both signed in.

1. **Preview, then install.** This changes global settings for both agents: it links the skills, subagents, hooks, and `AGENTS.md` (as `~/.claude/CLAUDE.md` and `~/.gemini/AGENTS.md`), and adds hooks to `~/.claude/settings.json` and `~/.gemini/config/hooks.json`. Your own files are never overwritten; they are listed as `SKIP`, and you merge those by hand. The links point into this folder, so keep it where it is.

   ```shell
   ./install-skills.sh --dry-run
   ./install-skills.sh
   ```

2. **Create a private repo for task plans.** `taskplan` needs `~/shared-repository` to be a Git repo with a `task-plans` folder. Plans can hold internal details, so never make it public. `taskplan` commits there, and pushes if there is a remote.

   ```shell
   git init ~/shared-repository
   mkdir -p ~/shared-repository/task-plans
   cp taskplan.json ~/shared-repository/       # optional: choose the Gemini models
   # optional: back it up to a PRIVATE remote
   git -C ~/shared-repository remote add origin <your-private-repo-url>
   ```

3. **Enroll each project** where you want the approval gate. Other projects are left alone.

   ```shell
   cd /path/to/your/project && ~/.local/bin/taskplan init
   ```

4. **Check the setup.** This makes one small Antigravity call. Without a remote it reports one `FIX` line, which you can ignore if you only work on one machine.

   ```shell
   ~/.local/bin/taskplan doctor
   ```

Restart Claude Code, open it in the project, and try: `[feature-develop] <what you want>`.

**To uninstall**, delete the links that `./install-skills.sh --dry-run` lists as `ok`, and restore the two settings files from the `.before-taskgate` copies next to them, or remove the hook entries by hand if you changed the files since.

### Troubleshooting

- **Antigravity follows old rules or an old skill.** It loads every global rules file it finds: `AGENTS.md` and `GEMINI.md` in both `~/.gemini/` and `~/.gemini/config/`. They add up; none replaces another. Remove rules that contradict this repo's `AGENTS.md`; the installer lists such files as `CHECK`. Reviews use the `code-review` skill, so make sure `~/.gemini/config/skills/code-review` points to this repo.
- **Antigravity hangs or times out with no answer.** It waits for every MCP server in `~/.gemini/config/mcp_config.json` before it starts, for up to 5 minutes. With `agy` 1.6.6 in headless mode we saw this even for servers marked as disabled. Remove a server that cannot connect: `agy mcp remove <name>`.
- **Antigravity could not read something it needs.** Refused calls are logged in `~/.gemini/antigravity-cli/agy_guard.jsonl`. To let it read folders outside the project, set `AGY_READ_ROOTS=/path/a:/path/b`.
- **An edit is blocked by the task gate.** The project is enrolled and has no active task. Ask Claude Code to open one with `[ad-hoc]` or `[feature-develop]`.

## Usage

### Tag-gated skills

Tags select a workflow explicitly:

```text
[ad-hoc] Explain why this cron expression fires twice a day: 0 */12 * * *
```

```text
[feature-develop] Add idempotent retry handling to the Kafka consumer in ingest/
```

### Two-agent workflow

**You talk to Claude Code only**, in the terminal or in the Code tab of the Claude desktop app. It is the orchestrator: it takes your request, keeps the task state, writes and tests the code, and reports back. You never need to open Antigravity or carry messages between the two.

**Antigravity works only when it is called.** Claude Code starts it in the background for one job, a plan or a review, and it exits when that job is done. It is read-only, cannot ask you anything, and never calls Claude Code. If it has a question, Claude Code asks you.

```text
        request, approve / accept / deny
  You <------------------------------------> Claude Code   orchestrates, codes, tests
                                               |      ^
                              plan or review   v      |  plan, questions, findings
                                             Antigravity   read-only, one job at a time
```

| You ask for | Claude Code | Antigravity |
|---|---|---|
| A question or an explanation | Answers directly | Not called |
| `[ad-hoc]` small change | Changes, checks, and reviews it | Not called |
| `[feature-develop]` | Codes the approved plan and tests it | Plans before you approve, reviews before you accept |
| `[on-call]` | Finds the cause and proposes a fix; codes it after you approve | Reviews the fix |

A feature looks like this in the chat:

```text
You:     [feature-develop] Add idempotent retry handling to the Kafka consumer in ingest/
Claude:  (calls Antigravity for a plan) Here are the solution, files, risks, and tests. Reply `approve` or `deny: ...`
You:     deny: keep the current topic schema
Claude:  (gets a new plan) Here is the updated plan. Reply `approve` or `deny: ...`
You:     approve
Claude:  (codes, tests, calls Antigravity for a review, fixes the findings) Here is the result. Reply `accept` or `deny: ...`
You:     accept
```

You decide by replying in the chat, in English or Vietnamese:

| Reply | Vietnamese | Meaning |
|---|---|---|
| `approve` | `duyệt` | Approve the plan; coding starts |
| `accept` | `chốt` | Accept the finished work |
| `deny: <why>` or `reject: <why>` | `trả lại: <why>` | Send the plan or the work back with a reason |
| `cancel` | `hủy` | Stop the task |
| `skip antigravity` | `bỏ qua antigravity` | Go on without the Antigravity plan or review |

The reply must be the whole message. Add the task's slug if several tasks are waiting, as in `approve my-task`.

State lives in `~/shared-repository/task-plans/`, a separate **private** repo, through `bin/taskplan`. `taskplan init` in a project turns on `hooks/task_gate.py`, which blocks edits and commits without an active task. `hooks/user_decision.py` records your replies, and `hooks/oncall_guard.py` keeps on-call read-only. `hooks/agy_guard.py` keeps Antigravity read-only when Claude Code starts it: reads are approved without a prompt, everything else, including files that look like secrets, is refused and logged in `~/.gemini/antigravity-cli/agy_guard.jsonl` (tests: `python3 hooks/test_agy_guard.py` and `python3 hooks/test_decisions.py`). Set models in `~/shared-repository/taskplan.json` (`plan_model`, `review_model`).

The hooks are guard rails, not a security boundary: they recognize secrets by file name and commands by a list. Review the hooks before you install them, and keep real credentials out of the agents' reach.

### Request-type skills

The other skills are picked by what you ask for, so you don't need a tag:

- "Why does this test fail intermittently?" → `bug-investigation`
- "Review this diff / MR" → `code-review`
- "Refactor this helper cleanly without over-engineering it" → `clean-code-engineering` (also applied by `ad-hoc` and `feature-develop`)
- "Should we use Iceberg or Delta for this table?" → `research-decision`
- "How does data flow through this legacy pipeline?" → `reverse-engineering`

### Recommended routing rule

The skills work best with a global instruction file (for example `AGENTS.md` or `GEMINI.md`) that sets up routing:

| Skill | When to use |
|---|---|
| `ad-hoc` | Simple, discrete, on-demand requests |
| `feature-develop` | New features and substantial enhancements |
| `on-call` | Triage of alerts, incidents, and monitoring reports |
| `bug-investigation` | Debugging, incident analysis, root-cause investigation |
| `code-review` | Reviewing code changes, PRs, and implementation quality |
| `clean-code-engineering` | Applying pragmatic clean-code and design principles during implementation or refactoring |
| `research-decision` | Technical research, technology evaluation, architecture decisions |
| `reverse-engineering` | Understanding undocumented systems, legacy code, and existing behavior |

- `[ad-hoc]`, `[feature-develop]`, and `[on-call]` select those skills explicitly.
- For other tasks, select a relevant skill based on the request.

## Prerequisites

- For the skills alone: an agent runtime that supports `SKILL.md` skills (e.g. Google Antigravity).
- For the full workflow: see [Installation](#installation).

## Contributing

1. Make a folder named after the skill, with a `SKILL.md` inside.
2. Add `name` and a specific `description` to the frontmatter. The agent decides when to use the skill based on the description.
3. Keep instructions short and actionable. Say what the skill must never do (destructive actions, fabricated results, skipped gates).
4. Add the skill to the table in this README.

## License

[MIT](LICENSE)
