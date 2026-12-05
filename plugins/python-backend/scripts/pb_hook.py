#!/usr/bin/env python3
"""Hooks for the `python-backend` plugin: lint every edited .py file, check the project when the turn ends.

  python pb_hook.py init < hook_input.json   # SessionStart, UserPromptSubmit
  python pb_hook.py      < hook_input.json   # PostToolUse on Write/Edit/MultiEdit/Bash/PowerShell
  python pb_hook.py stop < hook_input.json   # Stop

PostToolUse, per file (cheap, and about that file only), with no questions asked.
  Which files: the one an Edit/Write touched; after a shell command, every `.py` file in the project
  modified since the last check (modification time), so scripts that rewrite files can't skip the lint.
  - ruff, ALWAYS: `ruff check --fix <file>`, `ruff format <file>`, then `ruff check` again to report what
    formatting didn't fix. Without the rules that judge names across the file (WHOLE_FILE_RULES): mid-write
    they're wrong, and their fixes delete an import added before its use. Stop runs them.
      * Project has ruff config → its config, plus the quality rules (C90, PLR09, S) on top.
      * No ruff config → the skill's default rules and line length.
      Ruff comes from the project (uv.lock or .venv) when it has it, else `uvx ruff`, else PATH.
  - every third-party import in the file is declared as a dependency (resolved in the project's .venv).
  Exit 2 = something failed: stderr goes back to Claude, which must fix it (the edit already happened).

Stop, per project (checks that read the whole project, once the code is complete): if any .py file,
pyproject.toml or a mypy/import-linter config changed since the last clean check (modification time):
  - ruff with every rule (WHOLE_FILE_RULES included) on the changed .py files, fixing first.
  - import-linter, only if configured ([tool.importlinter] or .importlinter): `lint-imports`.
  - mypy, only if configured ([tool.mypy] or mypy.ini): `mypy <changed files>`.
  Problems block stopping ({"decision": "block"}) and go back to Claude. They keep blocking while each
  retry changes them; the same problems twice in a row (no progress: something Claude can't fix) let
  Claude stop with a warning to the user, and the next turn checks again.
  Why not after every edit: both follow imports across the project, so several files written in one
  message ran them in parallel on half-written code, and they cost seconds per edit.

A tool that should run but can't counts as a problem ("applies but can't validate → block"). A crash
exits 2 (at Stop, only once in a row, so it can't loop). Standard library only.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
STATE_DIR = Path(tempfile.gettempdir()) / "claude-python-backend"
SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache",
             ".ruff_cache", ".tox", "build", "dist", ".claude"}
MAX_OUTPUT = 4000
QUALITY_RULES = "C90,PLR09,S"
DEFAULT_RULES = "E,W,F,I,UP,B,SIM,ASYNC,RUF," + QUALITY_RULES
DEFAULT_LINE_LENGTH = "100"
TEST_IGNORES = "tests/**:S101,test_*.py:S101,conftest.py:S101"
SKIP_PARTS = {".venv", "venv", "site-packages", "node_modules"}
PROJECT_FILES = ("pyproject.toml", "mypy.ini", ".mypy.ini", ".importlinter")  # can change what Stop reports
# Judge names across the whole file (unused/undefined/redefined, annotation quotes): Stop only, see ruff().
WHOLE_FILE_RULES = "F401,F811,F821,F841,UP037"


class CantRun(Exception):
    pass


def project_root(file: Path, data: dict) -> Path | None:
    """Nearest folder with pyproject.toml, else the Claude project dir if the file is inside it."""
    for d in file.parents:
        if (d / "pyproject.toml").is_file():
            return d
    proj = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()
    return proj if proj in file.parents else None


def tool_table(root: Path) -> dict:
    f = root / "pyproject.toml"
    if not f.is_file():
        return {}
    try:
        return tomllib.loads(f.read_text(encoding="utf-8")).get("tool", {})
    except tomllib.TOMLDecodeError as exc:
        raise CantRun(f"pyproject.toml doesn't parse ({exc}); fix it first") from exc


def venv_exe(root: Path, tool: str) -> str | None:
    for p in (root / ".venv" / "Scripts" / f"{tool}.exe", root / ".venv" / "bin" / tool):
        if p.is_file():
            return str(p)
    return None


def in_uv_lock(root: Path, package: str) -> bool:
    lock = root / "uv.lock"
    return lock.is_file() and re.search(rf'^name = "{re.escape(package)}"$', lock.read_text(encoding="utf-8"),
                                        re.M) is not None


def runner(root: Path, tool: str, package: str | None = None, allow_uvx: bool = False) -> list[str]:
    package = package or tool
    if in_uv_lock(root, package):
        if not shutil.which("uv"):
            raise CantRun("the project has uv.lock but `uv` is not on PATH")
        return ["uv", "run", "--frozen", tool]
    if exe := venv_exe(root, tool):
        return [exe]
    if allow_uvx and shutil.which("uvx"):
        return ["uvx", package]
    if exe := shutil.which(tool):
        return [exe]
    raise CantRun(f"`{tool}` should run but isn't available (not in uv.lock, .venv or PATH, and no uvx). "
                  f"Add it with `uv add --dev {package}`")


def run(cmd: list[str], root: Path) -> tuple[int, str]:
    p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=150)
    out = (p.stdout + p.stderr).strip()
    if "Failed to spawn" in out or "program not found" in out:
        raise CantRun(f"`{' '.join(cmd)}` couldn't start: {out[:300]}")
    return p.returncode, out[-MAX_OUTPUT:]


def ruff_args(root: Path, tool: dict) -> tuple[list[str], list[str]]:
    """Extra args for `ruff check` and `ruff format`."""
    has_config = "ruff" in tool or (root / "ruff.toml").is_file() or (root / ".ruff.toml").is_file()
    if has_config:
        return ["--extend-select", QUALITY_RULES, "--extend-per-file-ignores", TEST_IGNORES], []
    return (["--select", DEFAULT_RULES, "--line-length", DEFAULT_LINE_LENGTH, "--per-file-ignores", TEST_IGNORES],
            ["--line-length", DEFAULT_LINE_LENGTH])


def ruff(root: Path, rels: list[str], whole: bool) -> list[str]:
    """`ruff check --fix`, `ruff format`, then report what's left (format fixes long lines check flagged).

    Not whole (per edit): skip the rules that judge names across the file. Mid-write they are wrong and
    their fixes break code: an import added one Edit before its first use got deleted as unused (F401),
    and `Literal["a"]` written before `from typing import Literal` lost its quotes (UP037).
    """
    exe = runner(root, "ruff", allow_uvx=True)
    check_extra, format_extra = ruff_args(root, tool_table(root))
    # Whole: still never unquote by itself, the name in front may be the missing import (F821 says so).
    scope = ["--unfixable", "UP037"] if whole else ["--ignore", WHOLE_FILE_RULES]
    check = [*exe, "check", "--quiet", *check_extra, *scope]
    code, out = run([*check, "--fix", *rels], root)
    fcode, fout = run([*exe, "format", *format_extra, *rels], root)
    if code:
        code, out = run([*check, *rels], root)
    names = ", ".join(rels)
    problems = [f"ruff format failed on {names}:\n{fout}"] if fcode else []
    if code:
        problems.append(f"ruff check on {names} (safe fixes and formatting already applied; fix the rest by "
                        f"hand, never with `# noqa` or by loosening the config):\n{out}")
    return problems


def lint(root: Path, rels: list[str]) -> list[str]:
    """Per edit: ruff (without the whole-file rules) and declared dependencies on files of one project."""
    problems = ruff(root, rels, whole=False)
    undeclared = check_declared(root, rels)
    if undeclared:
        problems.append("Imported but not declared as a dependency (it works only because it happens to be "
                        "installed). Fix it now (python-backend skill, 'A missing module'):\n" + "\n".join(undeclared))
    return problems


def check_project(root: Path, rels: list[str], reported: set[str]) -> list[str]:
    """At Stop: the whole-file ruff rules, then import-linter and mypy (when configured), on one project."""
    tool = tool_table(root)
    problems = ruff(root, rels, whole=True) if rels else []
    names = ", ".join(rels)
    if "importlinter" in tool or (root / ".importlinter").is_file():
        code, out = run([*runner(root, "lint-imports", "import-linter"), "--no-cache"], root)
        if code:
            problems.append("import-linter contracts are broken (fix the design, don't loosen the contracts):\n"
                            + out)

    if "mypy" in tool or (root / "mypy.ini").is_file() or (root / ".mypy.ini").is_file():
        if not rels:
            return problems
        code, out = run([*runner(root, "mypy"), *rels], root)
        if code:
            out, missing = split_missing_modules(out, root)
            new = [m for m in missing if m not in reported]
            if new:
                reported.update(new)
                mods = ", ".join(f"`{m}`" for m in new)
                problems.append(
                    f"mypy can't find {mods}: the module is missing from the environment, not a type error. "
                    "Fix the environment now (python-backend skill, 'A missing module'): declared → install the "
                    "project's dependencies with its manager; undeclared and only used by tests/tooling → add it as "
                    "a dev dependency and install it; undeclared and imported by application code → ask the user. "
                    "This is reported once per session.")
            if re.search(r": error:", out):
                problems.append(f"mypy on {names} (no `# type: ignore` without asking the user):\n{out}")
    return problems


# --- declared dependencies: every third-party import must be declared, not just installed ---

REQ_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?")
DEV_FILE_HINTS = ("dev", "test", "lint", "doc")

# Runs inside the project's .venv: maps import names to distributions and expands the declared
# packages to everything they pull in, so a transitive dependency (pydantic via fastapi) isn't flagged.
ENV_PROBE = r'''
import json, re, sys, importlib.metadata as md
norm = lambda s: re.sub(r"[-_.]+", "-", s).lower()
inp = json.load(sys.stdin)
pd = {k: [norm(d) for d in v] for k, v in md.packages_distributions().items()}
def requires(name, extras):
    try:
        reqs = md.requires(name) or []
    except md.PackageNotFoundError:
        return []
    out = []
    for r in reqs:
        m = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", r)
        if not m:
            continue
        em = re.search(r"extra\s*==\s*['\"]([^'\"]+)['\"]", r)
        if em and norm(em.group(1)) not in extras:
            continue
        out.append(norm(m.group(0)))
    return out
def closure(declared):
    seen, stack = set(), [(n, set(e)) for n, e in declared]
    while stack:
        n, extras = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        stack += [(r, set()) for r in requires(n, extras)]
    return sorted(seen)
print(json.dumps({"pd": pd, "main": closure(inp["main"]), "all": closure(inp["main"] + inp["dev"])}))
'''


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_req(line: str) -> tuple[str, list[str]] | None:
    line = line.split("#", 1)[0].strip()
    if not line or line.startswith("-"):
        return None
    m = REQ_NAME.match(line)
    if not m:
        return None
    extras = [norm(e) for e in (m.group(2) or "").strip("[]").split(",") if e.strip()]
    return norm(m.group(1)), extras


def read_requirements(f: Path, seen: set[Path]) -> list[tuple[str, list[str]]]:
    if f in seen or not f.is_file():
        return []
    seen.add(f)
    out = []
    for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
        if m := re.match(r"^\s*-r\s+(\S+)", line):
            out += read_requirements(f.parent / m.group(1), seen)
        elif req := parse_req(line):
            out.append(req)
    return out


def declared_deps(root: Path) -> tuple[list, list] | None:
    """(main, dev) declared requirements, or None when the project declares nothing anywhere."""
    main: list = []
    dev: list = []
    found = False
    f = root / "pyproject.toml"
    if f.is_file():
        try:
            data = tomllib.loads(f.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            data = {}
        project = data.get("project", {})
        if "dependencies" in project or "optional-dependencies" in project or "dependency-groups" in data:
            found = True
        main += [r for d in project.get("dependencies", []) if (r := parse_req(d))]
        for group in [*project.get("optional-dependencies", {}).values(), *data.get("dependency-groups", {}).values()]:
            dev += [r for d in group if isinstance(d, str) and (r := parse_req(d))]
        poetry = data.get("tool", {}).get("poetry", {})
        if poetry.get("dependencies"):
            found = True
            main += [(norm(n), []) for n in poetry["dependencies"] if n.lower() != "python"]
            for g in poetry.get("group", {}).values():
                dev += [(norm(n), []) for n in g.get("dependencies", {})]
    for req in sorted(root.glob("*requirements*.txt")):
        found = True
        entries = read_requirements(req, set())
        (dev if any(h in req.stem.lower() for h in DEV_FILE_HINTS) else main).extend(entries)
    return (main, dev) if found else None


def venv_python(root: Path) -> str | None:
    for p in (root / ".venv" / "Scripts" / "python.exe", root / ".venv" / "bin" / "python"):
        if p.is_file():
            return str(p)
    return None


def third_party_imports(file: Path, root: Path) -> set[str]:
    try:
        tree = ast.parse(file.read_text(encoding="utf-8", errors="ignore"))
    except SyntaxError:
        return set()  # ruff already reports it
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    stdlib = set(sys.stdlib_module_names) | {"__future__"}
    return {n for n in names if n not in stdlib and not own_module(root, n) and n != file.stem}


def is_test_file(rel: str) -> bool:
    parts = rel.split("/")
    return bool({"tests", "test"} & set(parts)) or parts[-1].startswith("test_") or parts[-1] == "conftest.py"


def check_declared(root: Path, rels: list[str]) -> list[str]:
    """One line per import that is installed but not declared (needs the project's .venv to resolve names)."""
    deps = declared_deps(root)
    py = venv_python(root)
    if deps is None or py is None:
        return []  # nothing declared at all, or no environment to resolve names: the Stop hook covers it
    imports = {rel: third_party_imports(root / rel, root) for rel in rels}
    if not any(imports.values()):
        return []
    main, dev = deps
    p = subprocess.run([py, "-I", "-c", ENV_PROBE], input=json.dumps({"main": main, "dev": dev}), cwd=root,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if p.returncode:
        raise CantRun(f"couldn't inspect the project's .venv to check declared dependencies: {p.stderr[-300:]}")
    env = json.loads(p.stdout)
    main_ok, all_ok = set(env["main"]), set(env["all"])
    out = []
    for rel, mods in imports.items():
        test = is_test_file(rel)
        for mod in sorted(mods):
            dists = env["pd"].get(mod)
            if not dists:
                continue  # not installed: mypy / the Stop hook report it as missing
            if any(d in (all_ok if test else main_ok) for d in dists):
                continue
            pkg = dists[0]
            if test:
                out.append(f"- {rel} imports `{mod}` (package `{pkg}`): test-only, so add it as a dev "
                           "dependency (`uv add --dev`, or requirements-dev.txt), no need to ask.")
            elif pkg in all_ok:
                out.append(f"- {rel} imports `{mod}` (package `{pkg}`), declared only as a dev dependency but "
                           "application code needs it at runtime: ask the user before moving it to the main "
                           "dependencies.")
            else:
                out.append(f"- {rel} imports `{mod}` (package `{pkg}`): undeclared runtime dependency, ask the "
                           "user before adding it.")
    return out


MYPY_MISSING = re.compile(r'Cannot find implementation or library stub for module named "([\w.]+)"')


def split_missing_modules(out: str, root: Path) -> tuple[str, list[str]]:
    """Take third-party "module not found" errors out of mypy's output; the project's own modules stay as errors."""
    missing: list[str] = []
    kept = []
    for line in out.splitlines():
        m = MYPY_MISSING.search(line)
        if m and not own_module(root, m.group(1)):
            if m.group(1) not in missing:
                missing.append(m.group(1))
            continue
        if missing and (": note: Did you mean" in line or "running_mypy.html#missing-imports" in line):
            continue
        if line.startswith("Found ") and " error" in line:
            continue
        kept.append(line)
    return "\n".join(kept).strip(), missing


def own_module(root: Path, module: str) -> bool:
    top = module.split(".")[0]
    return any((base / top).is_dir() or (base / f"{top}.py").is_file() for base in (root, root / "src"))


def by_project(files: list[Path], data: dict, names: tuple[str, ...] = ()) -> dict[Path, list[str]]:
    """Group .py files (plus files with these exact names) by project root, as project-relative paths."""
    groups: dict[Path, list[str]] = {}
    for f in files:
        if (f.suffix in {".py", ".pyi"} or f.name in names) and f.is_file() and not SKIP_PARTS & set(f.parts):
            root = project_root(f, data)
            if root is not None:
                groups.setdefault(root, []).append(f.relative_to(root).as_posix())
    return {root: sorted(set(rels)) for root, rels in groups.items()}


def lint_by_project(files: list[Path], data: dict) -> list[str]:
    problems = []
    for root, rels in by_project(files, data).items():
        problems += lint(root, rels)
    return problems


def check_projects(files: list[Path], data: dict) -> list[str]:
    state = load_state(data)
    reported = set(state.get("reported_missing", []))
    problems = []
    for root, rels in by_project(files, data, PROJECT_FILES).items():
        problems += check_project(root, [r for r in rels if r.endswith((".py", ".pyi"))], reported)
    if reported != set(state.get("reported_missing", [])):
        save_state(data, {**load_state(data), "reported_missing": sorted(reported)})
    return problems


# --- state: when .py files were last checked, so shell edits are caught by modification time ---

def project_dir(data: dict) -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()


def state_file(data: dict) -> Path:
    sid = re.sub(r"[^\w-]", "_", str(data.get("session_id") or "default"))
    return STATE_DIR / f"{sid}.json"


def load_state(data: dict) -> dict:
    try:
        state = json.loads(state_file(data).read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(data: dict, state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state_file(data).write_text(json.dumps(state), encoding="utf-8")


def load_since(data: dict) -> float | None:
    try:
        return float(load_state(data)["since"])
    except (KeyError, ValueError, TypeError):
        return None


def save_since(data: dict, since: float) -> None:
    save_state(data, {**load_state(data), "since": since})


def changed_since(root: Path, since: float, names: tuple[str, ...] = ()) -> list[Path]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if name.endswith((".py", ".pyi")) or name in names:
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
        if not raw.endswith((".py", ".pyi")):
            return []
        file = Path(raw)
        if not file.is_absolute():
            file = Path(data.get("cwd") or ".") / file
        return lint_by_project([file.resolve()], data)
    if tool in SHELL_TOOLS:
        since = load_since(data)
        if since is None:  # not initialized (hook enabled mid-session): start tracking now
            save_since(data, time.time())
            return []
        files = changed_since(project_dir(data), since)
        problems = lint_by_project(files, data) if files else []
        save_since(data, time.time())  # after the fixes, so ruff's own rewrites aren't re-linted
        return problems
    return []


def init(data: dict) -> int:
    state, now = load_state(data), time.time()
    save_state(data, {**state, "since": state.get("since", now), "checked": state.get("checked", now)})
    return 0


def stop(data: dict) -> int:
    """Whole-project checks on what changed since the last clean run; block while they fail and progress."""
    # Its own clock: `since` (the shell lint's) moves after every shell command, so files written before the
    # last one would be skipped here. Not initialized (enabled or updated mid-session): check everything once.
    cutoff = float(load_state(data).get("checked", 0.0))
    files = changed_since(project_dir(data), cutoff, PROJECT_FILES)
    if not files:
        return 0
    started = time.time()
    problems = check_projects(files, data)
    if not problems:
        save_state(data, {k: v for k, v in {**load_state(data), "checked": started}.items() if k != "blocked"})
        return 0
    text = "\n\n".join(problems)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    state = load_state(data)
    if data.get("stop_hook_active") and state.get("blocked") == digest:
        save_state(data, {k: v for k, v in state.items() if k != "blocked"})  # no progress: allow, recheck next turn
        print(json.dumps({"systemMessage": "Python checks still fail and the last attempt changed nothing, so "
                                           "Claude was allowed to stop. Don't rely on these changes yet:\n\n" + text}))
        return 0
    save_state(data, {**state, "blocked": digest})
    print(json.dumps({"decision": "block", "reason": (
        "The project's Python checks fail after this turn's changes. Fix them before finishing (edit code with "
        "Edit/Write, not shell scripts). Never silence them: no `# type: ignore`, `# noqa`, `Any` to dodge a "
        "type, or loosened ruff/mypy/import-linter config without asking the user. If a failure isn't caused by your change, "
        "say so to the user instead.\n\n" + text)}))
    return 0


def fail(mode: str, data: dict, message: str) -> int:
    """Block with the message; at Stop only once in a row, so a broken tool can't keep Claude from stopping."""
    if mode == "stop" and data.get("stop_hook_active"):
        print(json.dumps({"systemMessage": message}))
        return 0
    print(message, file=sys.stderr)
    return 2


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "post"
    data: dict = {}
    try:
        data = json.load(sys.stdin)
        if mode == "init":
            return init(data)
        if mode == "stop":
            return stop(data)
        problems = check(data)
    except CantRun as exc:
        return fail(mode, data, f"python-backend hook can't validate this change: {exc}. Tell the user.")
    except subprocess.TimeoutExpired as exc:
        return fail(mode, data, f"python-backend hook timed out running `{' '.join(exc.cmd)}`. Tell the user.")
    except Exception as exc:  # fail closed
        return fail(mode, data, f"python-backend hook crashed ({type(exc).__name__}: {exc}). Tell the user the "
                                "hook is broken.")
    if problems:
        print("python-backend checks failed after this change. Fix them before moving on (edit code with "
              "Edit/Write, not shell scripts):\n\n" + "\n\n".join(problems), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
