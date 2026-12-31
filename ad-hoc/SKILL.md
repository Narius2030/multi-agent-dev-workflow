---
name: ad-hoc
description: Small, clear, one-off requests, or any request tagged [ad-hoc]. Answers questions directly; Claude Code makes, self-reviews, and records small changes without Antigravity.
---

# Ad-hoc

**Read-only request** (explain, inspect, diagnose): answer directly. No task.

**Change request.** Claude Code does all of this in one go, without a plan, Antigravity, or commands for the user. `TP` is `~/.local/bin/taskplan`.

1. `TP new adhoc <slug> --title "<title>" --request "<what and why>"`. Use the dated slug it prints.
2. Make the smallest change that works (`../clean-code/SKILL.md`). Run the narrowest relevant check.
3. Read your own `git diff` once as a reviewer: correct, in scope, no secrets, no effect on data, retries, or schema. Fix what you find.
4. `TP done <slug> --result "<what changed, files>" --verify "<command and actual result; what the self-review found>"`. Tell the user in a few lines. Never claim a check that did not run.

**Promote it** when it needs more than about 5 files, a second repo, or a design choice, or touches a schema, data semantics, a schedule that other jobs depend on, infrastructure, or production. Stop editing, tell the user why, run `TP promote <slug> -m "<why, and what is already changed>"`, and follow `feature-develop`, where Antigravity plans and reviews.

Destructive, costly, or externally visible actions always need the user's explicit yes first.

**In Antigravity:** answer read-only requests. For a change, give the user an `[ad-hoc]` prompt to paste into Claude Code.
