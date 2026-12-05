#!/usr/bin/env python3
"""PreToolUse guard registered by the `rfc` skill (default deny).

Once the skill is invoked, the only thing that may change on disk is a Markdown
file directly inside `<repo>/rfcs/`, written or edited with Write/Edit/MultiEdit.
Everything else that could change state is blocked: code edits, deletions, git
commands that change state (add, commit, branch, checkout, push, ...), arbitrary
shell commands, subagents, and any tool not explicitly allowed below.

Exit 0 = allow, exit 2 = block (stderr goes back to Claude). Any crash blocks too.
Standard library only.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_rfc import mark_rfc_session  # noqa: E402  marks this session as an RFC session

# Tools that only read, ask, or update the app's UI.
ALLOWED_TOOLS = {
    "Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "AskUserQuestion",
    "TodoWrite", "ToolSearch", "Skill", "EnterPlanMode", "ExitPlanMode",
}
ALLOWED_PREFIXES = ("mcp__ccd_turn__",)  # Claude desktop task list / wrap-up box (UI only)
WRITE_TOOLS = {"Write", "Edit", "MultiEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}

# Single read-only shell commands. No chaining, pipes, redirection or substitution.
READONLY_SHELL = re.compile(
    r"^\s*("
    r"git\s+(status|diff|log|show|blame|grep|ls-files|rev-parse)\b"
    r"|ls\b|dir\b|cat\b|type\b|head\b|tail\b|wc\b|grep\b|rg\b|pwd\b"
    r"|Get-ChildItem\b|Get-Content\b|Select-String\b|Test-Path\b|Get-Location\b"
    r"|python3?\s+(-I\s+)?\S*validate_rfc\.py\b"
    r")",
    re.I,
)
UNSAFE_SHELL = re.compile(r"[;&|<>`\n]|\$\(|\s--output\b|\s-o\s", re.I)


def block(msg: str) -> int:
    print(f"Blocked by the rfc skill guard: {msg}", file=sys.stderr)
    print("While writing an RFC you may only read, ask, and create or edit Markdown files in `rfcs/`. "
          "If the user needs something else, tell them to do it themselves or in a new session.", file=sys.stderr)
    return 2


def repo_root(cwd: Path) -> Path:
    for d in (cwd, *cwd.parents):
        if (d / ".git").exists():
            return d
    return cwd


def check(data: dict) -> int:
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}

    if tool in ALLOWED_TOOLS or tool.startswith(ALLOWED_PREFIXES):
        return 0

    if tool in WRITE_TOOLS:
        cwd = Path(data.get("cwd") or ".").resolve()
        rfcs = repo_root(cwd) / "rfcs"
        raw = ti.get("file_path") or ""
        target = Path(raw) if Path(raw).is_absolute() else cwd / raw
        target = target.resolve()
        if target.parent != rfcs or target.suffix.lower() != ".md":
            return block(f"{tool} on `{raw}` is outside `{rfcs}`; only `rfcs/<rfc-name>.md` may be written.")
        return 0

    if tool in SHELL_TOOLS:
        cmd = ti.get("command", "")
        if READONLY_SHELL.match(cmd) and not UNSAFE_SHELL.search(cmd):
            return 0
        return block(f"shell command not allowed: `{cmd[:120]}`. Only single read-only commands "
                     "(git status/diff/log/show, ls, cat, grep, ...) are permitted.")

    if tool in {"Agent", "Task"}:
        return block("subagents are not allowed; do the research directly with Read/Grep/Glob.")

    return block(f"tool `{tool}` is not on the allowlist.")


def main() -> int:
    try:
        data = json.load(sys.stdin)
        mark_rfc_session(data)
        return check(data)
    except Exception as exc:  # fail closed
        return block(f"guard crashed ({type(exc).__name__}: {exc}). Tell the user the rfc guard is broken.")


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
