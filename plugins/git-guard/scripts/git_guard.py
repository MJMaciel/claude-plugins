#!/usr/bin/env python3
"""PreToolUse hook: git is read-only for Claude.

Finds every `git` invocation in a Bash or PowerShell command (chained, piped, inside
`$(...)`, with `-C <path>` or other global options) and blocks the command unless each
one is a read-only subcommand. Default deny: an unknown subcommand or alias is blocked.

Exit 0 = allow, exit 2 = block (stderr goes back to Claude). Any crash blocks too.
Standard library only.
"""
from __future__ import annotations

import json
import re
import shlex
import sys

# Always read-only.
READONLY = {
    "status", "diff", "log", "show", "blame", "annotate", "grep", "ls-files", "ls-tree", "ls-remote",
    "rev-parse", "rev-list", "describe", "shortlog", "cat-file", "whatchanged", "show-ref",
    "show-branch", "merge-base", "name-rev", "count-objects", "check-ignore", "check-attr", "var",
    "version", "help", "difftool", "range-diff", "for-each-ref", "verify-commit", "verify-tag",
}
# Global options that take a value as the next token.
GLOBAL_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
SPLIT = re.compile(r"&&|\|\||[;&|\n(){}`]|\$\(")


def tokens(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=False)
    except ValueError:
        return segment.split()


def is_git(token: str) -> bool:
    name = re.split(r"[\\/]", token.strip("'\""))[-1].lower()
    return name in {"git", "git.exe"}


def flags(args: list[str]) -> set[str]:
    return {a.split("=", 1)[0] for a in args if a.startswith("-")}


def positional(args: list[str], takes_value: set[str]) -> list[str]:
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a.startswith("-"):
            skip = a in takes_value
        else:
            out.append(a)
    return out


def readonly(sub: str, args: list[str]) -> bool:
    """Whether `git <sub> <args>` leaves the repository unchanged."""
    if sub in READONLY:
        return True
    f, first = flags(args), (args[0] if args else "")
    if sub == "branch":
        if f & {"-d", "-D", "--delete", "-m", "-M", "--move", "-c", "-C", "--copy", "-f", "--force",
                "-u", "--set-upstream-to", "--unset-upstream", "--edit-description", "-t", "--track"}:
            return False
        listing = f & {"-l", "--list"}
        return bool(listing) or not positional(args, {"--contains", "--no-contains", "--merged",
                                                      "--no-merged", "--points-at", "--sort", "--format"})
    if sub == "tag":
        if f & {"-d", "--delete", "-a", "--annotate", "-s", "--sign", "-f", "--force", "-m", "-F", "-u"}:
            return False
        return bool(f & {"-l", "--list"}) or not positional(args, {"--contains", "--no-contains", "--merged",
                                                                   "--no-merged", "--points-at", "--sort", "--format"})
    if sub == "stash":
        return first in {"list", "show"}
    if sub == "remote":
        return not args or first in {"-v", "--verbose", "show", "get-url"}
    if sub == "config":
        return first in {"get", "list"} or bool(f & {"--get", "--get-all", "--get-regexp", "--list", "-l",
                                                     "--get-urlmatch", "--show-origin"}) and not (
            f & {"--unset", "--unset-all", "--add", "--replace-all", "--rename-section", "--remove-section", "-e", "--edit"})
    if sub == "worktree":
        return first == "list"
    if sub == "reflog":
        return not args or first == "show" or first.startswith("-")
    if sub == "submodule":
        return first in {"status", "summary"}
    if sub == "notes":
        return first in {"list", "show"}
    return False


def violations(command: str) -> list[str]:
    found = []
    for segment in SPLIT.split(command):
        toks = tokens(segment)
        for i, tok in enumerate(toks):
            if not is_git(tok):
                continue
            j = i + 1
            while j < len(toks) and toks[j].startswith("-"):
                opt = toks[j].split("=", 1)[0]
                j += 2 if opt in GLOBAL_WITH_VALUE and "=" not in toks[j] else 1
            if j >= len(toks):
                continue  # bare `git` or `git --version`
            sub, args = toks[j].lower(), toks[j + 1:]
            if not readonly(sub, args):
                found.append(" ".join(toks[i:j + 1 + min(len(args), 3)]))
    return found


def main() -> int:
    try:
        data = json.load(sys.stdin)
        cmd = (data.get("tool_input") or {}).get("command", "") or ""
        bad = violations(cmd)
        if not bad:
            return 0
        print(f"Blocked by git-guard: `{'`, `'.join(bad)}` changes the git repository. "
              "Git is read-only in this project: only commands like status, diff, log and show are allowed. "
              "Change files with Write/Edit (or plain mv/rm/del, not `git mv`/`git rm`), never stage, commit, "
              "switch branches or stash, and don't work around this block. If git state should change, "
              "tell the user the exact commands and let them run them.", file=sys.stderr)
        return 2
    except Exception as exc:  # fail closed
        print(f"git-guard crashed ({type(exc).__name__}: {exc}). Tell the user the git-guard hook is broken.",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
