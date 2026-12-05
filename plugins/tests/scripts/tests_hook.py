#!/usr/bin/env python3
"""Hooks for the `tests` plugin: Claude can't stop while changed code has failing tests.

  python tests_hook.py init < hook_input.json   # SessionStart, UserPromptSubmit
  python tests_hook.py stop < hook_input.json   # Stop

This file holds the rules every language shares; `adapters/<runner>.py` holds what each test
runner does differently (see adapters/__init__.py for the interface).

init: remembers when the session started (once per session), so later changes are detected.
stop: for each adapter that applies to the project, if any of its files changed since its last
      passing run (by Edit, Bash, a formatter, anything: file modification times, not tool
      tracking), runs its tests. Any failure blocks stopping ({"decision": "block"}) and the
      output goes back to Claude. After 3 blocks in a row it lets Claude stop and warns the user
      instead, so a failure Claude can't fix doesn't loop forever.

Adapters that don't apply allow; in a mixed repo every adapter that applies runs. Tests that
exist but can't be run → block (counted, so it can't loop). A crash exits 2. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adapters import ADAPTERS, CantRun  # noqa: E402

STATE_DIR = Path(tempfile.gettempdir()) / "claude-tests"
SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache",
             ".ruff_cache", ".tox", "build", "dist", "coverage", ".next", ".turbo", ".claude"}
MAX_BLOCKS = 3
MAX_OUTPUT = 4000
TIMEOUT = 540
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def project_dir(data: dict) -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()


def state_file(data: dict) -> Path:
    sid = re.sub(r"[^\w-]", "_", str(data.get("session_id") or "default"))
    return STATE_DIR / f"{sid}.json"


def load(data: dict) -> dict:
    try:
        return json.loads(state_file(data).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(data: dict, state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state_file(data).write_text(json.dumps(state), encoding="utf-8")


def source_files(root: Path, extensions: set[str]) -> list[tuple[str, float]]:
    """(relative path, mtime) of every file with one of these extensions, skipping tool/build dirs."""
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if os.path.splitext(name)[1] in extensions:
                p = Path(dirpath) / name
                try:
                    files.append((p.relative_to(root).as_posix(), p.stat().st_mtime))
                except OSError:
                    continue
    return files


def init(data: dict) -> int:
    state = load(data)
    if "since" not in state:
        state["since"] = time.time()
        save(data, state)
    return 0


def run(adapter, root: Path) -> dict:
    """Run one adapter's tests. Returns {"ok", "summary"} or {"ok": False, "detail", "missing"}."""
    try:
        cmd = adapter.command(root)
    except CantRun as exc:
        return {"ok": False, "detail": f"{exc}. Tell the user.", "missing": exc.missing}
    shown = " ".join(cmd)
    env = {**os.environ, "CI": "1", "NO_COLOR": "1", "FORCE_COLOR": "0"}
    try:
        p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=TIMEOUT, env=env)
    except subprocess.TimeoutExpired:
        return {"ok": False, "detail": f"`{shown}` timed out after {TIMEOUT // 60} minutes.", "missing": None}
    except OSError as exc:
        return {"ok": False, "detail": f"`{shown}` can't be started ({exc}). Tell the user.", "missing": None}
    out = ANSI.sub("", p.stdout + p.stderr).strip()
    if adapter.passed(p.returncode, out):
        return {"ok": True, "summary": adapter.summary(out)}
    missing = adapter.missing_dependency(p.returncode, out)
    return {"ok": False, "detail": f"`{shown}` failed (exit {p.returncode}):\n{out[-MAX_OUTPUT:]}", "missing": missing}


def stop(data: dict) -> int:
    root = project_dir(data)
    state = load(data)
    since = state.get("since")
    if since is None:  # hook enabled mid-session: start tracking now
        return init(data)
    last_pass = state.get("passed", {})

    applicable = [a for a in ADAPTERS if a.applies(root)]
    if not applicable:
        return 0
    files = source_files(root, {ext for a in applicable for ext in a.EXTENSIONS})

    passed, failed = [], []
    new_pass = dict(last_pass)
    for adapter in applicable:
        cutoff = last_pass.get(adapter.NAME, since)
        changed = sorted(f for f, mtime in files if mtime > cutoff and os.path.splitext(f)[1] in adapter.EXTENSIONS)
        if not changed:
            continue
        started = time.time()
        result = run(adapter, root)
        if result["ok"]:
            new_pass[adapter.NAME] = started
            passed.append(f"{adapter.NAME}: {result['summary']}")
        else:
            failed.append((adapter, changed, result))

    if not failed:
        if passed:
            save(data, {"since": since, "passed": new_pass, "blocks": 0})
            print(json.dumps({"systemMessage": "Tests after code changes: " + "; ".join(passed)}))
        return 0
    return block(data, {**state, "passed": new_pass}, failed, passed)


def section(adapter, changed: list[str], result: dict) -> str:
    files = ", ".join(changed[:10]) + (" ..." if len(changed) > 10 else "")
    head = f"## {adapter.NAME} ({adapter.LANGUAGE} files changed: {files})"
    if result["missing"]:
        return (f"{head}\nThe tests could not run: `{result['missing']}` is missing from the environment the tests "
                f"ran in. This is an environment problem, not a test failure: don't change tests for it. "
                f"{adapter.MISSING_HINT} Then finish: the tests run again.\n\n{result['detail']}")
    return f"{head}\n{result['detail']}"


def block(data: dict, state: dict, failed: list, passed: list[str]) -> int:
    names = ", ".join(a.NAME for a, _, _ in failed)
    blocks = state.get("blocks", 0) + 1
    if blocks > MAX_BLOCKS:
        save(data, {**state, "blocks": 0})
        print(json.dumps({"systemMessage": f"Tests still fail ({names}) after {MAX_BLOCKS} attempts; Claude was "
                                           "allowed to stop. Check the tests before relying on these changes."}))
        return 0
    save(data, {**state, "blocks": blocks})
    also = f"\n\nAlready passing: {'; '.join(passed)}." if passed else ""
    body = "\n\n".join(section(a, changed, r) for a, changed, r in failed)
    print(json.dumps({"decision": "block", "reason": (
        f"Code changed and the tests don't pass ({names}). Fix them before finishing "
        f"(attempt {blocks}/{MAX_BLOCKS}). If a failure isn't caused by your change, say so to the user "
        f"with the failing test names instead of hiding it. Never skip, delete or loosen tests to get green."
        f"{also}\n\n{body}")}))
    return 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        data = json.load(sys.stdin)
        if mode == "init":
            return init(data)
        if mode == "stop":
            return stop(data)
        raise RuntimeError(f"unknown mode {mode!r}")
    except Exception as exc:  # fail closed
        print(f"tests hook can't validate the tests ({type(exc).__name__}: {exc}). Tell the user.",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
