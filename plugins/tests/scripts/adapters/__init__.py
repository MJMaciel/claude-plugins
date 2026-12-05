"""Test-runner adapters for the `tests` plugin. Adding a language = adding a module to ADAPTERS.

Each adapter module defines:
  NAME          runner name shown to Claude and the user ("pytest")
  LANGUAGE      language shown in messages ("Python")
  EXTENSIONS    set of file extensions whose changes trigger its tests ({".py"})
  MISSING_HINT  how Claude fixes a missing dependency, in that ecosystem's terms
  applies(root) -> bool                  the project uses this runner (otherwise: allow)
  command(root) -> list[str]             the command to run; raises CantRun when tests exist
                                         but can't be run
  passed(returncode, output) -> bool
  summary(output) -> str                 one line for the user when tests pass
  missing_dependency(returncode, output) -> str | None
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path


class CantRun(RuntimeError):
    """Tests exist but can't be run. `missing` names a missing dependency when that is the cause."""

    def __init__(self, message: str, missing: str | None = None):
        super().__init__(message)
        self.missing = missing


def stack_commands(root: Path) -> list[str]:
    """Backticked commands in the Stack's `Tests` line of CLAUDE.md (a mixed repo may list several)."""
    for name in ("CLAUDE.md", ".claude/CLAUDE.md"):
        f = root / name
        if f.is_file():
            m = re.search(r"^- \*\*Tests:\*\*(.*)$", f.read_text(encoding="utf-8", errors="ignore"), re.M)
            if m:
                return [c.strip() for c in re.findall(r"`([^`]+)`", m.group(1))]
    return []


def resolve(cmd: list[str], root: Path) -> list[str]:
    """Full path of the executable, so Windows `.cmd` shims (pnpm, npx) start without a shell."""
    exe = cmd[0]
    if Path(exe).is_file():
        return cmd
    found = shutil.which(exe)
    if not found:
        raise CantRun(f"tests exist but can't be run: `{exe}` (from `{' '.join(cmd)}`) is not available")
    return [found, *cmd[1:]]


from . import pytest, vitest  # noqa: E402

ADAPTERS = [pytest, vitest]
