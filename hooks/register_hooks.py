#!/usr/bin/env python3
"""Add the task gate to both agents' global hook config. Keeps other settings; backs up the file once."""
import json
import os
import shutil
import sys

DRY = "--dry-run" in sys.argv
GATE = "python3 ~/.claude/hooks/task_gate.py"
# Only for sessions started by Claude Code or taskplan. A crash must deny, because Antigravity ignores failed hooks.
READ_ONLY = ("[ -z \"$CLAUDECODE$AGY_READ_ONLY\" ] && echo '{}' || python3 ~/.claude/hooks/agy_guard.py"
             " || echo '{\"decision\": \"deny\", \"reason\": \"Read-only session: the guard failed. Skip this call.\"}'")


def edit(path, change):
    path = os.path.realpath(os.path.expanduser(path))
    data = {}
    if os.path.exists(path) and os.path.getsize(path):
        try:
            data = json.load(open(path))
        except ValueError:
            print(f"SKIP  {path} (not plain JSON, add the hook by hand)")
            return
    before = json.dumps(data)
    change(data)
    if json.dumps(data) == before:
        print(f"ok    {path}")
        return
    print(f"hook  {path}")
    if not DRY:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and not os.path.exists(path + ".before-taskgate"):
            shutil.copy2(path, path + ".before-taskgate")
        with open(path, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")


def claude(d):
    pre = d.setdefault("hooks", {}).setdefault("PreToolUse", [])
    matcher = "Edit|Write|NotebookEdit|Bash|CronCreate|ScheduleWakeup|SendMessage"
    for g in pre:
        if "task_gate.py" in json.dumps(g):
            g["matcher"] = matcher
    ups = d["hooks"].setdefault("UserPromptSubmit", [])
    if "user_decision.py" not in json.dumps(ups):
        ups.append({"hooks": [{"type": "command", "command": "python3 ~/.claude/hooks/user_decision.py", "timeout": 30}]})
    if "task_gate.py" not in json.dumps(pre):
        pre.append({"matcher": matcher,
                    "hooks": [{"type": "command", "command": GATE + " claude-code || exit 2", "timeout": 20}]})


def agy(d):
    d["task-gate"] = {"PreToolUse": [{"matcher": "write_file|edit_file|run_command", "hooks": [
        {"type": "command", "command": GATE + " antigravity", "timeout": 20}]}]}
    d["read-only-guard"] = {"PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": READ_ONLY, "timeout": 20}]}]}


edit("~/.claude/settings.json", claude)
edit("~/.gemini/config/hooks.json", agy)
