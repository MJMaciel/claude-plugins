---
name: python-backend
description: Conventions for writing and changing Python backends (APIs, services, workers), with framework-neutral rules and one reference per library or runtime (FastAPI, SQLAlchemy, DynamoDB, AWS Lambda). Detects the project's stack from the repo first and only proposes defaults for what the repo doesn't say (Python version rule, uv, ruff, mypy, pytest + httpx, SQLAlchemy 2 + Alembic, pydantic-settings). Picks one of two architecture levels (simple or hexagonal) by the size of the project and keeps layer boundaries. Use this skill whenever the user asks to build, add, change or refactor code in a Python backend (e.g. "add an endpoint", "create a FastAPI service", "agregá un repositorio", "pasá esto a hexagonal"), when the sdd skill fills in the Stack of a Python project, or when the user asks about the layout, config or data access of a Python API. Works with requests in any language.
---

# Python backend

The goal: code that follows the project's own choices, and an architecture that can't silently degrade. **The repo always wins.** The defaults below are only proposals for what the repo doesn't say yet.

Talk to the user in their language. **Code is always in English**: identifiers, comments, docstrings, log lines, error and API messages, commit messages, in every repo, including repos whose existing code is in Spanish or mixes languages. Code you edit anyway can switch to English; translating code you don't otherwise touch is its own change, so mention it in one line instead of doing it.

## 0. Size the change first

Before changing any code (not before reading or reviewing it), if the `sdd` skill is available, invoke it and size the change with it: small goes ahead; medium or large means asking spec-or-no-spec in the chat **before the first edit**. This includes open-ended requests after a review ("do everything you think is needed", "fix all of it"): they usually bundle several medium changes. The sdd hook would stop the first edit anyway; asking first is what the user expects.

## 1. Read the repo first

Before proposing or writing anything, look at what the project already decided:

| Topic | Where to look |
|---|---|
| Python version | `requires-python` in `pyproject.toml`, `.python-version`, `FROM python:` in Dockerfiles |
| Package manager | `uv.lock` (uv), `poetry.lock`, `requirements*.txt`, `Pipfile` |
| Lint/format, types | `[tool.ruff]`, `[tool.mypy]`, `[tool.pyright]`, `ruff.toml`, `mypy.ini`, `.pre-commit-config.yaml` |
| Architecture | Top-level folders under the package, `[tool.importlinter]` contracts |
| Web framework | Dependencies (`fastapi`, `litestar`, `flask`, `django`…), the app entry point |
| Data access | Dependencies (`sqlalchemy`, `sqlmodel`, `tortoise-orm`, `asyncpg`, `psycopg`, `pymongo`, `boto3` with tables in the IaC…), migration folders (`alembic/`, `migrations/`) |
| Config | `BaseSettings` subclasses, `.env.example`, scattered `os.getenv`/`os.environ` |
| Runtime | `Dockerfile`/compose (long-running server), `template.yaml` (SAM), `cdk.json`, `serverless.yml`, Terraform `aws_lambda_function`, `function_app.py` + `host.json` (Azure Functions) |

If the sdd plugin is in use, its `## Stack` section in `CLAUDE.md` already records most of this: read it, don't redo it.

What the repo shows is followed even if it differs from the defaults (e.g. Poetry instead of uv, Black instead of ruff format, a flat layout instead of `src/`). Don't migrate tools or layouts as a side effect of a feature: if something looks worth changing, say it in one line and leave it for its own change.

## 2. Defaults (only for what the repo doesn't say)

**Lint and tests are never a question.** They run automatically through the hooks (section 6), with or without project config, so they are not proposed, not asked and never `none (by choice)`. If the project has no ruff config, add the block from [references/tooling.md](references/tooling.md) to `pyproject.toml` (when there is one) without asking, and say it in one line.

**`none` is a gap, not a decision** for everything else. A topic the repo leaves empty (no type checker, no declared Python version, plain `requirements.txt` without a lock) is proposed once with its default, even if the Stack already says `none`. If the user declines, write `none (by choice)` in the Stack so it isn't asked again. A value the repo or the Stack actually sets (Poetry, Black, `none (by choice)`) is never re-proposed.

When filling a Stack or starting a project, propose these. With sdd, each one goes in as `TBD: <proposal>` and the user confirms it; never pick silently.

| Topic | Default |
|---|---|
| Python version | The newest minor **released at least 12 months ago**. CPython 3.N ships each October of year 2011+N, so: month ≥ 10 → `3.(year − 2012)`, otherwise `3.(year − 2013)`. Example: Nov 2026 → 3.14. On a managed runtime (AWS Lambda, Azure Functions), capped at the newest version that runtime supports. |
| Package/env manager | uv. Every command runs through it: `uv run pytest`, `uv add <pkg>`, never bare `pip install`. |
| Web framework | FastAPI. |
| Tests | pytest (+ httpx for API tests). |
| Lint/format | ruff, for both lint and format. |
| Types | mypy, `strict = true` for new projects. Mention `ty` only if the user asks. |
| Data access | SQLAlchemy 2.0 (async, typed `Mapped[...]` models) + Alembic. The database itself (PostgreSQL proposed) is always asked. |
| Config | pydantic-settings (section 4). |
| Layout | `src/<package>/` (what `uv init --package` creates). |
| Architecture | Not a default: choose per project with section 3. |
| Runtime | A long-running server for APIs. Serverless (a function per handler) only when the user asks or the repo already deploys that way. |

Tool versions live in the project's `pyproject.toml` and `uv.lock`, added with `uv add --dev`. For a new project's tool config, use [references/tooling.md](references/tooling.md).

## 3. Choose the architecture level

Two levels. Over-engineering a CRUD is as wrong as a domain buried in routers.

| Level | When | Layers |
|---|---|---|
| **Simple** | CRUD-like resources, little business logic, one database, few or no external integrations | `api → services → repositories` |
| **Hexagonal** | Real business rules worth testing without I/O, several integrations (DB + queue + external APIs), or adapters likely to change | `adapters → application → domain` |

- The repo's current layout and the Stack's `Architecture` line decide. Propose a level only for a new project or when the repo has no structure yet, with one line of reasoning, and let the user confirm.
- When unsure, propose **simple**: it is cheap to start with, and moving to hexagonal later is a planned change (an RFC with sdd), not a drift.
- Never mix both in one project, and never add hexagonal pieces (ports, use cases) to a simple project "just in case".
- Rule shared by both levels: **the HTTP layer never touches the database** and **business logic never imports the web framework**.

Folders, what goes in each layer and the import-linter contracts for each level:
- Simple: [references/architecture/simple.md](references/architecture/simple.md)
- Hexagonal: [references/architecture/hexagonal.md](references/architecture/hexagonal.md)

Read the one that applies before writing code. When the project has no `[tool.importlinter]` contracts yet, propose adding the ones from that file (it's a dev dependency and a `pyproject.toml` section, so ask first). The contracts use two placeholders: `<web>` (the web framework's packages) and `<db>` (the data access library's packages). Each framework and data access reference in section 4 gives its value; for a library with no reference, use its top-level import names.

## 4. Conventions for both levels

**Config**
- One `Settings(BaseSettings)` class in `config.py`, read from environment variables and `.env`. Required values have no default, so the app fails at startup when one is missing.
- Access it through a cached `get_settings()` and pass it in (the framework's dependency injection, or the composition root). No `os.getenv` / `os.environ` anywhere else.
- Secrets are `SecretStr`. `.env` is gitignored; `.env.example` is committed and lists every variable with a dummy value. Update it whenever a setting is added.

**Process lifecycle** (any runtime)
- Clients (database, HTTP, cloud SDKs) are created once per process and reused: at startup and closed at shutdown in a long-running server; at module level, outside the handler, in a serverless function (there is no shutdown hook to rely on, and each invocation that builds its own client pays for it).
- One unit of work per request, job or invocation. Anything stored between them is a cache, never state the next call depends on.
- Event consumers (queues, streams, schedules) assume a message can arrive more than once: handling it twice must give the same result.

**Data access** (any library)
- The database client follows the process lifecycle above. When many processes open connections (serverless, many workers), keep each process's pool small and use a connection proxy or pooler when the database needs one.
- Transaction boundary: one request, job or invocation = one unit of work. The code that opens it commits on success and rolls back on error; repositories never commit.
- Repositories own every query: no query building or session/connection use outside them. What they return depends on the level (persistence models in simple, domain entities in hexagonal); either way the HTTP layer maps results to response models and never imports persistence models.
- Every schema change ships with a migration in the project's migration tool, reviewed by hand before applying. Never edit a migration that was already applied somewhere.

**HTTP layer and other entry points** (any framework or runtime)
- Handlers are thin: parse the request, call one service/use case, map the result to a response model. No business rules in a handler. A serverless function handler or an event consumer is an entry point like a router: same rule (parse the event, call one service/use case, map the result).
- Request/response schemas are separate from persistence models and from domain entities, and mapped explicitly.
- Errors: the business layer raises its own exceptions (e.g. `OrderNotFound`), mapped to HTTP status codes only at the HTTP edge. The framework's HTTP exceptions are raised only inside the HTTP layer.
- The app (or the function's wiring) is built in a factory or composition root, so tests can create it with fakes.
- Async code never calls blocking I/O (sync DB driver, `requests`, `time.sleep`). Async is a choice, not a default: a sync entry point (e.g. a Lambda handler) with sync drivers is simpler than wrapping each call in `asyncio.run`.

**Framework, library and runtime references.** The rules above are neutral. How to follow them with a specific framework, library or runtime lives in one reference each, grouped by kind. Read every one the project uses (a project with two databases reads both):

| Kind | The project uses | Read |
|---|---|---|
| Web framework | FastAPI | [references/web/fastapi.md](references/web/fastapi.md) |
| Data access | SQLAlchemy (or SQLModel) + Alembic | [references/data/sqlalchemy.md](references/data/sqlalchemy.md) |
| Data access | DynamoDB (boto3, moto) | [references/data/dynamodb.md](references/data/dynamodb.md) |
| Runtime | AWS Lambda | [references/runtime/aws-lambda.md](references/runtime/aws-lambda.md) |

A framework, library or runtime with no reference (Litestar, Flask, Tortoise, Piccolo, raw asyncpg, Beanie, Azure Functions…) gets the neutral rules with its own idioms and docs. Never carry patterns from another reference into it (no `AsyncSession`, `Depends`, Alembic or Lambda event shapes in a project that doesn't use them), and never switch libraries as a side effect. Django brings its own project structure and ORM: there its conventions win, and the levels in section 3 apply only if the user asks for them.

**Code**
- Type hints on every function signature. Modern syntax for the project's Python version (`X | None`, `list[int]`).
- Logging through `logging.getLogger(__name__)`, never `print`.
- **Complexity limits** for every function you write or modify, whether or not the repo enforces them: cyclomatic complexity ≤ 10 (ruff `C901`), branches ≤ 12 (`PLR0912`), returns ≤ 6 (`PLR0911`), arguments ≤ 5 (`PLR0913`), statements ≤ 50 (`PLR0915`), nesting ≤ 3 levels. Fix with guard clauses, early returns, extracted helpers and built-ins (`all`, `any`, comprehensions), keeping behavior identical. A function you didn't touch that breaks a limit: mention it in one line, don't refactor it unasked.
- Dependencies are added with `uv add` (or `uv add --dev`), never by editing the lock file. Ask before adding a new runtime dependency.

## 5. Tests

- If the project has specs in `specs/`, a test that verifies an acceptance criterion keeps the reference `<spec-slug>:AC<n>` in its docstring (e.g. `"""order-lookup:AC2 returns 404 ..."""`). When rewriting or renaming tests, carry the references over: a test name like `test_ac2_...` is not enough, and sdd flags a `done` spec whose references disappeared.
- Business logic (services or domain/application) is tested without HTTP or a real database: fakes or in-memory repositories.
- API tests run in-process against the app from the factory, with fakes and test settings injected (how: the framework's reference).
- Repository tests run against a real database of the same engine when the project has one available (e.g. a test container or a local DB); otherwise say they're missing rather than testing against SQLite as if it were PostgreSQL.

## 6. Lint and tests run by themselves

Hooks do this on every turn, with no questions and no permission prompts:

- **After every `.py` edit** (python-backend hook): `ruff check --fix` + `ruff format` on the file, always. It uses the project's ruff config plus the quality rules (`C90`, `PLR09`, `S`), or the skill's defaults when the project has no config. It leaves out the rules that need the whole file (unused, undefined or redefined names, quoted annotations), so an import written one edit before its use stays. It also checks that every third-party import in the file is declared. The file may change under you (autofix, formatting): re-read it before editing again. When the hook reports problems, fix them before anything else.
- **When the turn ends** (python-backend hook): if `.py` files changed since the last clean check, ruff with every rule on the changed files, then `lint-imports` and `mypy` (on the changed files) when the project configures them. They follow imports across the project, so they run once the code is complete, not after each file. The turn can't end while they fail: fix what they report, then finish again. Since layers and types are checked at the end, get them right while writing: follow the level's contracts and type every boundary as you go.
- **When the turn ends** (tests plugin's Stop hook): if any `.py` file changed since the last passing run (by edit, shell or formatter), the test suite runs, and the turn can't end while it fails.

**Change code with the Edit and Write tools**, never with shell scripts that rewrite files (`python - <<EOF … open(f).write(…)`, `sed -i`, redirections). Edit/Write work the same on any OS, show the user a diff, fail instead of clobbering when the text doesn't match, and are what the sdd spec guard watches. The lint hook also catches `.py` files changed from the shell, but only after the fact. Shell commands are for running tools (ruff, pytest, uv), not for editing code.

**Never run the checks by hand to verify your work.** That means no `ruff`, `mypy`, `lint-imports` or `pytest` (or a combined command like `ruff check .; mypy …; pytest -q`) "to confirm", "before finishing" or "to report results". The hooks already ran them, or will when the turn ends, and their output reaches you. Running them again is the same check twice: it costs the user up to a minute per turn and tells you nothing new. A hook that stays silent means it found nothing: after an edit for ruff, when the turn ends for mypy and import-linter.

Run a check by hand only to **debug a failure a hook already reported**, narrowed to that failure (one test with `-k`, `mypy` on one module, `ruff check` on one file with `--show-fixes`). If you think a hook didn't run, say so to the user instead of running the checks yourself.

Rules for what the hooks report:
- Fix the cause. Never `# noqa`, `# type: ignore`, `--unsafe-fixes`, higher thresholds, per-file-ignores, loosened contracts, or skipped/deleted tests to get green. If a contract blocks a change, the design is the problem: say so.
- Violations in code you didn't touch, or test failures that predate your change: say so with file/function or test names, and ask whether to fix them now or later.
- A hook that says it can't validate (tool missing, crash): stop and tell the user.
- **A missing module** (the Stop hook says "module `X` is missing", mypy can't find it, or `ModuleNotFoundError` when running something), or **an import that isn't declared** (the lint hook says "imported but not declared": installed by chance, so it would break on a fresh install): fix it yourself, without asking (except a runtime dependency, step 4), then let the tests run again:
  1. Find which package provides `X` (import name ≠ package name sometimes, e.g. `yaml` → `pyyaml`) and whether the project declares it: `pyproject.toml` (`dependencies`, `[dependency-groups]`, optional deps) or `requirements*.txt`.
  2. **Declared** → install the project's dependencies with its own manager: `uv sync` (uv.lock), `uv pip install --python .venv/<bin>/python -r <requirements file>` (requirements + .venv), `poetry install` (Poetry). Create the `.venv` with `uv venv` if there is none.
  3. **Not declared, and only tests or tooling use it** (pytest, httpx, freezegun…) → add it as a dev dependency where the project keeps them (`uv add --dev <pkg>`, or a line in `requirements-dev.txt`), then install as in step 2.
  4. **Not declared, and application code imports it** → that's a runtime dependency decision: ask the user before adding it.
  5. The module is the project's own (a wrong import path, a renamed module) → it's a code bug, not an environment problem: fix the import.

  Say in one line what you installed or added. Never install into the global Python, and never `pip install` a package that isn't then declared.
- When you changed Python files, end the turn with one line built from what the hooks already told you (e.g. "ruff clean on every edit; mypy, import-linter and the tests run as I finish"). Don't run anything to fill it in: mypy, import-linter and the tests run after your last message, and their result is shown to the user then. If a hook blocks the ending, fix it and the line updates.
