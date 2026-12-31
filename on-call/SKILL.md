---
name: on-call
description: Triage an issue from a daily summary, weekly summary, monitor report, or alert, or any request tagged [on-call]. Claude Code only. Proposes a solution; implements nothing until the user approves.
---

# On-call

1. Call the `oncall-planner` agent. It cannot see this chat, so pass the full report text or its link, the project names and local paths, and anything the user said about it. Do not investigate or fix it yourself.
2. Show the user its answer: the issue, likely cause and confidence, proposed fix, risk, and slug. Say "Reply `approve` to implement, `deny: ...` to change it, or `cancel`" (in Vietnamese: `duyệt`, `trả lại: ...`, `hủy`), and stop.
3. After `deny`, call `oncall-planner` again with the slug and the reason.
4. After the hook reports `APPROVED`, continue with `feature-develop` from Stage 3.
