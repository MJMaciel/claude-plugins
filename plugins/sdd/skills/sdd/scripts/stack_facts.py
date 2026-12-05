#!/usr/bin/env python3
"""Print the facts a project's `## Stack` section must agree with.

Usage: python stack_facts.py <project-root>

Read-only. Prints one line per Stack key with what the repo shows (files, versions,
dependencies, config), so each Stack line can be checked against evidence instead of
an impression. It reports facts, not conclusions: deciding whether "Hexagonal" or
"multiple modules" is true is still a judgment, but made on this list.
Standard library only.
"""
from __future__ import annotations

import ast
import os
import re
import sys
from pathlib import Path

SKIP = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", ".mypy_cache", ".pytest_cache",
        ".ruff_cache", ".tox", "dist", "build", ".terraform", ".claude", "specs", "rfcs", "docs"}
TEST_DIRS = {"tests", "test"}
FRAMEWORKS = ["fastapi", "flask", "django", "starlette", "litestar", "aiohttp", "typer", "click", "express",
              "nestjs", "next", "react", "gin", "spring"]
DATA = ["sqlalchemy", "psycopg", "psycopg2", "asyncpg", "pymongo", "motor", "redis", "sqlite3", "peewee",
        "tortoise", "django.db", "boto3", "prisma", "mongoose", "pg"]


def read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def imports_of(src: str) -> set[str]:
    return {m.group(1).split(".")[0] for m in re.finditer(r"^\s*(?:from|import)\s+([\w.]+)", src, flags=re.M)}


def walk(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP and not d.startswith("."))
        for name in sorted(filenames):
            yield Path(dirpath) / name


def main(root: Path) -> None:
    files = list(walk(root))
    rel = [f.relative_to(root).as_posix() for f in files]
    py = [f for f in files if f.suffix == ".py"]
    py_code = [f for f in py if not (TEST_DIRS & set(f.relative_to(root).parts)) and not f.name.startswith("test_")]
    py_tests = [f for f in py if f not in py_code]

    # Language
    versions = []
    pyproject = read(root / "pyproject.toml")
    if m := re.search(r'requires-python\s*=\s*["\']([^"\']+)', pyproject):
        versions.append(f"pyproject requires-python {m.group(1)}")
    for name in (".python-version", "runtime.txt"):
        if (root / name).is_file():
            versions.append(f"{name}: {read(root / name).strip()[:30]}")
    for f in files:
        if f.name.startswith("Dockerfile"):
            for m in re.finditer(r"^FROM\s+python:([\w.\-]+)", read(f), flags=re.M | re.I):
                versions.append(f"{f.name}: python:{m.group(1)}")
    syntax = set()
    for f in py:
        src = read(f)
        try:
            tree = ast.parse(src)
        except SyntaxError:
            syntax.add(f"{f.name} does not parse as Python 3")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr) and isinstance(node.right, ast.Constant) \
                    and node.right.value is None:
                syntax.add("`X | None` annotations (3.10+)")
            elif isinstance(node, ast.Match):
                syntax.add("`match` statement (3.10+)")
            elif isinstance(node, ast.JoinedStr):
                syntax.add("f-strings (3.6+)")
            elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) \
                    and node.value.id in {"dict", "list", "tuple", "set"}:
                syntax.add("builtin generics like `dict[str, int]` (3.9+)")
    other_langs = sorted({f.suffix for f in files if f.suffix in {".ts", ".js", ".go", ".java", ".rs", ".tf", ".rb"}})
    print(f"Language: {len(py)} .py files" + (f"; other: {', '.join(other_langs)}" if other_langs else ""))
    print(f"  declared version: {'; '.join(versions) or 'none found'}")
    print(f"  syntax used: {', '.join(sorted(syntax)) or 'nothing version-specific'}")

    # Dependencies (Framework / Data / Tests / Lint)
    deps_text = pyproject + "\n" + "\n".join(read(f) for f in files if re.match(r"requirements.*\.txt$", f.name))
    deps_text += "\n" + read(root / "package.json")
    imports = set()
    for f in py:
        for m in re.finditer(r"^\s*(?:from|import)\s+([\w.]+)", read(f), flags=re.M):
            imports.add(m.group(1).split(".")[0].lower())
    def found(names):
        return [n for n in names if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", deps_text, re.I)
                or n.split(".")[0] in imports]
    req_files = [r for r in rel if re.search(r"(^|/)(requirements.*\.txt|pyproject\.toml|package\.json)$", r)]
    print(f"Framework: {', '.join(found(FRAMEWORKS)) or 'none detected'}  (dependency files: {', '.join(req_files) or 'none'})")

    # Architecture: layout facts
    imported_locally = {m for f in py_code for m in imports_of(read(f))}
    scripts = sorted(f.name for f in py_code if f.parent == root and "__main__" in read(f)
                     and f.stem not in imported_locally and f.name not in {"app.py", "main.py"})
    modules = sorted(f.name for f in py_code if f.parent == root and f.name not in scripts)
    packages = sorted({f.relative_to(root).parts[0] for f in py_code if f.parent != root})
    print(f"Architecture: {len(modules)} application module(s) at the root: {', '.join(modules) or 'none'}; "
          f"packages/folders with code: {', '.join(packages) or 'none'}; "
          f"standalone scripts (have `__main__`, imported by nothing): {', '.join(scripts) or 'none'}")
    layers = [d for d in ("domain", "application", "adapters", "ports", "infrastructure", "services", "repositories")
              if any(d in f.relative_to(root).parts for f in py_code)]
    if layers:
        print(f"  layer-like folders: {', '.join(layers)}")

    # Data
    print(f"Data: {', '.join(found(DATA)) or 'no database library detected'}")

    # Tests
    tcfg = [r for r in rel if re.search(r"(^|/)(pytest\.ini|conftest\.py|tox\.ini|jest\.config\.\w+|vitest\.config\.\w+)$", r)]
    if "[tool.pytest" in pyproject:
        tcfg.append("pyproject [tool.pytest]")
    print(f"Tests: {len(py_tests)} test files; config: {', '.join(tcfg) or 'none'}; "
          f"libs: {', '.join(found(['pytest', 'httpx', 'hypothesis', 'unittest', 'jest', 'vitest'])) or 'none'}")

    # Lint/format
    lcfg = [r for r in rel if re.search(r"(^|/)(ruff\.toml|\.ruff\.toml|\.flake8|mypy\.ini|\.pylintrc|"
                                         r"\.pre-commit-config\.yaml|\.eslintrc\.\w+|\.prettierrc\w*)$", r)]
    lcfg += [f"pyproject [tool.{t}]" for t in ("ruff", "mypy", "black", "isort", "importlinter") if f"[tool.{t}" in pyproject]
    print(f"Lint/format: {', '.join(lcfg) or 'no config found'}")

    # Infra
    infra = [r for r in rel if re.search(r"(^|/)(Dockerfile[\w.]*|docker-compose\.ya?ml|compose\.ya?ml|[^/]+\.tf|"
                                         r"\.github/workflows/[^/]+|\.gitlab-ci\.yml|Procfile)$", r)]
    print(f"Infra: {', '.join(infra) or 'none found'}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve())
