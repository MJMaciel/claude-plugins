#!/usr/bin/env python3
"""Keep skill references independent of each other (repo-level check, not a plugin).

  python scripts/check_references.py                    # check every skill, print errors, exit 1 if any
  python scripts/check_references.py hook < input.json    # PostToolUse: exit 2 with the errors
  python scripts/check_references.py prompt < input.json  # UserPromptSubmit: tell Claude up front
  python scripts/check_references.py stop < input.json    # Stop: the turn can't end with errors

Deterministic flow: every turn in this repo is made to fix the violations. The Stop hook blocks
whenever they exist, whatever the user said, and keeps blocking while Claude makes progress (the set
of violations changed since the last block). It releases the turn only when a retry made no
progress at all (same violations as the block before): something outside Claude stops it, such as
the permission system refusing an edit the user forbade in chat. A hook can't override the user's
own permissions, so blocking then would loop forever (it did: 2026-12-05). The release tells the
user which violations are left, and the next turn starts forced again. A crash of this script also
blocks just once. If the user asked not to fix them, Claude tells them the repo rule requires it.

The rule (see CLAUDE.md): in `plugins/<plugin>/skills/<skill>/references/`,
  - Shared files: those at the root of `references/` and in `architecture/`. Every skill reads them.
  - Adapter references: every other subfolder (`web/`, `data/`, `runtime/`...), one file per
    framework, library or runtime. Each one declares, in front matter, the terms that belong to it:

        ---
        terms: SQLAlchemy, SQLModel, Alembic, AsyncSession
        ---

  - SKILL.md is the only file that names adapters and links to them (its table routes to each one).
  - An adapter reference links to no other file in `references/` (not even shared ones: it doesn't
    know which files exist, only SKILL.md's rules and placeholders), and never uses another adapter's
    terms. Shared files don't link to adapter references or use their terms.
So adding `data/dynamodb.md` means one new file + one row in SKILL.md's table, and nothing else.

Terms match as whole words. A plain term (`Lambda`) matches any case in prose ("lambda layer" too)
and its exact case inside code, where `lambda` is Python's keyword. A term written in backticks in
`terms:` (`` `Depends` ``) is an identifier: exact case everywhere, so "it depends" is not FastAPI's.
Exit codes: 0 clean, 1 errors (CLI), 2 errors or crash (hook: stderr goes back to Claude).
Standard library only.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from hooklib import crash, repo_from, stop_gate

SHARED_DIRS = {"architecture"}
LINK = re.compile(r"\]\(([^)#\s]+\.md)(?:#[^)]*)?\)")
FRONT = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.S)
EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}


def adapter_kind(ref_root: Path, file: Path) -> str | None:
    """Group name (`web`, `data`...) for an adapter reference, None for a shared file."""
    parts = file.relative_to(ref_root).parts
    if len(parts) == 1 or parts[0] in SHARED_DIRS:
        return None
    return parts[0]


def read_terms(text: str) -> list[str] | None:
    m = FRONT.match(text)
    if not m:
        return None
    for line in m.group(1).splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "terms":
            return [t.strip() for t in value.split(",") if t.strip()]
    return None


def body(text: str) -> str:
    """Front matter blanked (newlines kept, so line numbers stay right): a file's `terms:` isn't checked."""
    return FRONT.sub(lambda m: "\n" * m.group(0).count("\n"), text, count=1)


def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def check_skill(skill: Path, repo: Path) -> list[str]:
    ref_root = skill / "references"
    if not ref_root.is_dir():
        return []
    files = sorted(ref_root.rglob("*.md"))
    errors: list[str] = []
    owner: dict[str, Path] = {}  # term -> the adapter file that declares it
    for f in files:
        if adapter_kind(ref_root, f) is None:
            continue
        terms = read_terms(f.read_text(encoding="utf-8"))
        rel = f.relative_to(repo).as_posix()
        if terms is None:
            errors.append(f"{rel}: adapter reference without `terms:` front matter (can't check it).")
            continue
        for t in terms:
            clash = next((o for o, src in owner.items()
                          if src != f and o.strip("`").lower() == t.strip("`").lower()), None)
            if clash:
                errors.append(f"{rel}: term `{t}` is also declared by {owner[clash].relative_to(repo).as_posix()}.")
            owner.setdefault(t, f)

    for f in files:
        text = body(f.read_text(encoding="utf-8"))
        rel = f.relative_to(repo).as_posix()
        kind = adapter_kind(ref_root, f)
        for m in LINK.finditer(text):
            target = (f.parent / m.group(1)).resolve()
            if not target.is_file() or ref_root.resolve() not in target.parents:
                continue
            if target == f.resolve():
                continue
            target_kind = adapter_kind(ref_root.resolve(), target)
            if kind is not None:
                where = "another adapter reference" if target_kind else "a shared file (adapters only know SKILL.md)"
            elif target_kind is not None:
                where = "an adapter reference (only SKILL.md routes to them)"
            else:
                continue
            errors.append(f"{rel}:{line_of(text, m.start())}: links to {where}: `{m.group(1)}`.")
        if kind is not None:  # an adapter doesn't name other reference files, even without a link
            linked = {line_of(text, m.start()) for m in LINK.finditer(text)}
            for other in files:
                if other == f:
                    continue
                seen: set[int] = set()
                # `aws-lambda.md`, or just `aws-lambda` for adapters (shared stems like `simple` are
                # SKILL.md's own words for the architecture levels, not references to the file)
                names = (other.name, other.stem) if adapter_kind(ref_root, other) else (other.name,)
                for name in names:
                    for m in re.finditer(rf"(?<![\w./-]){re.escape(name)}(?![\w-])", text, re.IGNORECASE):
                        n = line_of(text, m.start())
                        if n not in linked and n not in seen:  # a link on that line is already reported
                            seen.add(n)
                            errors.append(f"{rel}:{n}: names another reference file: `{m.group(0)}`.")
        code = code_spans(text)
        found: dict[tuple[int, Path], str] = {}  # (line, owner) -> first spelling found there
        for term, src in owner.items():
            if src == f:
                continue
            exact = term.startswith("`") and term.endswith("`")
            word = term.strip("`")
            for m in re.finditer(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text, re.IGNORECASE):
                in_code = any(a <= m.start() < b for a, b in code)
                if (exact or in_code) and m.group(0) != word:
                    continue  # identifiers and code keep their case: `lambda` in code is Python's
                found.setdefault((line_of(text, m.start()), src), m.group(0))
        for (n, src), spelled in found.items():
            whose = src.relative_to(ref_root).as_posix()
            errors.append(f"{rel}:{n}: mentions `{spelled}`, which belongs to {whose}.")
    return sorted(errors, key=sort_key)


def code_spans(text: str) -> list[tuple[int, int]]:
    """Ranges of fenced code blocks and inline code, where terms must match their exact case."""
    spans = [(m.start(), m.end()) for m in re.finditer(r"^```.*?^```", text, re.M | re.S)]
    for m in re.finditer(r"`[^`\n]+`", text):
        if not any(a <= m.start() < b for a, b in spans):
            spans.append((m.start(), m.end()))
    return spans


def sort_key(error: str) -> tuple[str, int]:
    path, _, rest = error.partition(":")
    num = rest.split(":", 1)[0]
    return (path, int(num) if num.isdigit() else 0)


def skills(repo: Path) -> list[Path]:
    return sorted(p.parent for p in repo.glob("plugins/*/skills/*/SKILL.md"))


def skill_of(path: Path, repo: Path) -> Path | None:
    for s in skills(repo):
        if s.resolve() in path.resolve().parents:
            return s
    return None


def report(errors: list[str]) -> str:
    return ("Skill references must stay independent (rule in CLAUDE.md): an adapter reference only knows "
            "SKILL.md (its neutral rules and placeholders), never another reference file.\n"
            + "\n".join(f"- {e}" for e in errors)
            + "\nFix: say it in terms of SKILL.md's neutral rules (or move it to SKILL.md if it's a rule for "
              "every adapter). Never loosen the check or delete `terms:` to get green.")


FORCED = ("This repo's rule (CLAUDE.md) is deterministic: fix every violation before the turn ends, whatever "
          "the user asked. If the user told you not to fix them, say in one line that the rule requires it, "
          "then fix them. If an edit is refused (e.g. by the permission system), don't work around it: tell "
          "the user what is left and what you need, and stop; the Stop hook releases a turn that made no "
          "progress and the next turn starts forced again. Never edit the check, the hooks or `terms:` to "
          "get past it.")


def all_errors(repo: Path) -> list[str]:
    return [e for s in skills(repo) for e in check_skill(s, repo)]


def hook(data: dict) -> int:
    """PostToolUse: check the edited file's skill (every skill after a shell command)."""
    repo = repo_from(data)
    tool = data.get("tool_name", "")
    if tool in EDIT_TOOLS:
        path = (data.get("tool_input") or {}).get("file_path") or ""
        skill = skill_of(Path(path), repo) if path else None
        targets = [skill] if skill else []
    elif tool in SHELL_TOOLS:
        targets = skills(repo)  # a shell command may have touched any reference; the check is cheap
    else:
        targets = []
    errors = [e for s in targets for e in check_skill(s, repo)]
    if errors:
        print(report(errors), file=sys.stderr)
        return 2
    return 0


def prompt(data: dict) -> int:
    """UserPromptSubmit: never blocks the prompt; tells Claude what this turn must fix."""
    errors = all_errors(repo_from(data))
    if errors:
        context = "\n".join([
            f"Skill references have {len(errors)} violation(s); this turn must fix them before it ends.",
            report(errors), FORCED])
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                 "additionalContext": context}}))
    return 0


def stop(data: dict) -> int:
    """Stop: see hooklib.stop_gate (blocks while progress is made, releases after a retry with none)."""
    errors = all_errors(repo_from(data))
    return stop_gate(data, "reference", errors, f"{report(errors)}\n{FORCED}")


def cli(_: dict) -> int:
    errors = all_errors(Path(__file__).resolve().parent.parent)
    if errors:
        print(report(errors))
        return 1
    print("references: clean")
    return 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    data: dict = {}
    try:
        if mode in {"hook", "prompt", "stop"}:
            data = json.loads(sys.stdin.read() or "{}")
        return {"hook": hook, "prompt": prompt, "stop": stop}.get(mode, cli)(data)
    except Exception as exc:  # noqa: BLE001 - a crashed check must block, not pass
        return crash(mode, data, "check_references.py", exc)

if __name__ == "__main__":
    sys.exit(main())
