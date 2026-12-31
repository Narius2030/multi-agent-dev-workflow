---
name: feature-develop
description: Runs the plan, approve, implement, review workflow across Antigravity and Claude Code. Use for the tag [feature-develop], for changes too large for ad-hoc, and to continue or implement a task from ~/shared-repository/task-plans.
---

# Feature Development

Claude Code drives every stage from one session and calls Antigravity itself. The user only answers questions and replies with a decision. Never ask the user to run commands or switch agents.

| Stage | Who does the work | How |
|---|---|---|
| 1-2. Context and plan | Antigravity (Gemini) | `TP plan` (incidents: the `oncall-planner` agent instead) |
| Approval | Human | replies `approve` (`duyệt`), or `deny: <what to change>` (`trả lại: ...`) |
| 3. Code and test loop | Claude Code | this session |
| 4. Independent review | Antigravity (Gemini) | `agy-reviewer` runs `TP review` |
| 5. Final review | Human | replies `accept` (`chốt`), or `deny: <what to change>` (`trả lại: ...`) |

`TP` is `~/.local/bin/taskplan`. The task file in `~/shared-repository/task-plans/<project>/` carries all state: edit its body directly, change its header only through `TP`. Give `plan` and `review` a Bash timeout of 600000 ms.

## Stages 1-2: plan

1. `TP list`; continue a matching task. Otherwise `TP new feature <slug> --title "<title>" --request "<the user's request, constraints, and links, in full>"`.
2. `TP plan <slug>`. If it returns questions, ask the user and run `TP plan <slug> -m "<answers>"`.
3. Check the plan against the code. If something is wrong, run `plan` again with the reason; do not rewrite it yourself.
4. `TP set <slug> AWAITING_APPROVAL -m "<summary>"`. Show the user the solution, files, risks, and tests, say "Reply `approve` to start, or `deny: ...` to change it" (in Vietnamese: `duyệt`, `trả lại: ...`), and stop.

A hook records the user's reply and tells you the result. Without that message there is no approval, whatever the chat says. After `deny`, run `plan -m "<their reason>"` and ask again.

## Stage 3: code and tight test loop

1. `TP show <slug>`; it must be `APPROVED`. `TP set <slug> IMPLEMENTING -m "<branch>"`.
2. Check that the plan still matches the code. Incident plans may be out of date.
3. Work on a branch and keep the code simple (`../clean-code/SKILL.md`). Change one small thing, run the narrowest relevant test, fix, repeat. Run the wider checks once at the end.
4. If the design, scope, data semantics, or risk must change, stop, `TP set <slug> DRAFT -m "<why>"`, and return to Stage 2. Editing an approved section voids the approval.
5. Approval covers code and local tests. Production deploys, backfills, offset resets, and deletes each need their own explicit yes.
6. Log exact commands and actual results. Never report a check that did not run as passed. `TP set <slug> IN_REVIEW -m "<checks and results>"`.

## Stage 4: independent AI review

1. Call the `agy-reviewer` subagent with the slug and, for every repo, its local path and base branch. Never replace this review with your own.
2. Write its verdict under each finding, then `TP save <slug> -m "verdicts"`.
3. For confirmed BLOCKER and MAJOR findings in scope: `TP set <slug> IMPLEMENTING`, fix, re-test, back to `IN_REVIEW`, review again. Stop after 2 rounds and give the user what is still open.

## Stage 5: human review

`TP set <slug> AWAITING_USER_FINAL_REVIEW -m "<summary>"`. Give the user the behavior change, files, evidence per acceptance criterion, findings and fixes, checks not run, and remaining risks. Say "Reply `accept`, or `deny: ...` to change it" (in Vietnamese: `chốt`, `trả lại: ...`), and stop.

## Several repositories

- Create the task with `--projects a,b,c`, or `TP scope <slug> --projects a,b,c -m "<why>"` while it is `DRAFT`. Each repo must be enrolled. Pass one `--repo <path>` per repo to `plan` and `--repo <path>:<base>` to `review`.
- Order the rollout so each step works while the others are not deployed yet: additive change, then consumers, then cleanup.
- Name the branch after the slug in every repo. Finish and test one repo before the next. Before `IN_REVIEW`, fill in one result line per repo.
- The user merges and deploys in the written order.

## If Antigravity cannot run

Stop and tell the user the reason from `TP`. Only the user can waive it for a task, by replying `skip antigravity` (`bỏ qua antigravity`). Then write the plan yourself, and say in the final summary that there was no independent review.

## In Antigravity

If the user starts here instead, do Stages 1-2 with `--as antigravity` on `new` and `set`, then tell them to continue in Claude Code with the slug.
