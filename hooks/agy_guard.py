#!/usr/bin/env python3
"""Antigravity PreToolUse guard for sessions started by Claude Code: read-only, and never a prompt.

A known read is auto-approved, everything else is denied with a reason. A denied call does not end a
headless session: the agent reads the reason and goes on. register_hooks.py registers it so that it runs
only when CLAUDECODE or AGY_READ_ONLY is set; the user's own agy sessions keep their normal prompts.
Antigravity lets a call through when a hook crashes, so every error here must become a deny.
"""
import fnmatch
import glob
import itertools
import json
import os
import re
import sys
import tempfile
import time

HOME = os.path.expanduser("~")
LOG = os.path.expanduser(os.environ.get("AGY_GUARD_LOG", "~/.gemini/antigravity-cli/agy_guard.jsonl"))
# Readable besides the session's own workspace. Add more folders with AGY_READ_ROOTS=/path/a:/path/b.
ROOTS = [os.path.realpath(os.path.join(HOME, p)) for p in ("shared-repository", ".gemini/config/skills", ".gemini/antigravity-cli/builtin")]
ROOTS += [os.path.realpath(p) for p in (tempfile.gettempdir(), "/tmp", os.path.dirname(os.path.dirname(os.path.realpath(__file__))))]
ROOTS += [os.path.realpath(os.path.expanduser(p)) for p in os.environ.get("AGY_READ_ROOTS", "").split(":") if p]

# Refused by path, and left out of searches and patches.
SECRET_FILES = [".env", "*.env", ".envrc", ".env.local", ".env.*.local", ".env.prod*", ".env.stag*", ".env.dev*", "*.pem", "*.key", "*.p12",
                "*.pfx", "*.jks", "*.keystore", "*.kdbx", "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*", ".netrc", ".npmrc",
                ".pypirc", ".pgpass", ".git-credentials", ".htpasswd", "credentials", "*credentials*.json", "oauth_creds*",
                "client_secret*.json", "*service-account*.json", "*service_account*.json", "kubeconfig*", "*.kubeconfig", "*.tfstate",
                "*.tfstate.*", "*.tfvars", "secret.y*ml", "secrets.y*ml", "*-secret.y*ml", "*-secrets.y*ml", "secret*.json", ".*_history"]
# Refused by path only: the name alone is less certain.
MAYBE_SECRET = [".env.*", "secret.*", "secrets.*", "*.secret", "*.secrets", "credentials.*"]
SAFE_FILES = ["*.example", "*.sample", "*.template", "*.dist", "*.py", "*.js", "*.ts", "*.go", "*.java", "*.md", "*.tpl"]
SECRET_DIRS = {".ssh", ".aws", ".azure", ".gnupg", ".kube", ".docker", ".mcp-auth", ".password-store", "gcloud", "keychains", ".secrets"}

READ_CMDS = {"ls", "cat", "head", "tail", "wc", "nl", "cut", "tr", "uniq", "sort", "grep", "egrep", "fgrep", "rg", "jq", "yq", "diff",
             "cmp", "stat", "file", "tree", "du", "df", "pwd", "date", "echo", "printf", "true", "false", "basename", "dirname",
             "realpath", "readlink", "which", "column", "comm", "paste", "fold", "rev", "md5", "shasum", "uname", "whoami",
             "sw_vers", "uptime", "find", "sed"}
TEXT_ONLY = {"echo", "printf", "tr"}  # their arguments are never opened
GIT_READ = {"status", "log", "diff", "show", "blame", "grep", "ls-files", "ls-tree", "rev-parse", "rev-list", "merge-base", "shortlog",
            "describe", "name-rev", "count-objects", "for-each-ref", "show-ref", "cat-file", "branch", "tag", "remote", "stash",
            "reflog", "worktree"}
KUBE_READ = {"get", "describe", "logs", "top", "events", "explain", "version", "api-resources", "api-versions"}
KUBE_READ_SUB = {("config", "current-context"), ("config", "get-contexts"), ("rollout", "history"), ("auth", "can-i")}
KUBE_VALUE = {"-n", "--namespace", "--context", "--cluster", "--request-timeout"}
MCP_READ = {"get", "list", "search", "read", "fetch", "find"}
MCP_WRITE = {"create", "update", "delete", "send", "write", "add", "edit", "remove", "post", "reply", "move", "copy", "rename", "upload",
             "set", "modify", "transition", "destructive", "run", "trigger", "clear", "restart", "share", "publish", "secret", "token"}


class Deny(Exception):
    pass


# ---------- paths ----------

def secret(path):
    low = path.lower()
    parts = [p for p in low.split("/") if p]
    if any(p in SECRET_DIRS for p in parts) or low.endswith("/.git/config"):
        return True
    name = parts[-1] if parts else ""
    if any(fnmatch.fnmatchcase(name, p) for p in SAFE_FILES) or "templates" in parts[:-1]:
        return False
    return any(fnmatch.fnmatchcase(name, p) for p in SECRET_FILES + MAYBE_SECRET)


def check_path(raw, cwd, roots):
    full = os.path.normpath(os.path.join(cwd, os.path.expanduser(raw)))
    real = os.path.realpath(full)
    if secret(full) or secret(real):
        raise Deny(f"{raw} may hold secrets")
    if real != "/dev/null" and not any(real == r or real.startswith(r.rstrip("/") + "/") for r in roots):
        raise Deny(f"{raw} is outside the project folders")


def check_arg(arg, cwd, roots):
    """Any argument may name a file: check it whole, after '=' or ':', and glued to a short option."""
    in_rev = arg.split(":", 1)[1] if ":" in arg else ""  # REV:PATH does not need to exist on disk
    if in_rev and secret(in_rev):
        raise Deny(f"{arg} may hold secrets")
    forms = {arg, in_rev, *arg.split("=", 1)[1:]}
    if arg.startswith("-"):
        forms.discard(arg)
        forms |= {arg[i:] for i in (arg.find("/"), arg.find("~")) if i > 0}
        if not arg.startswith("--"):
            forms.add(arg[2:])
    for f in forms:
        if "/" in f and secret(f):
            raise Deny(f"{arg} may hold secrets")
        if f and "\0" not in f and len(f) < 1000 and os.path.lexists(os.path.join(cwd, os.path.expanduser(f))):
            check_path(f, cwd, roots)


# ---------- shell ----------

class Word(str):
    globbed = False
    end = 0  # offset just after the word in the command


VARIABLE = re.compile(r"\$[\w({\[@*#?!$'\"-]")
HARMLESS_REDIRECT = re.compile(r"(?:[12]|&)?>{1,2}\s*/dev/null(?=[\s;|&]|$)|[12]?>&[12](?=[\s;|&]|$)")


def scan(cmd):
    """Split into [(words, operator after them)], refusing every construct that is not plain words."""
    out, words, buf, globbed, i, n = [], [], None, False, 0, len(cmd)

    def flush():
        nonlocal buf, globbed
        if buf is not None:
            w = Word(buf)
            w.globbed, w.end = globbed, i
            words.append(w)
        buf, globbed = None, False

    def op(name):
        nonlocal words
        out.append((words, name))
        words = []

    while i < n:
        c = cmd[i]
        m = HARMLESS_REDIRECT.match(cmd, i)
        if m and (buf is None or c in ">&"):
            flush()
            i = m.end()
            continue
        if c in " \t":
            flush()
        elif c in ";\n":
            flush()
            op(";")
        elif c in "&|":
            flush()
            two = cmd[i:i + 2]
            if two in ("&&", "||"):
                op(two)
                i += 1
            elif c == "|" and two != "|&":
                op("|")
            else:
                raise Deny("background jobs and |& are not allowed")
        elif c in "<>":
            raise Deny("redirects are not allowed, except to /dev/null")
        elif c in "()`":
            raise Deny("subshells and command substitution are not allowed")
        elif c == "#" and buf is None:
            raise Deny("comments are not allowed")
        else:
            buf = buf or ""
            if c == "'":
                j = cmd.find("'", i + 1)
                if j < 0:
                    raise Deny("unclosed quote")
                buf += cmd[i + 1:j]
                i = j
            elif c == '"':
                i += 1
                while i < n and cmd[i] != '"':
                    if cmd[i] == "\\" and cmd[i + 1:i + 2] in ("\\", '"', "$", "`"):
                        i += 1
                    elif cmd[i] == "`" or VARIABLE.match(cmd, i) and cmd[i + 1] not in "'\"":
                        raise Deny("shell variables and substitution are not allowed; use single quotes or the literal value")
                    buf += cmd[i]
                    i += 1
                if i >= n:
                    raise Deny("unclosed quote")
            elif c == "\\":
                i += 1
                if i >= n:
                    raise Deny("trailing backslash")
                buf += cmd[i] if cmd[i] != "\n" else ""
            elif VARIABLE.match(cmd, i):
                raise Deny("shell variables and substitution are not allowed; write the literal value")
            elif c == "{" and re.match(r"\{[^}\s]*(,|\.\.)", cmd[i:]):
                raise Deny("brace expansion is not allowed; list the paths")
            else:
                globbed = globbed or c in "*?["
                buf += c
        i += 1
    flush()
    op("")
    return [s for s in out if s[0] or s[1] in ("|", "&&", "||")]


def has(args, *names, short=""):
    """First option that is one of these. Long ones may be abbreviated, short ones may be in a cluster."""
    for a in args:
        opt = a.split("=", 1)[0]
        if a.startswith("--"):
            if len(opt) > 2 and any(name.startswith(opt) for name in names):
                return a
        elif a.startswith("-") and set(opt[1:]) & set(short):
            return a
    return None


def refuse(cmd, found):
    if found:
        raise Deny(f"{cmd} {found} is not a finite read-only form")


def after_filters(words, *names):
    """Offset after the last file filter, because the last matching filter wins; else after the command name."""
    at = 0
    for k, w in enumerate(words[1:], 1):
        if w.startswith(names):
            at = k if "=" in w or w.startswith("-g") and len(w) > 2 else min(k + 1, len(words) - 1)
    return words[at].end


def check_git(words, cwd):
    """Return the folder git runs in and the text to insert, if any."""
    args = words[1:]
    while args and args[0].startswith("-"):
        if args[0] == "-C" and len(args) > 1:
            cwd, args = os.path.join(cwd, os.path.expanduser(args[1])), args[2:]
        elif args[0] in ("--no-pager", "-P"):
            args = args[1:]
        else:
            raise Deny(f"git {args[0]} is not allowed")
    verb, rest = (args[0], args[1:]) if args else ("", [])
    if verb not in GIT_READ:
        raise Deny(f"git {verb} is not a read-only git command")
    refuse("git", has(rest, "--output", "--ext-diff", "--textconv", "--filters", "--open-files-in-pager", "--no-index", "--untracked"))
    plain = [a for a in rest if not a.startswith("-")]
    flags = {a.split("=", 1)[0] for a in rest if a.startswith("-")}
    lists = {"-l", "--list", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at"}
    if verb == "grep":
        refuse("git grep", next((a for a in rest if a.startswith("-O")), None))
    elif verb == "branch":
        ok = lists | {"-a", "-r", "-v", "-vv", "-av", "-avv", "-rv", "--all", "--remotes", "--show-current", "--sort", "--format", "--verbose"}
        if flags - ok or plain and not flags & lists:
            raise Deny("only listing forms of git branch are allowed")
    elif verb == "tag":
        if {f for f in flags if not re.fullmatch(r"-n\d*", f)} - lists - {"--sort", "--format"} or plain and not flags & lists:
            raise Deny("only listing forms of git tag are allowed")
    elif verb == "remote" and rest:
        raise Deny("git remote may only list names, because remote URLs can hold tokens")
    elif verb == "cat-file" and rest[:1] not in (["-t"], ["-s"], ["-e"]):
        raise Deny("use git show REV:PATH instead of git cat-file")
    elif verb in ("stash", "worktree") and rest[:1] != ["list"]:
        raise Deny(f"only git {verb} list is allowed")
    elif verb == "reflog" and plain and plain[0] != "show":
        raise Deny("only git reflog show is allowed")
    # Keep tracked secret files out of patches and searches.
    if verb == "log":
        patch = any(re.fullmatch(r"-[a-zA-Z]*[puU]\d*|--patch.*|--cc|--unified.*", a) for a in rest)
    elif verb == "show":  # REV:PATH prints one file, which check_arg checks
        patch = not plain or not all(":" in a and not a.startswith(":") for a in plain)
    else:
        patch = verb in ("diff", "grep")
    if not patch:
        return cwd, None
    has_paths = "--" in rest or any(os.path.lexists(os.path.join(cwd, a)) or a.startswith(":") for a in plain)
    return cwd, ("" if has_paths else " --") + "".join(f" ':(top,exclude,glob,icase)**/{p}'" for p in SECRET_FILES)


def check_kubectl(args):
    args, verb, rest = list(args), None, []
    while args:
        a = args.pop(0)
        if a in KUBE_VALUE and args:
            args.pop(0)
        elif verb is None and not a.startswith("-"):
            verb = a
        else:
            rest.append(a)
    if verb not in KUBE_READ and (verb, *map(str, rest[:1])) not in KUBE_READ_SUB:
        raise Deny(f"kubectl {verb or ''} is not a read-only kubectl command")
    for a in rest:
        if a.startswith(("--raw", "--token", "--as", "--kubeconfig", "--server", "--user", "--watch", "--follow", "-s")):
            raise Deny(f"kubectl {a} is not allowed")
        if verb != "logs" and "secret" in a.lower():
            raise Deny("reading Kubernetes secrets is not allowed")
        if a.startswith("-") and not a.startswith("--"):
            for ch in a[1:]:
                if ch in "nolLc":  # the rest of the word is this option's value
                    break
                if ch == "w" or ch == "f" and verb == "logs":
                    raise Deny("kubectl may not watch or follow, because that never ends; use --tail or --since")
    if any(re.search(r"(^|,)(cm|configmaps?)([./,]|$)", a.lower()) for a in rest):
        if verb == "describe" or has(rest, "--output", "--template", short="o"):
            raise Deny("ConfigMap contents may hold credentials; only list their names")


def check_simple(name, words):
    """Check one plain command. Return (offset, text to insert there) or None."""
    args = words[1:]
    plain = [a for a in args if not a.startswith("-")]
    if name in ("grep", "egrep", "fgrep"):
        refuse(name, has(args, "--decompress"))
        if has(args, "--recursive", "--dereference-recursive", "--directories", short="rRd"):
            text = "".join(f" --exclude='{p}'" for p in SECRET_FILES) + "".join(f" --exclude-dir='{d}'" for d in sorted(SECRET_DIRS | {".git"}))
            return after_filters(words, "--include", "--exclude"), text
    elif name == "rg":
        refuse(name, has(args, "--pre", "--hostname-bin", "--hidden", "--no-ignore", "--unrestricted", "--follow", short="uL."))
        return after_filters(words, "-g", "--glob", "--iglob"), "".join(f" --iglob='!{p}'" for p in SECRET_FILES)
    elif name == "tail":
        refuse(name, has(args, "--follow", "--retry", short="fF"))
    elif name == "sort":
        refuse(name, has(args, "--output", "--compress-program", "--files0-from", "--temporary-directory", short="oT"))
    elif name == "uniq" and len(plain) > 1:
        raise Deny("uniq with a second file writes to it")
    elif name == "tree":
        refuse(name, has(args, "--output", short="oR"))
    elif name == "file":
        refuse(name, has(args, "--compile", "--files-from", short="Cf"))
    elif name == "diff":
        refuse(name, has(args, "--recursive", short="r"))
    elif name == "date" and any(not a.startswith("+") and a != "-u" for a in args):
        raise Deny("date may only print the time")
    elif name == "jq" and any(re.search(r"(?<![.\w\"])env\b|\$ENV|\b(import|include)\b", a) for a in args):
        raise Deny("jq may not read the environment or other modules")
    elif name == "yq":
        refuse(name, has(args, "--inplace", "--split-exp", "--split-exp-file"))
        refuse(name, next((a for a in args if re.match(r"-s|-[a-zA-Z]{0,2}i$", a)), None))
        if any(re.search(r"\b(str)?env\s*\(|envsubst|\bload\w*\s*\(|\bsystem\s*\(", a) for a in args):
            raise Deny("this yq expression can read the environment or other files")
    elif name == "find":
        refuse(name, next((a for a in args if re.fullmatch(r"-(delete|exec|execdir|ok|okdir|fprint0?|fprintf|fls|files0-from)", a)), None))
    elif name == "sed":
        one = r"\s*(\d+|\$)(\s*,\s*(\d+|\$))?\s*p\s*"
        if args[:1] != ["-n"] or len(args) < 2 or not re.fullmatch(f"{one}(;{one})*;?\\s*", args[1]) or any(a.startswith("-") for a in args[2:]):
            raise Deny("sed may only print line ranges, as in: sed -n '10,20p' FILE")
    return None


def check_command(cmd, cwd, roots):
    """Return the command to run: the same one, with secret files left out of searches and patches."""
    segments, edits = scan(cmd), []
    if not segments:
        raise Deny("empty command")
    for k, (words, after) in enumerate(segments):
        if not words:
            raise Deny("incomplete command")
        name, args, here = str(words[0]), words[1:], cwd
        if name.startswith(("/bin/", "/usr/bin/", "/opt/homebrew/bin/")):
            name = os.path.basename(name)
        if words[0].globbed:
            raise Deny("the command name must be literal")
        if name == "cd":
            if len(args) != 1 or args[0].globbed or args[0].startswith("-") or after in ("|", "||") or k and segments[k - 1][1] == "|":
                raise Deny("cd needs one literal folder and may not be in a pipe")
            check_path(args[0], cwd, roots)
            cwd = os.path.join(cwd, os.path.expanduser(args[0]))
            if not os.path.isdir(cwd):
                raise Deny(f"{args[0]} is not a folder")
            continue
        if name == "git":
            here, text = check_git(words, cwd)
            check_path(here, cwd, roots)
            if text:
                edits.append((words[-1].end, text))
        elif name == "kubectl":
            check_kubectl(args)
            if not any(a.startswith("--request-timeout") for a in args):  # an unreachable cluster must fail fast
                edits.append((words[0].end, " --request-timeout=20s"))
        elif name == "helm":
            if args[:1] not in (["list"], ["ls"], ["history"], ["version"]):
                raise Deny("only helm list, history and version are allowed")
        elif name in READ_CMDS:
            edit = check_simple(name, words)
            if edit:
                edits.append(edit)
        else:
            raise Deny(f"command {name} is not on the read-only list")
        if name in TEXT_ONLY:
            continue
        for a in args:
            if name in ("cut", "sort", "column") and a in ("/", "-d/", "-t/", "-s/"):
                continue  # a separator, not a path
            for folder in {cwd, here}:
                check_arg(a, folder, roots)
            if a.globbed and name not in ("find", "git", "kubectl", "helm"):
                if "**" in a:
                    raise Deny("** is not allowed; use find or git ls-files")
                hits = list(itertools.islice(glob.iglob(os.path.join(cwd, os.path.expanduser(a))), 3001))
                if len(hits) > 3000:
                    raise Deny("this wildcard matches too many files")
                for h in hits:
                    check_path(h, cwd, roots)
    for pos, text in sorted(edits, reverse=True):
        cmd = cmd[:pos] + text + cmd[pos:]
    return cmd


# ---------- tools ----------

def check_tool(data):
    call = data["toolCall"]
    tool, a = call["name"], call.get("args") or {}
    cwd = data.get("cwd") or (data.get("workspacePaths") or [""])[0]
    if not os.path.isabs(cwd):
        raise Deny("the working folder is unknown")
    own = os.path.realpath(os.path.expanduser(data.get("artifactDirectoryPath") or "/nonexistent"))
    roots = ROOTS + [own] + [r for r in map(os.path.realpath, data.get("workspacePaths") or []) if r not in ("/", os.path.realpath(HOME))]
    if tool == "read_file":
        check_path(a["Path"], cwd, roots)
        return {"decision": "auto_approve"}
    if tool == "run_command":
        if a.get("IsDaemon"):
            raise Deny("background commands are not allowed")
        new = check_command(a["CommandLine"], cwd, roots)
        return {"decision": "auto_approve", **({"overwrite": {"CommandLine": new}} if new != a["CommandLine"] else {})}
    if tool in ("write_file", "edit_file"):
        if os.path.realpath(os.path.join(cwd, os.path.expanduser(a["Path"]))).startswith(own + "/"):
            return {}  # the agent's own notes, under the normal rules
        raise Deny("this session may not write files; put the text in your answer")
    if tool in ("finish", "update_steps") or tool == "manage_task" and a.get("Action") in ("list", "status", "kill"):
        return {}
    if tool == "call_mcp_tool" or tool.startswith("mcp_"):
        op = str(a.get("ToolName") if tool == "call_mcp_tool" else tool)
        words = set(re.split(r"[^a-z]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", op).lower()))
        if words & MCP_READ and not words & MCP_WRITE:
            return {"decision": "auto_approve"}
        raise Deny(f"MCP tool {op} is not clearly read-only")
    if tool in ("ask_permission", "ask_question"):
        raise Deny("nobody can answer in this session; state the open question in your answer")
    raise Deny(f"tool {tool} is not allowed")


def main():
    data = {}
    try:
        data = json.load(sys.stdin)
        out = check_tool(data)
    except Deny as e:
        out = {"decision": "deny", "reason": f"Read-only session: {e}. Do not ask for permission or try to get around this. "
                                             "Use an allowed read, or skip it and say what you could not check."}
    except BaseException as e:
        out = {"decision": "deny", "reason": f"Read-only session: the guard could not check this call ({type(e).__name__}). Skip it."}
    try:
        if out.get("decision") == "deny":
            call = data.get("toolCall") or {}
            args = call.get("args") or {}
            with os.fdopen(os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a") as f:
                f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S%z"), "tool": call.get("name"), "reason": out["reason"][:300],
                                    "what": str(args.get("CommandLine") or args.get("Path") or args.get("ToolName") or "")[:500],
                                    "conversation": data.get("conversationId")}, ensure_ascii=False) + "\n")
    except Exception:
        pass  # logging must not change the decision
    print(json.dumps(out))


if __name__ == "__main__":
    main()
