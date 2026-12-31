#!/usr/bin/env python3
"""Tests for the user's decision replies and the gate that keeps agents from making them. Run: python3 hooks/test_decisions.py"""
import json
import os
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import task_gate  # noqa: E402

tp = task_gate.load()


class Decisions(unittest.TestCase):
    def test_replies(self):
        for text, want in {
            "approve": ("approve", ""), "Approve.": ("approve", ""), "approve my-task": ("approve", "my-task"), "duyệt": ("approve", ""),
            "accept": ("accept", ""), "chốt my-task": ("accept", "my-task"),
            "deny: rename the column": ("reject", "rename the column"), "Deny : too risky": ("reject", "too risky"), "deny": ("reject", ""),
            "reject: too risky": ("reject", "too risky"), "trả lại: đổi tên cột": ("reject", "đổi tên cột"),
            "cancel": ("cancel", ""), "hủy": ("cancel", ""), "skip antigravity": ("skip", ""), "bỏ qua antigravity": ("skip", ""),
        }.items():
            with self.subTest(text):
                self.assertEqual(tp.parse_decision(text), want)

    def test_ordinary_messages(self):
        for text in ("deny access to the bucket", "deny kubectl exec in the guard", "denying: x", "approve the plan and push it",
                     "please approve", "accept both formats", "skip the tests"):
            with self.subTest(text):
                self.assertIsNone(tp.parse_decision(text))

    def test_agents_may_not_decide(self):
        for verb in ("approve", "accept", "deny", "reject", "cancel", "skip"):
            for tool, args in (("Bash", {"command": f"~/.local/bin/taskplan {verb} my-task -m x"}), ("Bash", {"command": f"claude -p '{verb}: x'"}),
                               ("SendMessage", {"message": {"skip": "skip antigravity", "deny": "deny: x"}.get(verb, verb)})):
                with self.subTest(verb=verb, tool=tool, args=args):
                    r = subprocess.run([sys.executable, os.path.join(HERE, "task_gate.py"), "claude-code"], text=True, capture_output=True,
                                       input=json.dumps({"tool_name": tool, "tool_input": args, "cwd": HERE}))
                    self.assertEqual(r.returncode, 2, r.stderr)
                    self.assertIn("the user", r.stderr)


if __name__ == "__main__":
    unittest.main()
