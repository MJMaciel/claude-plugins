"""pytest adapter: Python projects.

Applies when the project has tests ([tool.pytest...] in pyproject.toml, pytest.ini, conftest.py or a
tests/ folder). Command: a pytest command from the Stack's `Tests` line of CLAUDE.md, else
`uv run --frozen pytest` (with uv.lock) or `pytest`; a bare `pytest`/`python` runs with the project's
`.venv` Python when pytest is installed there, never a global install by mistake.
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path

from . import CantRun, resolve, stack_commands

NAME = "pytest"
LANGUAGE = "Python"
EXTENSIONS = {".py"}
MISSING_HINT = (
    "Fix the environment: if the module is declared in the project's dependencies, install them with the "
    "project's manager; if it's an undeclared test/dev dependency, add it as a dev dependency and install it; "
    "if application code needs an undeclared package, ask the user; if it's the project's own module, fix the "
    "import (python-backend skill, 'A missing module'). Never install into the global Python."
)
SAFE_CMD = re.compile(r"^(uv run( --[\w-]+)* )?(python -m )?pytest( [\w./:=\-\[\]]+)*$")
MISSING_MODULE = re.compile(r"No module named '?([\w.]+)'?")


def applies(root: Path) -> bool:
    pyproject = root / "pyproject.toml"
    if pyproject.is_file() and "[tool.pytest" in pyproject.read_text(encoding="utf-8", errors="ignore"):
        return True
    return any((root / n).exists() for n in ("pytest.ini", "conftest.py", "tests", "test"))


def venv_python(root: Path) -> str | None:
    """The project's .venv Python, only if pytest is installed in it (an empty .venv is no use)."""
    venv = root / ".venv"
    has_pytest_pkg = (venv / "Lib" / "site-packages" / "pytest").is_dir() or any(
        venv.glob("lib/python*/site-packages/pytest"))
    if not has_pytest_pkg:
        return None
    for p in (venv / "Scripts" / "python.exe", venv / "bin" / "python"):
        if p.is_file():
            return str(p)
    return None


def command(root: Path) -> list[str]:
    cmd = next((shlex.split(c) for c in stack_commands(root) if SAFE_CMD.match(c)), None)
    py = venv_python(root)
    if cmd is None:
        cmd = ["uv", "run", "--frozen", "pytest"] if (root / "uv.lock").is_file() else ["pytest"]
    if py and cmd[0] == "pytest":  # bare `pytest`: use the project's venv, not a global install
        cmd = [py, "-m", "pytest", *cmd[1:]]
    elif py and cmd[0] == "python":
        cmd = [py, *cmd[1:]]
    try:
        cmd = resolve(cmd, root)
    except CantRun as exc:
        raise CantRun(f"{exc} and the project has no .venv or uv.lock") from None
    return cmd if "-q" in cmd else [*cmd, "-q"]


def passed(returncode: int, output: str) -> bool:
    return returncode in (0, 5)  # 5 = no tests collected


def summary(output: str) -> str:
    return output.splitlines()[-1] if output else "no output"


def missing_dependency(returncode: int, output: str) -> str | None:
    m = MISSING_MODULE.search(output)
    return m.group(1) if m and returncode in (1, 2, 4) else None
