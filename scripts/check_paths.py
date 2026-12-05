#!/usr/bin/env python3
"""No machine-specific paths in files that get committed (repo-level check, not a plugin).

  python scripts/check_paths.py                    # scan the repo, exit 1 if any path is found
  python scripts/check_paths.py hook < input.json  # PostToolUse: the edited file only
  python scripts/check_paths.py stop < input.json  # Stop: every committable file (hooklib.stop_gate)

Why (CLAUDE.md): a path like <drive>:\\Users\\<name>\\... or /home/<name>/... breaks on another
machine and exposes the user name and folder layout. It belongs in an uncommitted file
(e.g. `.claude/settings.local.json`), or as a placeholder.

What counts: a user home folder followed by a real name, on Windows (`<drive>:` or Git Bash's
`/<drive>/`), Linux (`/home/`) or macOS (`/Users/`). A placeholder name starting with `<`, `$`, `%` or
`{` is fine (`<you>`, `$USER`, `%USERNAME%`). Committable files: tracked or untracked-but-not-ignored
per git; without git, every file outside `.git` and the usual caches. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from hooklib import crash, repo_from, stop_gate

NAME = r"[A-Za-z0-9_][\w.-]*"
PATTERNS = [
    re.compile(rf"(?i)\b[a-z]:(?:\\\\|\\|/)+users(?:\\\\|\\|/)+{NAME}"),  # <drive>:\Users\<name>, any slash, JSON-escaped too
    re.compile(rf"(?i)(?<![\w.])/[a-z]/users/{NAME}"),                     # /<drive>/Users/<name> (Git Bash)
    re.compile(rf"(?<![\w.~])/home/{NAME}"),                               # /home/<name>
    re.compile(rf"(?<![\w.~])/Users/{NAME}"),                              # /Users/<name> (macOS)
]
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", ".mypy_cache", ".pytest_cache", ".ruff_cache"}
EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}


def committable(repo: Path) -> list[Path]:
    p = subprocess.run(["git", "-C", str(repo), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                       capture_output=True)
    if p.returncode == 0:
        return [repo / f for f in p.stdout.decode("utf-8", "replace").split("\0") if f]
    files = []
    for root, dirs, names in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        files += [Path(root, n) for n in names if n != "settings.local.json"]
    return files


def ignored(repo: Path, path: Path) -> bool:
    p = subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", str(path)], capture_output=True)
    if p.returncode in (0, 1):
        return p.returncode == 0
    return path.name == "settings.local.json"  # no git: the one file meant to hold machine paths


def scan(repo: Path, files: list[Path]) -> list[str]:
    errors = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # binary or vanished
        rel = f.resolve().relative_to(repo.resolve()).as_posix()
        for n, line in enumerate(text.splitlines(), 1):
            for pat in PATTERNS:
                m = pat.search(line)
                if m:
                    errors.append(f"{rel}:{n}: machine path `{m.group(0)}`")
                    break
    return errors


def report(errors: list[str]) -> str:
    return ("Machine-specific paths in committable files (rule in CLAUDE.md): they break on another machine "
            "and expose the user name.\n" + "\n".join(f"- {e}" for e in errors)
            + "\nFix: use a placeholder (`<path to your clone>`), a relative path, or move the value to an "
              "uncommitted file such as `.claude/settings.local.json`. Never weaken this check.")


def hook(data: dict) -> int:
    repo = repo_from(data)
    if data.get("tool_name") not in EDIT_TOOLS:
        return 0  # shell changes are caught by the Stop hook
    path = Path((data.get("tool_input") or {}).get("file_path") or "")
    if not path.is_file() or repo.resolve() not in path.resolve().parents or ignored(repo, path):
        return 0
    errors = scan(repo, [path])
    if errors:
        print(report(errors), file=sys.stderr)
        return 2
    return 0


def stop(data: dict) -> int:
    repo = repo_from(data)
    errors = scan(repo, committable(repo))
    return stop_gate(data, "machine path", errors, report(errors))


def cli() -> int:
    repo = Path(__file__).resolve().parent.parent
    errors = scan(repo, committable(repo))
    print(report(errors) if errors else "paths: clean")
    return 1 if errors else 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    data: dict = {}
    try:
        if mode in {"hook", "stop"}:
            data = json.loads(sys.stdin.read() or "{}")
            return hook(data) if mode == "hook" else stop(data)
        return cli()
    except Exception as exc:  # noqa: BLE001 - a crashed check must block, not pass
        return crash(mode, data, "check_paths.py", exc)


if __name__ == "__main__":
    sys.exit(main())
