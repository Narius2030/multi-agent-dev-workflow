#!/usr/bin/env python3
"""PreToolUse gate for both agents: no project edit or commit without an active shared task.

Usage: task_gate.py claude-code | antigravity
Applies to git projects enrolled with `taskplan init`. Others are left alone.
Claude Code blocks on exit 2; Antigravity reads a JSON decision on exit 0.
"""
import importlib.machinery
import importlib.util
import json
import os
import re
import sys
import unicodedata

AGENT = sys.argv[1] if len(sys.argv) > 1 else "claude-code"
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def deny(why):
    if AGENT == "antigravity":
        print(json.dumps({"decision": "deny", "reason": why}))
        sys.exit(0)
    print(why, file=sys.stderr)
    sys.exit(2)


def load():
    loader = importlib.machinery.SourceFileLoader("taskplan", os.path.join(HERE, "bin", "taskplan"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("taskplan", loader))
    loader.exec_module(mod)
    return mod


def require_task(tp, where, statuses):
    proj = tp.project_of(where)
    if not proj or not tp.enrolled(proj):
        return
    if AGENT == "antigravity":
        deny(f"Blocked by task gate: Antigravity plans and reviews; it does not change code in {proj}. Write the plan with "
             "`~/.local/bin/taskplan new feature <slug> --title ... --as antigravity`, or tell the user to give this to Claude Code.")
    stale = []
    for path in tp.tasks():
        text = tp.read(path)
        h = tp.header(text)
        if proj not in tp.projects(h):
            continue
        if h.get("status") in statuses and h.get("next") == AGENT:
            bad = tp.problems(text)
            if not bad:
                return
            stale.append(f"{h['slug']}: {bad[0]}")
    deny(f"Blocked by task gate: {proj} has no active task for {AGENT}. "
         + ("; ".join(stale) + ". " if stale else "")
         + "Follow the ad-hoc skill for a small change or feature-develop for anything larger. For an approved plan: "
           " `taskplan set <slug> IMPLEMENTING -m ...`. If an approved task should cover this repo "
           "too, set it to DRAFT, run `taskplan scope`, and ask for approval again. Do not work around this.")


def main():
    d = json.load(sys.stdin)
    if AGENT == "antigravity":
        call = d["toolCall"]
        tool, a = call["name"], call.get("args") or {}
        path, cmd = a.get("Path"), a.get("CommandLine")
        old, new = a.get("Target") or "", a.get("Replacement") or a.get("Content") or ""
        cwd = d.get("cwd") or (d.get("workspacePaths") or [os.getcwd()])[0]
        edit, shell, whole = tool in ("write_file", "edit_file"), tool == "run_command", tool == "write_file"
    else:
        tool, a = d["tool_name"], d.get("tool_input") or {}
        path, cmd = a.get("file_path") or a.get("notebook_path"), a.get("command")
        old, new = a.get("old_string") or "", a.get("new_string") or a.get("content") or ""
        cwd = d.get("cwd") or os.getcwd()
        edit, shell, whole = tool in ("Edit", "Write", "NotebookEdit"), tool == "Bash", tool == "Write"
    if not edit and not shell:
        # Messages Claude can send to a session, itself included, must not look like the user's decision.
        if tool in ("CronCreate", "ScheduleWakeup", "SendMessage"):
            tp = load()
            if any(isinstance(v, str) and tp.parse_decision(v) for v in a.values()):
                deny("Blocked by task gate: only the user makes this decision.")
        return
    tp = load()
    if edit:
        full = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
        if full.startswith(tp.PLANS + os.sep):
            if not os.path.exists(full):
                deny("Blocked by task gate: create tasks with `~/.local/bin/taskplan new`.")
            if whole:
                m = re.match(r"---\n.*?\n---\n", new, re.S)
                changed = not m or tp.header(new) != tp.header(tp.read(full))
            else:
                changed = re.search(r"^(type|projects?|slug|status|next|approved_by|approved_hash|ai_\w+):", old + "\n" + new, re.M)
            if changed:
                deny("Blocked by task gate: change the task header with `~/.local/bin/taskplan set`, not by hand.")
            return
        return require_task(tp, os.path.dirname(full), {"IMPLEMENTING"})
    if re.search(r"taskplan['\"]?\s+(--?\S+\s+(\S+\s+)?)*(approve|accept|reject|deny|cancel|skip)\b", cmd):
        deny("Blocked by task gate: only the user decides, by replying in chat or in their own terminal.")
    if "user_decision" in cmd or re.search(r"\bclaude\b.*(duyệt|chốt|trả lại|h[ủu][yỷ]|bỏ qua|approve|accept|reject|deny|cancel|skip)",
                                           unicodedata.normalize("NFC", cmd), re.I | re.S) and re.search(r"(^|[;&|\s])claude\s", cmd):
        deny("Blocked by task gate: only the user makes this decision.")
    if re.search(r"\bgit\b[^;&|\n]*\b(commit|push)\b", cmd):
        if "shared-repository" in cmd or tp.project_of(cwd) == os.path.basename(tp.REPO):
            deny("Blocked by task gate: share tasks with `~/.local/bin/taskplan save`, not git.")
        if re.search(r"\bgit\b[^;&|\n]*\bcommit\b", cmd):
            require_task(tp, cwd, {"IMPLEMENTING", "IN_REVIEW"})


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as e:
        deny(f"Blocked by task gate: internal error ({type(e).__name__}: {e}). Tell the user.")
