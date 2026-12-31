#!/usr/bin/env python3
"""PreToolUse guard for the oncall-planner agent: read anything, write only task plans.

Exit 0 allows the call, exit 2 blocks it. Anything not recognized is blocked.
"""
import json
import os
import re
import shlex
import sys

REPO = os.path.realpath(os.path.expanduser("~/shared-repository"))
PLANS = os.path.join(REPO, "task-plans")

READ_TOOLS = {"Read", "Grep", "Glob", "LS", "ToolSearch", "Skill", "WebFetch", "WebSearch",
              "AskUserQuestion", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "TodoWrite"}
READ_CMDS = {"ls", "cat", "head", "tail", "grep", "wc", "jq", "pwd", "date", "cut", "tr", "stat"}
KUBECTL = {"get", "describe", "logs", "top", "events", "explain", "version"}
GIT_READ = {"log", "diff", "show", "status", "blame", "ls-files", "rev-parse"}
MCP_READ = {"get", "list", "search", "read", "fetch", "find"}
MCP_WRITE = {"create", "update", "delete", "send", "write", "add", "edit", "remove", "post", "reply",
             "move", "copy", "rename", "upload", "forward", "respond", "set", "modify", "transition",
             "trash", "destructive", "run", "trigger", "clear", "restart", "share", "publish"}
OPEN_STATUS = {"DRAFT", "AWAITING_APPROVAL"}
TASKPLAN = os.path.expanduser("~/.local/bin/taskplan")


def block(why):
    print(f"Blocked by oncall guard: {why}. Propose it in the task plan instead.", file=sys.stderr)
    sys.exit(2)


def in_plans(path, cwd):
    full = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
    return full.startswith(PLANS + os.sep)


def check_git(args):
    if args[:1] == ["-C"] and len(args) > 2:
        args = args[2:]
    if not args:
        block("git without a subcommand")
    verb, rest = args[0], args[1:]
    if verb in GIT_READ:
        if any(a.startswith(("--output", "--ext-diff", "--textconv")) for a in rest):
            block("this git option")
        return
    block(f"git {verb}")


def check_taskplan(args):
    verb = args[0] if args else ""
    if verb in ("list", "show", "check", "save", "scope") or verb == "new" and args[1:2] == ["incident"]:
        return
    if verb == "set" and len(args) > 2 and args[2] in OPEN_STATUS:
        return
    block(f"taskplan {' '.join(args[:3])}")


def check_bash(cmd):
    if re.search(r"[`\n\r]|\$[\w({'\"]", cmd):
        block("command substitution, variables, or several lines")
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    parts = [[]]
    for tok in lex:
        if tok == "|":
            parts.append([])
        elif tok and set(tok) <= set("();<>|&"):
            block(f"shell operator {tok}")
        else:
            parts[-1].append(tok)
    for p in parts:
        if not p:
            block("an empty command")
        name, args = p[0], p[1:]
        if name == "git":
            check_git(args)
        elif os.path.expanduser(name) == TASKPLAN:
            check_taskplan(args)
        elif name == "kubectl":
            if not args or args[0] not in KUBECTL:
                block("kubectl " + (args[0] if args else ""))
            if any("secret" in a.lower() for a in args):
                block("reading Kubernetes secrets")
        elif name == "date" and any(not a.startswith("+") for a in args):
            block("date with options")
        elif name not in READ_CMDS:
            block(f"command {name}")


def main():
    data = json.load(sys.stdin)
    tool, args = data["tool_name"], data.get("tool_input") or {}
    cwd = data.get("cwd") or os.getcwd()
    if tool in READ_TOOLS:
        return
    if tool == "Bash":
        return check_bash(args["command"])
    if tool in ("Write", "Edit"):
        if not in_plans(args["file_path"], cwd):
            block("writing outside ~/shared-repository/task-plans")
        text = args.get("content") or args.get("new_string") or ""
        for s in re.findall(r"^\s*status:\s*([A-Z_]+)", text, re.M):
            if s not in OPEN_STATUS:
                block(f"setting status {s}, which needs the user")
        if re.search(r"^\s*approved_by:[ \t]*[^\s#]", text, re.M):
            block("filling in approved_by, which needs the user")
        return
    if tool.startswith("mcp__"):
        op = re.sub(r"([a-z])([A-Z])", r"\1_\2", tool.split("__")[-1])
        words = set(re.split(r"[_\-]+", op.lower()))
        if words & MCP_READ and not words & MCP_WRITE:
            return
    block(f"tool {tool}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        block(f"unreadable call ({type(e).__name__})")
