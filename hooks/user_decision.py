#!/usr/bin/env python3
"""UserPromptSubmit hook: apply the user's typed decision, such as "approve" or "duyệt", to a shared task.

Acts only when the whole message is a decision. Claude sees the result as context and continues.
"""
import contextlib
import io
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))


def main():
    d = json.load(sys.stdin)
    prompt = d.get("prompt") or ""
    if len(prompt) > 600:
        return
    sys.argv = ["task_gate.py", "claude-code"]
    import task_gate
    tp = task_gate.load()
    got = tp.parse_decision(prompt)
    if not got:
        return
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            tp.decide(*got, d.get("cwd") or os.getcwd())
        head = "The user's decision was recorded"
        tail = "Name the task in your reply and continue with its next stage."
    except SystemExit:
        head, tail = "The user's decision was NOT recorded", "Tell the user why. Do not act as if it was."
    print(f"{head} ({got[0]}). {out.getvalue().strip()}\n{tail}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"The task decision hook failed ({type(e).__name__}: {e}). No decision was recorded; tell the user.")
