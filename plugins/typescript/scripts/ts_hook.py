#!/usr/bin/env python3
"""PostToolUse hook for the `typescript` plugin: check every edited TS/JS file.

  python ts_hook.py init < hook_input.json   # SessionStart, UserPromptSubmit
  python ts_hook.py      < hook_input.json   # PostToolUse on Write/Edit/MultiEdit/Bash/PowerShell

Which files: the file an Edit/Write touched; after a shell command, every TS/JS file in the project
modified since the last check (modification time), so scripts that rewrite files can't skip the lint.
A project is the nearest folder with a package.json. For its files, with no questions asked:
  - lint + format, ALWAYS:
      * biome.json(c) in the project → `biome check --write` with the project's config.
      * no Biome config but an ESLint config → the project's own `prettier --write` (when it has a
        Prettier config) and `eslint --fix`. The repo wins.
      * neither → `biome check --write` with the skill's defaults (local Biome, else `npx @biomejs/biome@2`).
  - tsc, only if tsconfig.json exists: `tsc --noEmit -p tsconfig.json` on the whole project. In Next.js
    projects, `next typegen` runs first when a file under app/ changed or .next/types is missing.
  - dependency-cruiser, only if configured (.dependency-cruiser.*): `depcruise` on src/ (or the project).

Exit 0 = clean or not a TS/JS file. Exit 2 = something failed: stderr goes back to Claude, which must
fix it (the edit already happened). A tool that should run but can't also exits 2 ("applies but can't
validate → block"). Any crash exits 2. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
STATE_DIR = Path(tempfile.gettempdir()) / "claude-typescript"
SKIP_DIRS = {"node_modules", ".next", "dist", "build", "out", "coverage", ".turbo", ".vercel", ".git", ".claude",
             ".venv", "venv", "__pycache__"}
MAX_OUTPUT = 4000
BIOME_PACKAGE = "@biomejs/biome@2"
BIOME_DEFAULTS = ["--indent-style=space", "--indent-width=2", "--line-width=100"]
BIOME_CONFIGS = ("biome.json", "biome.jsonc")
ESLINT_CONFIGS = tuple(f"eslint.config.{e}" for e in ("js", "mjs", "cjs", "ts", "mts", "cts")) + tuple(
    f".eslintrc{e}" for e in ("", ".js", ".cjs", ".json", ".yml", ".yaml"))
PRETTIER_CONFIGS = tuple(f".prettierrc{e}" for e in ("", ".json", ".yml", ".yaml", ".js", ".cjs", ".mjs", ".toml")) + \
    tuple(f"prettier.config.{e}" for e in ("js", "cjs", "mjs", "ts"))
DEPCRUISE_CONFIGS = tuple(f".dependency-cruiser.{e}" for e in ("js", "cjs", "mjs", "json"))
LOCKFILES = [("pnpm-lock.yaml", "pnpm install"), ("yarn.lock", "yarn install"), ("bun.lock", "bun install"),
             ("bun.lockb", "bun install"), ("package-lock.json", "npm install")]


class CantRun(Exception):
    pass


class NotInstalled(Exception):
    """The project declares a tool but node_modules doesn't have it: Claude installs, no need to ask."""


# --- project facts ---

def project_root(file: Path) -> Path | None:
    for d in file.parents:
        if (d / "package.json").is_file():
            return d
    return None


def package_json(root: Path) -> dict:
    try:
        data = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except ValueError as exc:
        raise CantRun(f"{root / 'package.json'} doesn't parse ({exc}); fix it first") from exc
    return data if isinstance(data, dict) else {}


def declares(pkg: dict, name: str) -> bool:
    return any(name in (pkg.get(k) or {}) for k in ("dependencies", "devDependencies"))


def first(root: Path, names: tuple[str, ...]) -> Path | None:
    return next((root / n for n in names if (root / n).is_file()), None)


def install_command(root: Path, pkg: dict) -> str:
    for lock, cmd in LOCKFILES:
        if (root / lock).is_file():
            return cmd
    manager = str(pkg.get("packageManager", "")).split("@")[0]
    return f"{manager} install" if manager in {"pnpm", "yarn", "bun", "npm"} else "pnpm install"


def local_bin(root: Path, tool: str) -> str | None:
    bins = root / "node_modules" / ".bin"
    names = (f"{tool}.cmd", tool) if os.name == "nt" else (tool,)
    return next((str(bins / n) for n in names if (bins / n).is_file()), None)


def require_local(root: Path, pkg: dict, tool: str, package: str) -> list[str]:
    if exe := local_bin(root, tool):
        return [exe]
    install = install_command(root, pkg)
    if declares(pkg, package):
        raise NotInstalled(f"`{package}` is declared in package.json but not installed: run `{install}` "
                           "yourself (no need to ask), then continue")
    raise NotInstalled(f"`{tool}` should run (the project configures it) but `{package}` isn't a dependency: add "
                       f"it as a devDependency (e.g. `pnpm add -D {package}`, with the project's package manager) "
                       "yourself, no need to ask")


def run(cmd: list[str], root: Path, timeout: int = 150) -> tuple[int, str]:
    p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
    return p.returncode, (p.stdout + p.stderr).strip()[-MAX_OUTPUT:]


# --- checks ---

def biome_cmd(root: Path, pkg: dict, has_config: bool) -> list[str]:
    if exe := local_bin(root, "biome"):
        return [exe]
    if has_config or declares(pkg, "@biomejs/biome"):
        return require_local(root, pkg, "biome", "@biomejs/biome")
    npx = shutil.which("npx")
    if not npx:
        raise CantRun("Biome should run but neither a local Biome nor `npx` (Node.js) is available")
    return [npx, "--yes", BIOME_PACKAGE]


def lint_format(root: Path, pkg: dict, rels: list[str]) -> list[str]:
    names = ", ".join(rels)
    biome_config = first(root, BIOME_CONFIGS)
    if biome_config is None and first(root, ESLINT_CONFIGS):
        return eslint(root, pkg, rels)
    extra = [] if biome_config else BIOME_DEFAULTS
    cmd = [*biome_cmd(root, pkg, biome_config is not None), "check", "--write", "--no-errors-on-unmatched",
           "--files-ignore-unknown=true", "--colors=off", *extra, *rels]
    code, out = run(cmd, root)
    if code == 0:
        return []
    if "npm error" in out or "npm ERR" in out:
        raise CantRun(f"couldn't start Biome through npx: {out[-300:]}")
    return [f"Biome on {names} (safe fixes already applied; fix the rest by hand, never with `biome-ignore` "
            f"comments or by loosening the config):\n{out}"]


def eslint(root: Path, pkg: dict, rels: list[str]) -> list[str]:
    problems = []
    names = ", ".join(rels)
    if first(root, PRETTIER_CONFIGS) or "prettier" in pkg:
        code, out = run([*require_local(root, pkg, "prettier", "prettier"), "--write", *rels], root)
        if code:
            problems.append(f"prettier failed on {names}:\n{out}")
    code, out = run([*require_local(root, pkg, "eslint", "eslint"), "--fix", *rels], root)
    if code:
        problems.append(f"ESLint on {names} (autofixes already applied; fix the rest by hand, never with "
                        f"`eslint-disable` comments or by loosening the config):\n{out}")
    return problems


def route_types(root: Path, pkg: dict, rels: list[str]) -> list[str]:
    """Next.js generates PageProps/LayoutProps and typed routes in .next/types; regenerate them when routes
    may have changed (or they're missing), otherwise tsc reports errors that aren't in the code."""
    if not declares(pkg, "next"):
        return []
    touched_routes = any(r.startswith(("src/app/", "app/")) for r in rels)
    if (root / ".next" / "types").is_dir() and not touched_routes:
        return []
    code, out = run([*require_local(root, pkg, "next", "next"), "typegen"], root)
    return [] if code == 0 else [f"`next typegen` failed (route types can't be generated):\n{out}"]


def typecheck(root: Path, pkg: dict, rels: list[str]) -> list[str]:
    if not (root / "tsconfig.json").is_file():
        return []
    if problems := route_types(root, pkg, rels):
        return problems
    code, out = run([*require_local(root, pkg, "tsc", "typescript"), "--noEmit", "-p", "tsconfig.json",
                     "--pretty", "false"], root, timeout=240)
    if code == 0:
        return []
    return ["tsc --noEmit (type errors in the project; no `any`, `as` casts, `!` or `@ts-ignore` / "
            f"`@ts-expect-error` to silence them without asking the user):\n{out}"]


def boundaries(root: Path, pkg: dict) -> list[str]:
    config = first(root, DEPCRUISE_CONFIGS)
    if config is None:
        return []
    target = "src" if (root / "src").is_dir() else "."
    code, out = run([*require_local(root, pkg, "depcruise", "dependency-cruiser"), "--config", config.name,
                     "--output-type", "err", target], root)
    if code == 0:
        return []
    return ["dependency-cruiser rules are broken (fix the design, don't loosen the rules):\n" + out]


def check_project(root: Path, rels: list[str]) -> list[str]:
    pkg = package_json(root)
    problems = []
    for step in (lambda: lint_format(root, pkg, rels), lambda: typecheck(root, pkg, rels), lambda: boundaries(root, pkg)):
        try:
            problems += step()
        except NotInstalled as exc:
            problems.append(str(exc))
    return problems


def check_files(files: list[Path]) -> list[str]:
    groups: dict[Path, list[str]] = {}
    for f in files:
        if f.suffix not in EXTENSIONS or not f.is_file() or SKIP_DIRS & set(f.parts):
            continue
        if f.name == "next-env.d.ts":  # generated by Next.js, rewritten on every build
            continue
        root = project_root(f)
        if root is not None:
            groups.setdefault(root, []).append(f.relative_to(root).as_posix())
    problems = []
    for root, rels in groups.items():
        problems += check_project(root, sorted(set(rels)))
    return problems


# --- state: when files were last checked, so shell edits are caught by modification time ---

def project_dir(data: dict) -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()


def state_file(data: dict) -> Path:
    sid = re.sub(r"[^\w-]", "_", str(data.get("session_id") or "default"))
    return STATE_DIR / f"{sid}.json"


def load_since(data: dict) -> float | None:
    try:
        return float(json.loads(state_file(data).read_text(encoding="utf-8"))["since"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_since(data: dict, since: float) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state_file(data).write_text(json.dumps({"since": since}), encoding="utf-8")


def changed_since(root: Path, since: float) -> list[Path]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if name.endswith(EXTENSIONS):
                f = Path(dirpath) / name
                try:
                    if f.stat().st_mtime > since:
                        out.append(f)
                except OSError:
                    continue
    return out


def check(data: dict) -> list[str]:
    tool = data.get("tool_name")
    if tool in EDIT_TOOLS:
        raw = (data.get("tool_input") or {}).get("file_path") or ""
        if not raw.endswith(EXTENSIONS):
            return []
        file = Path(raw)
        if not file.is_absolute():
            file = Path(data.get("cwd") or ".") / file
        return check_files([file.resolve()])
    if tool in SHELL_TOOLS:
        since = load_since(data)
        if since is None:  # not initialized (plugin enabled mid-session): start tracking now
            save_since(data, time.time())
            return []
        files = changed_since(project_dir(data), since)
        problems = check_files(files) if files else []
        save_since(data, time.time())  # after the fixes, so the formatter's own rewrites aren't re-checked
        return problems
    return []


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "post"
    try:
        data = json.load(sys.stdin)
        if mode == "init":
            if load_since(data) is None:
                save_since(data, time.time())
            return 0
        problems = check(data)
    except CantRun as exc:
        print(f"typescript hook can't validate this change: {exc}. Tell the user.", file=sys.stderr)
        return 2
    except subprocess.TimeoutExpired as exc:
        print(f"typescript hook timed out running `{' '.join(map(str, exc.cmd))}`. Tell the user.", file=sys.stderr)
        return 2
    except Exception as exc:  # fail closed
        print(f"typescript hook crashed ({type(exc).__name__}: {exc}). Tell the user the hook is broken.",
              file=sys.stderr)
        return 2
    if problems:
        print("typescript checks failed after this change. Fix them before moving on (edit code with Edit/Write, "
              "not shell scripts):\n\n" + "\n\n".join(problems), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
