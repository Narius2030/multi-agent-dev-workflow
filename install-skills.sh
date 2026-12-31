#!/usr/bin/env bash
# Link one skills repo into Antigravity and Claude Code (macOS bash 3.2 compatible).
#   ./install-skills.sh            install
#   ./install-skills.sh --dry-run  show what would change
# Existing real files and folders are never overwritten; they are reported as SKIP.
set -euo pipefail

REPO="$(cd "$(dirname "$0")" && pwd)"
AGY_SKILLS="$HOME/.gemini/config/skills"
CC_SKILLS="$HOME/.claude/skills"
CC_AGENTS="$HOME/.claude/agents"

# Folders not linked into Claude Code. A personal skill named "code-review"
# would replace Claude Code's bundled /code-review.
CLAUDE_SKIP="${CLAUDE_SKIP:-code-review}"
# Folders not linked into Antigravity. on-call needs a Claude Code subagent.
AGY_SKIP="${AGY_SKIP:-on-call}"

DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1

link() { # link <source> <destination>
  if [ -L "$2" ] && [ "$(readlink "$2")" = "$1" ]; then echo "ok    $2"; return; fi
  if [ -e "$2" ] && [ ! -L "$2" ]; then echo "SKIP  $2 (real file or folder, merge by hand)"; return; fi
  echo "link  $2 -> $1"
  if [ "$DRY" = 0 ]; then mkdir -p "$(dirname "$2")"; ln -sfn "$1" "$2"; fi
}

for f in "$REPO"/*/SKILL.md; do
  [ -e "$f" ] || continue
  dir="$(dirname "$f")"; name="$(basename "$dir")"
  case " $AGY_SKIP " in
    *" $name "*) echo "skip  $name (not linked into Antigravity)" ;;
    *) link "$dir" "$AGY_SKILLS/$name" ;;
  esac
  case " $CLAUDE_SKIP " in
    *" $name "*) echo "skip  $name (not linked into Claude Code)" ;;
    *) link "$dir" "$CC_SKILLS/$name" ;;
  esac
done

# Shared global rules: one AGENTS.md for both agents.
if [ -f "$REPO/AGENTS.md" ]; then
  link "$REPO/AGENTS.md" "$HOME/.gemini/AGENTS.md"
  link "$REPO/AGENTS.md" "$HOME/.claude/CLAUDE.md"
fi

# Antigravity loads every global rules file it finds, so older ones can contradict AGENTS.md.
for f in "$HOME/.gemini/GEMINI.md" "$HOME/.gemini/config/AGENTS.md" "$HOME/.gemini/config/GEMINI.md"; do
  if [ -e "$f" ]; then echo "CHECK $f (Antigravity also loads this; remove rules that contradict AGENTS.md)"; fi
done

# Claude Code subagents, hooks, and the taskplan command.
for f in "$REPO"/claude-agents/*.md; do
  [ -e "$f" ] || continue
  link "$f" "$CC_AGENTS/$(basename "$f")"
done
for f in oncall_guard.py task_gate.py user_decision.py agy_guard.py; do
  link "$REPO/hooks/$f" "$HOME/.claude/hooks/$f"
done
link "$REPO/bin/taskplan" "$HOME/.local/bin/taskplan"
if [ "$DRY" = 1 ]; then python3 "$REPO/hooks/register_hooks.py" --dry-run; else python3 "$REPO/hooks/register_hooks.py"; fi

# Task plans hold internal details, so they live in a separate private repo.
if [ ! -d "$HOME/shared-repository/task-plans" ]; then
  echo "TODO  create the PRIVATE repo for task plans (see README, Installation):"
  echo "      git init ~/shared-repository && mkdir -p ~/shared-repository/task-plans"
  echo "      or link a clone you already have: ln -s /path/to/clone ~/shared-repository"
fi
