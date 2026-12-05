#!/usr/bin/env python3
"""Hooks for the `typescript` plugin: lint every edited TS/JS file, check the project when the turn ends.

  python ts_hook.py init < hook_input.json   # SessionStart, UserPromptSubmit
  python ts_hook.py      < hook_input.json   # PostToolUse on Write/Edit/MultiEdit/Bash/PowerShell
  python ts_hook.py stop < hook_input.json   # Stop

A project is the nearest folder with a package.json. With no questions asked:

PostToolUse, per file (cheap, and only the file can change): lint + format, ALWAYS.
  Which files: the one an Edit/Write touched; after a shell command, every TS/JS file in the project
  modified since the last check (modification time), so scripts that rewrite files can't skip the lint.
    * biome.json(c) in the project → `biome check --write` with the project's config.
    * no Biome config but an ESLint config → the project's own `prettier --write` (when it has a
      Prettier config) and `eslint --fix`. The repo wins.
    * neither → `biome check --write` with the skill's defaults (local Biome, else `npx @biomejs/biome@2`).
  Exit 2 = something failed: stderr goes back to Claude, which must fix it (the edit already happened).

Stop, per project (whole-project checks, once the code is complete): if any TS/JS file, tsconfig.json or
package.json changed since the last clean check (modification time):
  - tsc, only if tsconfig.json exists: `tsc --noEmit -p tsconfig.json`. In Next.js projects,
    `next typegen` runs first when a file under app/ changed or .next/types is missing.
  - dependency-cruiser, only if configured (.dependency-cruiser.*): `depcruise` on src/ (or the project).
  Problems block stopping ({"decision": "block"}) and go back to Claude. They keep blocking while each
  retry changes them; the same problems twice in a row (no progress: something Claude can't fix) let
  Claude stop with a warning to the user, and the next turn checks again.
  Why not after every edit: tsc and dependency-cruiser read the whole project (~4 s), and several files
  written in one message ran them in parallel on half-written code, reporting errors that weren't there.

A tool that should run but can't counts as a problem ("applies but can't validate → block"). A crash
exits 2 (at Stop, only once in a row, so it can't loop). Standard library only.
"""
from __future__ import annotations

import hashlib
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
EMPTY_CRUISE = re.compile(r"\(0 modules, ")
PROJECT_FILES = ("tsconfig.json", "package.json")  # changing them can change what tsc/depcruise report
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
    if "missing-tsc-transpiler" in out or EMPTY_CRUISE.search(out):
        # e.g. TypeScript 7.0 lacks the compiler API dependency-cruiser needs: it cruises nothing and "passes"
        return ["dependency-cruiser checked nothing (0 modules cruised), so the layer rules aren't enforced. If it "
                "names a TypeScript version it supports, install that version as a devDependency yourself (e.g. "
                f"`pnpm add -D typescript@^6`), no need to ask:\n{out}"]
    if code == 0:
        return []
    return ["dependency-cruiser rules are broken (fix the design, don't loosen the rules):\n" + out]


def guarded(*steps) -> list[str]:
    problems = []
    for step in steps:
        try:
            problems += step()
        except NotInstalled as exc:
            problems.append(str(exc))
    return problems


def by_project(files: list[Path], names: tuple[str, ...] = ()) -> dict[Path, list[str]]:
    """Group TS/JS files (plus files with these exact names) by project root, as project-relative paths."""
    groups: dict[Path, list[str]] = {}
    for f in files:
        if not (f.suffix in EXTENSIONS or f.name in names) or not f.is_file() or SKIP_DIRS & set(f.parts):
            continue
        if f.name == "next-env.d.ts":  # generated by Next.js, rewritten on every build
            continue
        root = project_root(f)
        if root is not None:
            groups.setdefault(root, []).append(f.relative_to(root).as_posix())
    return {root: sorted(set(rels)) for root, rels in groups.items()}


def lint_files(files: list[Path]) -> list[str]:
    problems = []
    for root, rels in by_project(files).items():
        pkg = package_json(root)
        problems += guarded(lambda: lint_format(root, pkg, rels))
    return problems


def check_projects(files: list[Path]) -> list[str]:
    problems = []
    for root, rels in by_project(files, PROJECT_FILES).items():
        pkg = package_json(root)
        code = [r for r in rels if r.endswith(EXTENSIONS)]
        problems += guarded(lambda: typecheck(root, pkg, code), lambda: boundaries(root, pkg))
    return problems


# --- state: when files were last checked, so shell edits are caught by modification time ---

def project_dir(data: dict) -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()


def state_file(data: dict) -> Path:
    sid = re.sub(r"[^\w-]", "_", str(data.get("session_id") or "default"))
    return STATE_DIR / f"{sid}.json"


def load_state(data: dict) -> dict:
    try:
        state = json.loads(state_file(data).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def save_state(data: dict, **changes) -> None:
    state = {k: v for k, v in {**load_state(data), **changes}.items() if v is not None}
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state_file(data).write_text(json.dumps(state), encoding="utf-8")


def load_since(data: dict) -> float | None:
    try:
        return float(load_state(data)["since"])
    except (KeyError, ValueError, TypeError):
        return None


def save_since(data: dict, since: float) -> None:
    save_state(data, since=since)


def changed_since(root: Path, since: float, names: tuple[str, ...] = ()) -> list[Path]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if name.endswith(EXTENSIONS) or name in names:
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
        return lint_files([file.resolve()])
    if tool in SHELL_TOOLS:
        since = load_since(data)
        if since is None:  # not initialized (plugin enabled mid-session): start tracking now
            save_since(data, time.time())
            return []
        files = changed_since(project_dir(data), since)
        problems = lint_files(files) if files else []
        save_since(data, time.time())  # after the fixes, so the formatter's own rewrites aren't re-checked
        return problems
    return []


def stop(data: dict) -> int:
    """Whole-project checks on what changed since the last clean run; block while they fail and progress."""
    # Its own clock: `since` (the shell lint's) moves after every shell command, so files written before the
    # last one would be skipped here.
    # Not initialized (plugin enabled or updated mid-session): check every file once rather than skip.
    cutoff = load_state(data).get("checked", 0.0)
    files = changed_since(project_dir(data), float(cutoff), PROJECT_FILES)
    if not files:
        return 0
    started = time.time()
    problems = check_projects(files)
    if not problems:
        save_state(data, checked=started, blocked=None)
        if by_project(files, PROJECT_FILES):
            print(json.dumps({"systemMessage": "TypeScript: tsc and dependency-cruiser clean after this turn's changes"}))
        return 0
    text = "\n\n".join(problems)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if data.get("stop_hook_active") and load_state(data).get("blocked") == digest:
        save_state(data, blocked=None)  # no progress since the last block: let Claude stop, check again next turn
        print(json.dumps({"systemMessage": "TypeScript checks still fail and the last attempt changed nothing, so "
                                           "Claude was allowed to stop. Don't rely on these changes yet:\n\n" + text}))
        return 0
    save_state(data, blocked=digest)
    print(json.dumps({"decision": "block", "reason": (
        "The project's TypeScript checks fail after this turn's changes. Fix them before finishing (edit code "
        "with Edit/Write, not shell scripts). Never silence them: no `any`, `as` casts, `!`, `@ts-ignore` or "
        "loosened tsconfig/dependency-cruiser rules. If a failure isn't caused by your change, say so to the "
        "user instead.\n\n" + text)}))
    return 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "post"
    data: dict = {}
    try:
        data = json.load(sys.stdin)
        if mode == "stop":
            return stop(data)
        if mode == "init":
            state, now = load_state(data), time.time()
            save_state(data, since=state.get("since", now), checked=state.get("checked", now))
            return 0
        problems = check(data)
    except CantRun as exc:
        return fail(mode, data, f"typescript hook can't validate this change: {exc}. Tell the user.")
    except subprocess.TimeoutExpired as exc:
        return fail(mode, data, f"typescript hook timed out running `{' '.join(map(str, exc.cmd))}`. Tell the user.")
    except Exception as exc:  # fail closed
        return fail(mode, data, f"typescript hook crashed ({type(exc).__name__}: {exc}). Tell the user the hook "
                                "is broken.")
    if problems:
        print("typescript checks failed after this change. Fix them before moving on (edit code with Edit/Write, "
              "not shell scripts):\n\n" + "\n\n".join(problems), file=sys.stderr)
        return 2
    return 0


def fail(mode: str, data: dict, message: str) -> int:
    """Block with the message; at Stop only once in a row, so a broken tool can't keep Claude from stopping."""
    if mode == "stop" and data.get("stop_hook_active"):
        print(json.dumps({"systemMessage": message}))
        return 0
    print(message, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
