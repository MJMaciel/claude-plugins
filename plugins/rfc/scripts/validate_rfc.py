#!/usr/bin/env python3
"""Deterministic structural validator for RFCs written with the `rfc` skill.

Usage:
  python validate_rfc.py rfcs/my-rfc.md [more.md ...]   # CLI: exit 1 on errors
  python validate_rfc.py --hook < hook_input.json       # Claude Code hook: exit 2 on errors

It checks structure, not quality: required sections and their order, metadata,
tables, diagrams, alternatives, placeholders, file naming. Errors block; warnings
are only reported. English and Spanish headings (the skill's glossary) are accepted.
Standard library only.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

# --- Rules -------------------------------------------------------------------

# H2 sections in required order. key -> accepted headings (lowercased).
SECTIONS = [
    ("summary", {"summary", "resumen"}, True),
    ("context", {"context and problem", "contexto y problema"}, True),
    ("goals", {"goals and out of scope", "objetivos y fuera de alcance"}, True),
    ("solution", {"proposed solution", "solución propuesta", "solucion propuesta"}, True),
    ("alternatives", {"alternatives considered", "alternativas consideradas"}, True),
    ("risks", {"risks and mitigations", "riesgos y mitigaciones"}, True),
    ("plan", {"implementation plan", "plan de implementación", "plan de implementacion"}, False),
    ("questions", {"open questions", "preguntas abiertas"}, False),
    ("references", {"references", "referencias"}, False),
]

META_FIELDS = [
    ({"status", "estado"}, "Status"),
    ({"author", "autor"}, "Author"),
    ({"date", "fecha"}, "Date"),
    ({"reviewers", "revisores"}, "Reviewers"),
    ({"related", "relacionados"}, "Related"),
]
STATUSES = {
    "draft", "in review", "accepted", "rejected", "superseded",
    "borrador", "en revisión", "en revision", "aceptado", "rechazado", "reemplazado",
}
LEVELS = ("low", "medium", "high", "baja", "media", "alta", "bajo", "medio", "alto")

GOALS_LABELS = ({"goals", "objetivos"}, {"out of scope", "fuera de alcance"})
WHY_REJECTED = ("**why rejected:**", "**por qué se descarta:**", "**por que se descarta:**")
DO_NOTHING = ("do nothing", "no hacer nada")
CRITERION = {"criterion", "criteria", "criterio", "criterios"}
RISK_HEADER = [{"risk", "riesgo"}, {"likelihood", "probabilidad"}, {"impact", "impacto"}, {"mitigation", "mitigación", "mitigacion"}]
PLAN_HEADER = [{"phase", "fase"}, {"scope", "alcance"}, {"exit criteria", "criterio de salida", "criterios de salida"}]
ROLLBACK = ("**rollback:**",)
BLOCKED_ON = ("**blocked on:**", "**bloqueada por:**")
# An open question must be blocked on missing information, not postponed: deferred items belong in "Out of scope".
DEFERRAL = re.compile(r"\b(defer(red|ring)?|postpone[ds]?|out of scope|not until|fuera de alcance|"
                      r"posterga(da|do|r)?|diferid[ao]|hasta que)\b", re.I)

SUMMARY_MAX_WORDS = 120
DOC_MAX_WORDS_WARN = 2200          # ~3 pages of prose; tables/code excluded
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
ALLOWED_HTML = {"br", "br/", "details", "summary", "sub", "sup", "kbd"}


# --- Parsing helpers -----------------------------------------------------------

def strip_code(text: str) -> str:
    """Remove fenced code blocks and inline code (keeps line count)."""
    text = re.sub(r"```.*?```", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"`[^`\n]*`", "``", text)


def split_h2(text: str):
    """Return (preamble, [(heading, body, line_no)]) splitting on '## ' outside code."""
    lines = text.split("\n")
    in_code = False
    preamble, sections, current = [], [], None
    for i, line in enumerate(lines, 1):
        if line.strip().startswith("```"):
            in_code = not in_code
        if not in_code and line.startswith("## "):
            current = [line[3:].strip(), [], i]
            sections.append(current)
            continue
        (current[1] if current else preamble).append(line)
    return "\n".join(preamble), [(h, "\n".join(b), n) for h, b, n in sections]


def norm_heading(h: str) -> str:
    h = re.sub(r"\*.*?\*", "", h)            # drop "*(optional)*"
    h = re.sub(r"^\d+(\.\d+)*\.?\s*", "", h)  # drop "1. " numbering
    return h.strip().lower()


def tables(body: str):
    """Yield tables as list of rows (list of cells), from markdown outside code."""
    rows, out = [], []
    for line in strip_code(body).split("\n"):
        s = line.strip()
        if s.startswith("|") and s.endswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                rows.append(cells)
        elif rows:
            out.append(rows)
            rows = []
    if rows:
        out.append(rows)
    return out


def bullets(body: str) -> int:
    return len(re.findall(r"^\s*(?:[-*]|\d+\.)\s+\S", strip_code(body), flags=re.M))


def words(text: str) -> int:
    t = strip_code(text)
    t = "\n".join(l for l in t.split("\n") if not l.strip().startswith("|"))
    return len(re.findall(r"\w+", t))


def has_content(body: str) -> bool:
    return bool(re.sub(r"^-{3,}\s*$", "", body, flags=re.M).strip())


# --- Validation ----------------------------------------------------------------

def validate(path: Path, text: str | None = None) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    E, W = errors.append, warnings.append

    # File naming
    if path.parent.name != "rfcs":
        E(f"File must live in an `rfcs/` folder (found `{path.parent.name}/`).")
    if not SLUG_RE.match(path.name):
        E(f"File name `{path.name}` must be lowercase kebab-case ASCII, e.g. `migrate-auth-to-jwt.md`.")
    elif re.match(r"^\d", path.name):
        E(f"File name `{path.name}` must not start with a number prefix.")

    if text is None:
        text = path.read_text(encoding="utf-8")
    preamble, sections = split_h2(text)

    # Title
    m = re.search(r"^# (.+)$", preamble, flags=re.M)
    if not m:
        E("Missing H1 title `# RFC: <title>`.")
    elif not re.match(r"^RFC:\s+\S", m.group(1)):
        E(f"Title must be `# RFC: <title>` with no number (found `# {m.group(1)}`).")

    # Metadata table
    meta_tables = tables(preamble)
    if not meta_tables:
        E("Missing metadata table (Status, Author, Date, Reviewers, Related) under the title.")
    else:
        meta = {r[0].lower(): (r[1] if len(r) > 1 else "") for r in meta_tables[0][1:]}
        for keys, label in META_FIELDS:
            val = next((meta[k] for k in keys if k in meta), None)
            if val is None:
                E(f"Metadata table is missing the `{label}` row.")
            elif not val.strip():
                E(f"Metadata `{label}` is empty (use TBD if unknown).")
        status = next((meta[k] for k in ("status", "estado") if k in meta), "")
        if status and status.strip().lower() not in STATUSES:
            E(f"Status `{status}` must be exactly one of: Draft, In review, Accepted, Rejected, Superseded.")
        date = next((meta[k] for k in ("date", "fecha") if k in meta), "")
        if date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date.strip()):
            E(f"Date `{date}` must be YYYY-MM-DD.")

    # Sections: known, ordered, required, non-empty
    found: dict[str, tuple[str, str, int]] = {}
    order: list[str] = []
    for heading, body, line in sections:
        if re.match(r"^\d", heading.strip()):
            E(f"Line {line}: don't number section headings (`## {heading}`).")
        key = next((k for k, names, _ in SECTIONS if norm_heading(heading) in names), None)
        if key is None:
            E(f"Line {line}: unexpected section `## {heading}`. Use only the template's sections; "
              "put extra material under `### ` subsections of an existing one.")
            continue
        if key in found:
            E(f"Line {line}: section `## {heading}` appears twice.")
            continue
        found[key] = (heading, body, line)
        order.append(key)
        if not has_content(body):
            E(f"Line {line}: section `## {heading}` is empty. Remove optional sections instead of leaving them empty.")
    for key, names, required in SECTIONS:
        if required and key not in found:
            E(f"Missing required section `## {_display(key)}`.")
    expected = [k for k, _, _ in SECTIONS if k in found]
    if order != expected:
        E("Sections are out of order. Expected: " + " → ".join(_display(k) for k in expected) + ".")

    # Section-specific checks
    if "summary" in found:
        n = words(found["summary"][1])
        if n > SUMMARY_MAX_WORDS:
            E(f"Summary has {n} words; keep it under {SUMMARY_MAX_WORDS} (2–4 sentences).")

    if "goals" in found:
        body = found["goals"][1].lower()
        for labels, label in ((GOALS_LABELS[0], "Goals"), (GOALS_LABELS[1], "Out of scope")):
            if not any(f"**{l}**" in body for l in labels):
                E(f"`Goals and out of scope` must contain a bold `**{label}**` list.")
        if bullets(found["goals"][1]) < 2:
            E("`Goals and out of scope` needs at least one bullet under each list.")

    if "solution" in found and "```mermaid" not in found["solution"][1]:
        E("`Proposed solution` must include at least one ```mermaid diagram.")
    if "```mermaid" not in text:
        E("The RFC has no ```mermaid diagram.")
    for i, block in enumerate(re.findall(r"```mermaid\n(.*?)```", text, flags=re.S), 1):
        first = block.strip().split("\n", 1)[0].strip() if block.strip() else ""
        if not re.match(r"^(flowchart|graph|sequenceDiagram|stateDiagram(-v2)?|erDiagram|gantt|classDiagram)\b", first):
            E(f"Mermaid diagram #{i} has an unknown or missing diagram type (`{first}`).")
    if re.search(r"^```\s*\n[^`]*[│├└▶─]", text, flags=re.M):
        W("Found an ASCII-art diagram; prefer Mermaid.")

    if "alternatives" in found:
        body = found["alternatives"][1]
        alts = re.findall(r"^### (.+)$", strip_code(body), flags=re.M)
        if len(alts) < 2:
            E(f"`Alternatives considered` needs at least 2 `### Alt. N: <name>` subsections (found {len(alts)}).")
        for name in alts:
            if not re.match(r"^Alt\.\s*\d+:\s*\S", name):
                E(f"Alternative heading `### {name}` must be `### Alt. N: <name>`.")
        chunks = re.split(r"^### .+$", body, flags=re.M)[1:]
        for name, chunk in zip(alts, chunks):
            if not any(w in chunk.lower() for w in WHY_REJECTED):
                E(f"Alternative `{name}` has no `**Why rejected:**` line.")
        tbls = tables(body)
        if not tbls or tbls[0][0][0].lower() not in CRITERION:
            E("`Alternatives considered` must start with a comparison table whose first column is `Criterion`.")
        else:
            header = tbls[0][0]
            if len(header) != len(alts) + 2:
                E(f"Comparison table has {len(header) - 1} option columns but there are {len(alts)} alternatives "
                  "+ the proposal; every option must be a column.")
            if not header[1].lower().startswith(("proposal", "propuesta")):
                E("The comparison table's second column must be the proposal (`Proposal: <name>`).")
            if len(tbls[0]) < 3:
                E("Comparison table needs at least 2 criteria rows.")
            for row in tbls[0][1:]:
                if any(not c for c in row[1:]):
                    E(f"Comparison table row `{row[0]}` has empty cells; every option must be scored on every criterion.")
        if not any(d in body.lower() for d in DO_NOTHING):
            W("No `Do nothing` alternative. Add it unless it truly makes no sense here.")

    if "risks" in found:
        tbls = tables(found["risks"][1])
        if not tbls or not _header_matches(tbls[0][0], RISK_HEADER):
            E("`Risks and mitigations` must be a table: Risk | Likelihood | Impact | Mitigation.")
        else:
            if len(tbls[0]) < 2:
                E("Risk table has no rows.")
            for row in tbls[0][1:]:
                for col, label in ((1, "Likelihood"), (2, "Impact")):
                    v = row[col].lower() if len(row) > col else ""
                    if not v.startswith(LEVELS):
                        E(f"Risk `{row[0]}`: {label} `{row[col] if len(row) > col else ''}` must start with Low/Medium/High.")
                if len(row) < 4 or not row[3]:
                    E(f"Risk `{row[0]}` has no mitigation.")

    if "plan" in found:
        body = found["plan"][1]
        tbls = tables(body)
        if not tbls or not _header_matches(tbls[0][0], PLAN_HEADER):
            E("`Implementation plan` must be a table: Phase | Scope | Exit criteria.")
        if not any(r in body.lower() for r in ROLLBACK):
            E("`Implementation plan` must include a `**Rollback:**` line.")

    if "questions" in found:
        items = re.findall(r"^[-*]\s+(.+(?:\n(?![-*]\s)(?!-{3,}).+)*)", strip_code(found["questions"][1]), flags=re.M)
        if not items:
            E("`Open questions` must be a bullet list; drop the section if there are none.")
        for item in items:
            short = item[:70].strip()
            if not any(w in item.lower() for w in BLOCKED_ON):
                E(f"Open question `{short}…` has no `**Blocked on:**` naming the missing information. "
                  "If the user can answer it now, ask instead of leaving it open.")
            m = DEFERRAL.search(item)
            if m:
                E(f"Open question `{short}…` is a deferral (`{m.group(0)}`), not missing information. "
                  "Deferred items are decisions: move it to `Out of scope` with its condition, or drop it if it's already there.")

    # Leftover placeholders / filler
    prose = strip_code(text)
    for m in re.finditer(r"<([A-Za-z][^<>\n]*)>", prose):
        tag = m.group(1).strip().lower().split()[0]
        if tag.rstrip("/") not in ALLOWED_HTML and tag not in ALLOWED_HTML:
            E(f"Line {prose[: m.start()].count(chr(10)) + 1}: template placeholder left: `<{m.group(1)}>`.")
    for m in re.finditer(r"(?<![\w/])N/A(?![\w/])", prose):
        E(f"Line {prose[: m.start()].count(chr(10)) + 1}: `N/A` found; remove the section or fill it.")

    n = words(text)
    if n > DOC_MAX_WORDS_WARN:
        W(f"Document has ~{n} words of prose (excluding tables and code); aim for 1–3 pages.")

    return errors, warnings


def _header_matches(header: list[str], expected: list[set[str]]) -> bool:
    h = [c.lower() for c in header]
    return len(h) >= len(expected) and all(h[i] in opts for i, opts in enumerate(expected))


def _display(key: str) -> str:
    return {
        "summary": "Summary", "context": "Context and problem", "goals": "Goals and out of scope",
        "solution": "Proposed solution", "alternatives": "Alternatives considered",
        "risks": "Risks and mitigations", "plan": "Implementation plan",
        "questions": "Open questions", "references": "References",
    }[key]


# --- Entry points ----------------------------------------------------------------

def report(path: Path, errors: list[str], warnings: list[str], out) -> None:
    if errors:
        print(f"RFC validation FAILED for {path} ({len(errors)} error(s)):", file=out)
        for e in errors:
            print(f"  - {e}", file=out)
    else:
        print(f"RFC validation passed for {path}.", file=out)
    for w in warnings:
        print(f"  ! warning: {w}", file=out)


def is_rfc_path(p: str) -> bool:
    return in_rfcs_dir(p) and p.lower().endswith(".md")


def in_rfcs_dir(p: str) -> bool:
    parts = Path(p.replace("\\", "/")).parts
    return len(parts) >= 2 and parts[-2] == "rfcs"


# --- RFC session marker --------------------------------------------------------------
# The skill-scoped guard (rfc_guard.py) only runs once the rfc skill is invoked. It leaves a
# per-session marker so this plugin-level hook can tell RFC sessions from every other session.
RFC_STATE_DIR = Path(tempfile.gettempdir()) / "claude-rfc"


def _sid(data: dict) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("session_id") or ""))[:80]


def mark_rfc_session(data: dict) -> None:
    sid = _sid(data)
    if not sid:
        return
    try:
        RFC_STATE_DIR.mkdir(parents=True, exist_ok=True)
        (RFC_STATE_DIR / f"active-{sid}").touch()
    except OSError:
        pass


def is_rfc_session(data: dict) -> bool:
    sid = _sid(data)
    return bool(sid) and (RFC_STATE_DIR / f"active-{sid}").exists()


READ_ONLY_MSG = (
    "Blocked: files in `rfcs/` are read-only outside an RFC session. An RFC is the contract the implementation "
    "follows: don't write, edit, move or delete it, and don't work around this. If the RFC can't be followed, "
    "stop and tell the user what conflicts and why. Changing an RFC (its status included) is done with the rfc "
    "skill in its own session."
)


RFC_DIR_RE = re.compile(r"(^|[\s\"'=/\\])rfcs([/\\]|\s|\"|'|$)")
SHELL_TOOLS = {"Bash", "PowerShell"}
# Read-only shell commands allowed to touch rfcs/ (single command, no chaining or redirection).
SHELL_READONLY = re.compile(
    r"^\s*(git\s+(status|diff|log|show|add)\b|ls\b|dir\b|cat\b|type\b|head\b|tail\b|wc\b|grep\b|rg\b|"
    r"Get-ChildItem\b|Get-Content\b|Select-String\b|Test-Path\b|"
    r"python3?\s+(-I\s+)?\S*validate_rfc\.py\b)", re.I)
SHELL_CHAINING = re.compile(r"[;&|>`]|\$\(|\b(Set|Add|Out|New|Remove|Move|Copy|Clear)-\w+", re.I)


def proposed_content(tool: str, ti: dict, fp: str) -> str | None:
    """Content the file would have after the tool runs, or None if the tool will fail on its own."""
    if tool == "Write":
        return ti.get("content", "")
    current = Path(fp).read_text(encoding="utf-8") if Path(fp).is_file() else ""
    edits = ti.get("edits") if tool == "MultiEdit" else [ti]
    for e in edits or []:
        old, new = e.get("old_string", ""), e.get("new_string", "")
        if old == "" and current == "":
            current = new
            continue
        if old not in current:
            return None  # the Edit tool itself will reject this; nothing gets written
        current = current.replace(old, new) if e.get("replace_all") else current.replace(old, new, 1)
    return current


def hook(data: dict) -> int:
    """PreToolUse gate. Exit 2 blocks the tool call; stderr goes back to Claude."""
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}

    if tool in SHELL_TOOLS:
        cmd = ti.get("command", "")
        if RFC_DIR_RE.search(cmd) and not (SHELL_READONLY.match(cmd) and not SHELL_CHAINING.search(cmd)):
            print("Blocked: shell commands may not write to `rfcs/`. Create and edit RFCs with the Write/Edit "
                  "tools so the structure validator runs on them.", file=sys.stderr)
            return 2
        return 0

    fp = ti.get("file_path") or ti.get("notebook_path") or ""
    if not fp or not in_rfcs_dir(fp):
        return 0
    if not is_rfc_session(data):
        print(READ_ONLY_MSG, file=sys.stderr)
        return 2
    if not is_rfc_path(fp) or tool not in {"Write", "Edit", "MultiEdit"}:
        return 0  # the rfc skill's guard blocks anything else in rfcs/
    text = proposed_content(tool, ti, fp)
    if text is None:
        return 0
    errors, warnings = validate(Path(fp), text)
    if errors:
        report(Path(fp), errors, warnings, sys.stderr)
        print("The write was blocked and the file was NOT changed. Fix these and try again, following "
              "assets/template.md of the rfc skill.", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str]) -> int:
    if "--hook" in argv:
        # Fail closed: any unexpected problem blocks the tool call instead of letting it through.
        try:
            return hook(json.load(sys.stdin))
        except Exception as exc:  # noqa: BLE001
            print(f"RFC validation hook crashed ({type(exc).__name__}: {exc}); the tool call was blocked. "
                  "Tell the user the rfc plugin's validation hook is broken.", file=sys.stderr)
            return 2

    paths = [a for a in argv if not a.startswith("--")]
    if not paths:
        print(__doc__)
        return 1
    failed = False
    for p in paths:
        if not Path(p).is_file():
            print(f"RFC validation FAILED: file not found: {p}")
            failed = True
            continue
        errors, warnings = validate(Path(p))
        report(Path(p), errors, warnings, sys.stdout)
        failed |= bool(errors)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
