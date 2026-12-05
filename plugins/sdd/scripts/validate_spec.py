#!/usr/bin/env python3
"""Deterministic structural validator for specs written with the `sdd` skill.

Usage:
  python validate_spec.py specs/my-feature.md [more.md ...]   # CLI: exit 1 on errors

The hook entry point lives in sdd_hook.py, which imports `validate` from here.
It checks structure, not quality: front matter status, sections and their order,
numbered acceptance criteria, task checklist, length, placeholders, file name.
On `status: done` it also requires every criterion not marked *(manual)* to be
referenced as `<spec-slug>:AC<n>` in some test file of the project.
Standard library only.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

# H2 sections in required order: (key, heading, required)
SECTIONS = [
    ("context", "context", True),
    ("criteria", "acceptance criteria", True),
    ("tasks", "tasks", True),
    ("notes", "notes", False),
]
STATUSES = ("draft", "in-progress", "done")

MAX_WORDS = 500          # whole spec, ~1 page
CONTEXT_MAX_WORDS = 120  # 3-5 lines
MAX_CRITERIA = 8         # more than this: split the feature
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
FRONT_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*(\n|\Z)", re.S)
CRITERION_RE = re.compile(r"^\s*[-*]\s+\*\*AC(\d+):\*\*\s+\S")
MANUAL_RE = re.compile(r"\*\(manual\)\*|\(\*manual\*\)|_\(manual\)_", re.I)
TASK_RE = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+\S")

# Test files searched for `<slug>:AC<n>` references when a spec is marked done.
TEST_FILE_RE = re.compile(r"(^test_.*|.*_test\.\w+$|.*\.(test|spec)\.\w+$|^test.*\.\w+$)", re.I)
TEST_DIRS = {"tests", "test", "__tests__", "spec", "e2e"}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", ".mypy_cache", ".pytest_cache",
             ".ruff_cache", ".tox", "dist", "build", ".terraform", "specs", "rfcs", ".claude"}
MAX_TEST_FILE_BYTES = 1_000_000

# `## Stack` section of CLAUDE.md: these keys first, in this order; extra keys may follow.
STACK_KEYS = ["Language", "Framework", "Architecture", "Data", "Tests", "Lint/format", "Infra"]
STACK_LINE_RE = re.compile(r"^- \*\*([^*]+?):\*\*\s+\S")
STACK_MAX_LINES = 15


def strip_code(text: str) -> str:
    """Remove fenced code blocks and inline code (keeps line count)."""
    text = re.sub(r"```.*?```", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"`[^`\n]*`", "``", text)


def words(text: str) -> int:
    return len(re.findall(r"\w+", strip_code(text)))


def parse_front_matter(text: str) -> tuple[dict[str, str] | None, str]:
    m = FRONT_RE.match(text)
    if not m:
        return None, text
    meta = {}
    for line in m.group(1).split("\n"):
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.split("#", 1)[0].strip()
    return meta, text[m.end():]


def status_of(text: str) -> str | None:
    meta, _ = parse_front_matter(text)
    return (meta or {}).get("status")


def split_h2(text: str):
    """Return (preamble, [(heading, body, line_no)]) splitting on '## ' outside code."""
    in_code = False
    preamble, sections, current = [], [], None
    for i, line in enumerate(text.split("\n"), 1):
        if line.strip().startswith("```"):
            in_code = not in_code
        if not in_code and line.startswith("## "):
            current = [line[3:].strip(), [], i]
            sections.append(current)
            continue
        (current[1] if current else preamble).append(line)
    return "\n".join(preamble), [(h, "\n".join(b), n) for h, b, n in sections]


def list_items(body: str) -> list[str]:
    return [l for l in strip_code(body).split("\n") if re.match(r"^\s*(?:[-*]|\d+\.)\s+", l)]


def test_text(root: Path) -> str:
    """Concatenated contents of the project's test files."""
    chunks = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        in_test_dir = bool(TEST_DIRS & set(Path(dirpath).relative_to(root).parts))
        for name in filenames:
            if not (in_test_dir or TEST_FILE_RE.match(name)):
                continue
            f = Path(dirpath) / name
            try:
                if f.stat().st_size <= MAX_TEST_FILE_BYTES:
                    chunks.append(f.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                continue
    return "\n".join(chunks)


def stack_section(claude_md: str) -> str | None:
    """Body of the `## Stack` section of a CLAUDE.md text, or None if there is none."""
    _, sections = split_h2(claude_md.replace("\r\n", "\n"))
    return next((b for h, b, _ in sections if h.strip().lower() == "stack"), None)


def validate_stack(body: str) -> list[str]:
    """Format errors of a `## Stack` section body: fixed keys, in order, one `- **Key:** value` line each."""
    errors: list[str] = []
    lines = [l.rstrip() for l in strip_code(body).split("\n") if l.strip()]
    keys = []
    for line in lines:
        m = STACK_LINE_RE.match(line)
        if not m:
            errors.append(f"Stack line `{line.strip()[:60]}` must look like `- **Key:** value`.")
            continue
        key = m.group(1).strip()
        if key in keys:
            errors.append(f"Stack key `{key}` appears twice.")
        keys.append(key)
    fixed = keys[: len(STACK_KEYS)]
    if fixed != STACK_KEYS:
        missing = [k for k in STACK_KEYS if k not in keys]
        detail = f" Missing: {', '.join(missing)}." if missing else ""
        errors.append(f"Stack must start with these keys, in this order: {', '.join(STACK_KEYS)}. "
                      f"Use `none` when one doesn't apply; extra keys go after them.{detail}")
    if len(lines) > STACK_MAX_LINES:
        errors.append(f"Stack has {len(lines)} lines; keep it under {STACK_MAX_LINES}.")
    return errors


def check_stack(root: Path) -> str | None:
    """Error message if the project's CLAUDE.md has no complete `## Stack` section, else None."""
    for f in (root / "CLAUDE.md", root / ".claude" / "CLAUDE.md"):
        if not f.is_file():
            continue
        stack = stack_section(f.read_text(encoding="utf-8", errors="ignore"))
        if stack is None:
            continue
        if not stack.strip():
            return f"The `## Stack` section in {f.name} is empty. Fill it before starting (sdd skill, step 2)."
        fmt = validate_stack(stack)
        if fmt:
            return f"The `## Stack` section in {f.name} is malformed: " + " ".join(fmt)
        if re.search(r"\bTBD\b", stack):
            return (f"The `## Stack` section in {f.name} still has `TBD` items. Get the user's answer and "
                    "replace them before starting.")
        return None
    return ("The project has no `## Stack` section in CLAUDE.md. Write it before starting: detect what you can, "
            "mark the rest `TBD: <proposal>` and ask the user (sdd skill, step 2).")


def validate(path: Path, text: str | None = None) -> list[str]:
    errors: list[str] = []
    E = errors.append

    if path.parent.name != "specs":
        E(f"Specs must live directly inside a `specs/` folder (found `{path.parent.name}/`).")
    if not SLUG_RE.match(path.name):
        E(f"File name `{path.name}` must be lowercase kebab-case ASCII, e.g. `order-lookup-endpoint.md`.")
    elif re.match(r"^\d", path.name):
        E(f"File name `{path.name}` must not start with a number prefix.")

    if text is None:
        text = path.read_text(encoding="utf-8")
    text = text.replace("\r\n", "\n")

    meta, body = parse_front_matter(text)
    if meta is None:
        E("Missing front matter: the file must start with `---`, `status: draft`, `---`.")
        status = None
    else:
        status = meta.get("status")
        if status not in STATUSES:
            E(f"Front matter `status` is `{status}`; it must be one of: {', '.join(STATUSES)}.")

    preamble, sections = split_h2(body)
    if not re.search(r"^# \S", preamble, flags=re.M):
        E("Missing H1 title `# <Feature title>` right after the front matter.")
    rfc = re.search(r"^\*\*RFC:\*\*\s*(.*)$", preamble, flags=re.M)
    if rfc and not rfc.group(1).strip():
        E("`**RFC:**` line is empty; link the RFC or remove the line.")

    found: dict[str, tuple[str, str, int]] = {}
    order: list[str] = []
    for heading, sbody, line in sections:
        key = next((k for k, name, _ in SECTIONS if heading.strip().lower() == name), None)
        if key is None:
            E(f"Line {line}: unexpected section `## {heading}`. Allowed: Context, Acceptance criteria, "
              "Tasks, Notes (optional). Put extra material in Notes or in an RFC.")
            continue
        if key in found:
            E(f"Line {line}: section `## {heading}` appears twice.")
            continue
        found[key] = (heading, sbody, line)
        order.append(key)
        if not sbody.strip():
            E(f"Line {line}: section `## {heading}` is empty. Remove optional sections instead of leaving them empty.")
    for key, name, required in SECTIONS:
        if required and key not in found:
            E(f"Missing required section `## {name.capitalize()}`.")
    expected = [k for k, _, _ in SECTIONS if k in found]
    if order != expected:
        E("Sections are out of order. Expected: Context → Acceptance criteria → Tasks → Notes.")

    if "context" in found:
        n = words(found["context"][1])
        if n > CONTEXT_MAX_WORDS:
            E(f"Context has {n} words; keep it under {CONTEXT_MAX_WORDS} (3-5 lines).")

    if "criteria" in found:
        items = list_items(found["criteria"][1])
        nums, automated = [], []
        for item in items:
            m = CRITERION_RE.match(item)
            if not m:
                E(f"Criterion `{item.strip()[:60]}` must look like `- **AC1:** <observable behavior>`.")
            else:
                nums.append(int(m.group(1)))
                if not MANUAL_RE.search(item):
                    automated.append(int(m.group(1)))
        if not items:
            E("`Acceptance criteria` needs at least one `- **AC1:** ...` bullet.")
        if nums and nums != list(range(1, len(nums) + 1)):
            E(f"Criteria must be numbered AC1, AC2, ... in order without gaps "
              f"(found {', '.join(f'AC{n}' for n in nums)}).")
        if len(items) > MAX_CRITERIA:
            E(f"{len(items)} acceptance criteria; more than {MAX_CRITERIA} means the feature should be split.")
        if status == "done" and automated:
            slug = path.stem
            tests = test_text(path.resolve().parent.parent)
            missing = [n for n in automated if not re.search(rf"\b{re.escape(slug)}:AC{n}\b", tests)]
            if missing:
                refs = ", ".join(f"`{slug}:AC{n}`" for n in missing)
                E(f"`status: done` but no test file references {refs}. Add a test for each one (write the "
                  "reference in its docstring or a comment), or mark the criterion `*(manual)*` if no automated "
                  "test can verify it.")

    if "tasks" in found:
        items = list_items(found["tasks"][1])
        boxes = []
        for item in items:
            m = TASK_RE.match(item)
            if not m:
                E(f"Task `{item.strip()[:60]}` must be a checklist item: `- [ ] <step>`.")
            elif item.startswith((" ", "\t")):
                E(f"Task `{item.strip()[:60]}` is nested; keep tasks flat (no sub-tasks).")
            else:
                boxes.append(m.group(1) != " ")
        if not items:
            E("`Tasks` needs at least one `- [ ] <step>` item.")
        if status == "done" and boxes and not all(boxes):
            E("`status: done` but some tasks are not ticked. Tick them, or keep the spec in-progress.")

    # The spec is written on top of the stack, so the stack must be settled first, even for drafts.
    stack_error = check_stack(path.resolve().parent.parent)
    if stack_error:
        E(stack_error + " No spec can be written until the Stack is settled.")

    prose = strip_code(body)
    for m in re.finditer(r"<([A-Za-z][^<>\n]*)>", prose):
        tag = m.group(1).strip().lower().rstrip("/").split()[0]
        if tag not in {"br", "details", "summary", "sub", "sup", "kbd"}:
            E(f"Template placeholder left: `<{m.group(1)}>`.")

    n = words(body)
    if n > MAX_WORDS:
        E(f"Spec has {n} words; the limit is {MAX_WORDS} (~1 page). Cut prose first; "
          "if it really needs more, split the feature or write an RFC.")

    return errors


def main(argv: list[str]) -> int:
    paths = [a for a in argv if not a.startswith("--")]
    if not paths:
        print(__doc__)
        return 1
    failed = False
    for p in paths:
        if not Path(p).is_file():
            print(f"Spec validation FAILED: file not found: {p}")
            failed = True
            continue
        errors = validate(Path(p))
        if errors:
            print(f"Spec validation FAILED for {p} ({len(errors)} error(s)):")
            for e in errors:
                print(f"  - {e}")
            failed = True
        else:
            print(f"Spec validation passed for {p}.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
