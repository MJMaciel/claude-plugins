#!/usr/bin/env python3
"""Claude Code hooks for the `sdd` plugin.

  python sdd_hook.py pre  < hook_input.json   # PreToolUse on Write/Edit/MultiEdit/NotebookEdit
  python sdd_hook.py post < hook_input.json   # PostToolUse on the same tools

pre:
  - Writes to <project>/specs/*.md are validated (validate_spec.py); invalid ones are
    blocked (exit 2, errors on stderr).
  - Writes to other project files, when no spec has `status: in-progress` and the user
    hasn't already allowed it in this session, return permissionDecision "ask": Claude
    Code pauses the edit and asks the user whether to continue without a spec.
  - Writes to the project's CLAUDE.md (or .claude/CLAUDE.md) that leave a malformed
    `## Stack` section are blocked (exit 2). Files without that section pass.
  - Never gated: specs/, rfcs/, .claude/, CLAUDE.md, CLAUDE.local.md, files outside the project.
post:
  - A gated edit that actually ran means the user allowed it: remember that for the
    rest of the session so the question is asked once, not on every edit.

  - When the session transcript doesn't show the sdd skill yet, the edit is blocked (exit 2)
    with a message telling Claude to invoke the skill and size the change: the user is never
    interrupted. Once the skill was invoked, gated edits pass. Only when there is no transcript
    to read does it fall back to asking the user "continue without a spec?".

Any crash blocks (exit 2) with a message saying the hook is broken.
Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_spec import stack_section, status_of, validate, validate_stack  # noqa: E402

EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
STACK_FILES = {"claude.md", ".claude/claude.md"}  # relative to the project root
UNGATED_DIRS = {"specs", "rfcs", ".claude"}
UNGATED_FILES = {"claude.md", "claude.local.md"}
STATE_DIR = Path(tempfile.gettempdir()) / "claude-sdd"


def project_dir(data: dict) -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()


def target_path(data: dict, root: Path) -> Path | None:
    ti = data.get("tool_input") or {}
    raw = ti.get("file_path") or ti.get("notebook_path") or ""
    if not raw:
        return None
    p = Path(raw)
    if not p.is_absolute():
        p = Path(data.get("cwd") or root) / p
    return p.resolve()


def relative(p: Path, root: Path) -> Path | None:
    try:
        return p.relative_to(root)
    except ValueError:
        return None


def is_spec(rel: Path) -> bool:
    return len(rel.parts) == 2 and rel.parts[0] == "specs" and rel.suffix.lower() == ".md"


def is_gated(rel: Path) -> bool:
    if rel.parts and rel.parts[0] in UNGATED_DIRS:
        return False
    return rel.name.lower() not in UNGATED_FILES


def active_specs(root: Path) -> list[str]:
    out = []
    for f in sorted((root / "specs").glob("*.md")):
        try:
            if status_of(f.read_text(encoding="utf-8").replace("\r\n", "\n")) == "in-progress":
                out.append(f.name)
        except OSError:
            continue
    return out


def session_id(data: dict) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("session_id") or "unknown"))[:80]


def marker(data: dict) -> Path:
    return STATE_DIR / f"approved-{session_id(data)}"


def proposed_content(tool: str, ti: dict, fp: Path) -> str | None:
    """Content the file would have after the tool runs, or None if the tool will fail on its own."""
    if tool == "Write":
        return ti.get("content", "")
    current = fp.read_text(encoding="utf-8") if fp.is_file() else ""
    edits = ti.get("edits") if tool == "MultiEdit" else [ti]
    for e in edits or []:
        old, new = e.get("old_string", ""), e.get("new_string", "")
        if old == "" and current == "":
            current = new
            continue
        if old not in current:
            return None
        current = current.replace(old, new) if e.get("replace_all") else current.replace(old, new, 1)
    return current


def pre(data: dict) -> int:
    tool = data.get("tool_name", "")
    if tool not in EDIT_TOOLS:
        return 0
    root = project_dir(data)
    fp = target_path(data, root)
    rel = relative(fp, root) if fp else None
    if rel is None:
        return 0

    if is_spec(rel):
        if tool == "NotebookEdit":
            return 0
        text = proposed_content(tool, data.get("tool_input") or {}, fp)
        if text is None:
            return 0
        errors = validate(fp, text)
        if errors:
            print(f"Spec validation FAILED for {rel.as_posix()} ({len(errors)} error(s)):", file=sys.stderr)
            for e in errors:
                print(f"  - {e}", file=sys.stderr)
            print("The write was blocked and the file was NOT changed. Fix these and try again, "
                  "following assets/template.md of the sdd skill.", file=sys.stderr)
            return 2
        return 0

    if rel.as_posix().lower() in STACK_FILES and tool != "NotebookEdit":
        text = proposed_content(tool, data.get("tool_input") or {}, fp)
        stack = stack_section(text) if text is not None else None
        errors = validate_stack(stack) if stack is not None else []
        if errors:
            print(f"Stack validation FAILED for {rel.as_posix()} ({len(errors)} error(s)):", file=sys.stderr)
            for e in errors:
                print(f"  - {e}", file=sys.stderr)
            print("The write was blocked and the file was NOT changed. Fix the `## Stack` section "
                  "(format in step 2 of the sdd skill) and try again.", file=sys.stderr)
            return 2
        return 0

    if not is_gated(rel) or active_specs(root) or marker(data).exists():
        return 0
    if sdd_skill_used(data):  # the skill already sized the change and asked in the chat: don't ask twice
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        marker(data).touch()
        return 0
    if data.get("transcript_path") and Path(data["transcript_path"]).is_file():
        # Claude skipped sizing: send it back to the skill instead of interrupting the user.
        print(f"Blocked by the sdd spec guard: no spec is in progress and the sdd skill hasn't sized this change "
              f"yet. Invoke the sdd skill now (Skill tool, `sdd:sdd`) and size the change: small → retry this "
              f"edit of {rel.as_posix()} right away (no question to the user); medium or large → ask the user "
              f"spec-or-no-spec in the chat first. Don't work around this block.", file=sys.stderr)
        return 2

    # No transcript to check (unusual): fall back to asking the user once per session.
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": (
            f"No spec in specs/ is in progress. Continue editing {rel.as_posix()} without a spec? "
            "(Allowing it skips this question for the rest of the session.)"
        ),
    }}))
    return 0


def post(data: dict) -> int:
    if data.get("tool_name", "") not in EDIT_TOOLS:
        return 0
    root = project_dir(data)
    fp = target_path(data, root)
    rel = relative(fp, root) if fp else None
    if rel is None or is_spec(rel) or not is_gated(rel) or active_specs(root):
        return 0
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    marker(data).touch()
    return 0


def sdd_skill_used(data: dict) -> bool:
    """Whether this session's transcript shows the sdd skill was invoked (by Claude or as /sdd)."""
    path = data.get("transcript_path")
    if not path or not Path(path).is_file():
        return False
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            if "sdd" not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            content = (entry.get("message") or {}).get("content")
            if entry.get("type") == "user" and isinstance(content, str) and re.search(
                    r"<command-name>/(sdd:)?sdd</command-name>", content):
                return True
            if entry.get("type") == "assistant" and isinstance(content, list):
                for c in content:
                    if c.get("type") == "tool_use" and c.get("name") == "Skill" and \
                            str((c.get("input") or {}).get("skill", "")).split(":")[-1] == "sdd":
                        return True
    return False


def session(data: dict) -> int:
    """SessionStart: warn (never block) when a `done` spec lost the tests its criteria point to."""
    specs = project_dir(data) / "specs"
    if not specs.is_dir():
        return 0
    broken = []
    for f in sorted(specs.glob("*.md")):
        text = f.read_text(encoding="utf-8", errors="ignore")
        if status_of(text) != "done":
            continue
        for err in validate(f, text):
            if "no test file references" in err:
                refs = re.findall(r"`([\w.-]+:AC\d+)`", err)
                broken.append(f"specs/{f.name}: {', '.join(refs)}")
    if not broken:
        return 0
    lines = "\n".join(f"- {b}" for b in broken)
    print(json.dumps({
        "systemMessage": f"sdd: done specs whose acceptance criteria no longer have tests:\n{lines}",
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": (
                "sdd check at session start: these specs are `status: done` but no test references these "
                f"criteria any more (tests deleted or renamed):\n{lines}\n"
                "This is bookkeeping, not a decision for the user: the first time you change code in this session, "
                "whatever the request, also add `<slug>:AC<n>` to the docstring of the test that verifies each of "
                "these criteria, in the same turn and without asking or offering it as a follow-up. In a "
                "review-only turn, list it as something you'll fix with the first change. Never change the specs' "
                "status for it."),
        },
    }))
    return 0


def main(argv: list[str]) -> int:
    mode = argv[0] if argv else ""
    if mode == "session":  # informational: a crash must not get in the way of starting a session
        try:
            return session(json.load(sys.stdin))
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"systemMessage": f"sdd session check crashed ({type(exc).__name__}: {exc})."}))
            return 0
    try:
        data = json.load(sys.stdin)
        if mode == "pre":
            return pre(data)
        if mode == "post":
            return post(data)
        raise ValueError(f"unknown mode `{mode}` (expected pre, post or session)")
    except Exception as exc:  # noqa: BLE001  fail closed
        print(f"sdd hook crashed ({type(exc).__name__}: {exc}); the tool call was blocked. "
              "Tell the user the sdd plugin's hook is broken.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
