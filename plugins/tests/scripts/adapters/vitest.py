"""Vitest adapter: TypeScript / JavaScript projects.

Applies when package.json declares vitest (dependencies, devDependencies or the `test` script) or a
vitest config file exists. Only the project root is checked (no workspace packages yet).
Command: a vitest command from the Stack's `Tests` line of CLAUDE.md, else vitest through the package
manager its lockfile names (pnpm, yarn, bun, npm), always as a single run (`vitest run`) that passes
when there are no tests.
"""
from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

from . import CantRun, resolve, stack_commands

NAME = "vitest"
LANGUAGE = "TypeScript/JavaScript"
EXTENSIONS = {".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"}
MISSING_HINT = (
    "Fix the environment: if the package is declared in package.json, install dependencies with the project's "
    "package manager (`pnpm install`, `npm install`...); if it's an undeclared test/dev dependency, add it as a "
    "devDependency (`pnpm add -D <pkg>`) and install; if application code needs an undeclared package, ask the "
    "user; if it's the project's own module, fix the import path. Never install packages globally."
)
SAFE_CMD = re.compile(r"^((pnpm|yarn|bun)( exec)? |npx( --no-install)? |bunx |npm exec -- )?vitest( [\w./:=\-]+)*$")
MISSING = [re.compile(r"Cannot find (?:module|package) '([^']+)'"),
           re.compile(r'Failed to (?:resolve|load) (?:import|url) "?([^"\s]+)"?')]
CONFIGS = [f"vitest.{k}config.{e}" for k in ("", "workspace.") for e in ("ts", "mts", "cts", "js", "mjs", "cjs")]
RUNNERS = [  # lockfile → how to run a local binary
    ("pnpm-lock.yaml", ["pnpm", "exec", "vitest"]),
    ("yarn.lock", ["yarn", "vitest"]),
    ("bun.lock", ["bunx", "vitest"]),
    ("bun.lockb", ["bunx", "vitest"]),
    ("package-lock.json", ["npx", "--no-install", "vitest"]),
]


def package_json(root: Path) -> dict:
    try:
        return json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def declared(pkg: dict) -> bool:
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    return "vitest" in deps or "vitest" in str(pkg.get("scripts", {}).get("test", ""))


def applies(root: Path) -> bool:
    if not (root / "package.json").is_file():
        return False
    return declared(package_json(root)) or any((root / c).is_file() for c in CONFIGS)


def command(root: Path) -> list[str]:
    cmd = next((shlex.split(c) for c in stack_commands(root) if SAFE_CMD.match(c)), None)
    if cmd is None:
        cmd = next((list(r) for lock, r in RUNNERS if (root / lock).is_file()), ["npx", "--no-install", "vitest"])
    if not (root / "node_modules" / "vitest").is_dir():
        raise CantRun("tests exist but can't be run: vitest is not installed in node_modules", missing="vitest")
    if cmd[0] == "vitest":  # bare `vitest`: the project's local binary, never a global install
        bins = root / "node_modules" / ".bin"
        local = next((b for b in (bins / "vitest.cmd", bins / "vitest") if b.is_file()), None)
        cmd = [str(local), *cmd[1:]] if local else ["npx", "--no-install", *cmd]
    cmd = resolve(cmd, root)
    i = cmd.index("vitest") if "vitest" in cmd else len(cmd) - 1
    if i + 1 >= len(cmd) or cmd[i + 1] != "run":  # never watch mode
        cmd.insert(i + 1, "run")
    return cmd if "--passWithNoTests" in cmd else [*cmd, "--passWithNoTests"]


def passed(returncode: int, output: str) -> bool:
    return returncode == 0


def summary(output: str) -> str:
    if "No test files found" in output:
        return "no test files yet"
    m = re.search(r"^\s*Tests\s+(.+)$", output, re.M)
    if m:
        return "Tests " + " ".join(m.group(1).split())
    return output.splitlines()[-1] if output else "no output"


def missing_dependency(returncode: int, output: str) -> str | None:
    for rx in MISSING:
        if m := rx.search(output):
            return m.group(1)
    return None
