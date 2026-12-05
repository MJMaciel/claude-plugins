# Plugin roadmap

Plan for the next plugins. Every plugin plugs into the **sdd** workflow (size → Stack → spec → implement → close) and follows the design principles below.

## Status

| # | Plugin | Status | Notes |
|---|---|---|---|
| — | `rfc` | Done (0.2.1) | RFCs for large changes. Owns `rfcs/`: read-only outside an RFC session. |
| 1 | `sdd` | Done (0.12.0) | Sizing, `## Stack` in CLAUDE.md, one short spec per feature, AC ↔ test traceability. |
| 2 | `python-backend` | Done (0.10.2) | Skill + PostToolUse hook: ruff always (no questions), import-linter / mypy when configured. |
| — | `git-guard` | Done (0.1.1) | Git is read-only for Claude: blocks add/rm/mv/commit/checkout/push/stash...; reads allowed. |
| 3 | `tests` | Done (0.1.2) | Replaces `pytest` (0.3.1). One Stop hook, language-neutral core + one adapter per test runner (pytest, vitest). |
| 4 | `typescript` | Frontend done (0.4.0), backend written (0.5.0), backend untested | Renamed from `node-typescript` (2026-12-02): one TS plugin, shared hooks, one reference per project kind. Frontend tested on an architect's portfolio site. Backend (Fastify + Drizzle) written 2026-12-05, checked on a scratch project, still needs a real run (see below). |
| 5 | `docs` | Later | README + `docs/`. Low value while working solo. |
| 6 | `terraform` | Later | Not using Terraform yet. |
| 7 | Observability (OpenTelemetry) | Later | Not a plugin: a `python-backend` reference + an sdd Stack line, written after the first LLM project (see below). |
| 8 | `llm` | Maybe | Only if the first LLM project shows enough own judgment (ports, evals, cost). |

## Design principles (learned building rfc and sdd)

- **Enabled per project**, never at user level (other Claude accounts share this machine). A SessionStart hook offers to write `.claude/settings.json`.
- **Rules live in the repo, the plugin enforces them.** Exception: lint (ruff) and tests always run, with no questions (decided 2026-11-30). Other hooks do nothing unless the repo opts in with its own config (e.g. import-linter contracts in `pyproject.toml`), so non-matching projects (e.g. a Django app) never break.
- **"Doesn't apply → allow; applies but can't validate → block."** A crashed hook blocks and says it's broken.
- **Hooks for what must hold, skill text for judgment.** Anything checkable by a script (format, order, presence, links) goes in a hook; the skill covers the rest.
- **Plugin-level hooks run in every session**, whatever skill is invoked; skill-frontmatter hooks only after the skill is invoked. Use plugin-level only for cheap safety nets.
- **Each plugin owns its folder and protects it.** No plugin reads another plugin's internals.
- **Short artifacts, one file per thing.** Validators enforce length limits.
- **Never repeat a document in the chat.** Point to the file and ask only what needs a decision.
- **Artifacts in English by default** (specs, RFCs, Stack, comments, commits); chat in the user's language.
- **Ask before acting when information is unvalidated**, in its own round, and stop until answered.
- **Bump the plugin version once per push** (decided 2026-12-05): a plugin changed since the last push needs a version above the pushed one; further unpushed changes don't bump again. Enforced by `scripts/check_versions.py` (Stop hook) against the upstream branch. Then `claude plugin marketplace update plugins` and open a new session.

## 2. `python-backend` (done, iterating)

**Goal:** Claude writes Python backends the way I want, and the architecture can't silently degrade.

**Skill (`python-backend`):**
- **Rules, not pinned values.** The repo always wins: the skill reads `pyproject.toml`, `.python-version`, `uv.lock`, tool config and folders first, and the defaults apply only to what the repo doesn't say (new projects or missing facts). sdd proposes them as `TBD: <proposal>`, so proposals are the same every run. Tool versions are pinned in the project's `pyproject.toml`/`uv.lock`, never in the skill.

  | Topic | Default (only when the repo doesn't say) |
  |---|---|
  | Python version | Rule: the newest minor released at least 12 months ago (3.N ships each October in year 2011+N). Nov 2026 → 3.14. |
  | Package/env manager | uv (`uv run …` in every command) |
  | Tests | pytest + httpx |
  | Lint/format | ruff (lint + format) |
  | Types | mypy (strict on new code). Watch `ty` (Astral) as a future replacement. |
  | Architecture | Not a default: chosen per project by size (see below) and recorded in the Stack. |
  | Data access | SQLAlchemy 2.0 async + Alembic migrations; PostgreSQL proposed as `TBD`. |
  | Config/settings | pydantic-settings: one `Settings` class from env vars / `.env`, injected, no `os.getenv` around the code. |

- **Two architecture levels**, picked by size, so hexagonal isn't forced on a CRUD:
  - **Simple** (`api / services / repositories`): CRUDs, small services, one integration.
  - **Hexagonal** (`domain / application / adapters`): real business rules, several integrations, or a domain worth testing without I/O.
  - Shared rule: routers never touch the database. Moving from simple to hexagonal later is an RFC.
  - Each level ships its import-linter contracts; the hook enforces whichever the repo declares.

- **Layouts per level**: folders, what goes in each layer, allowed dependencies (domain imports nothing from frameworks), ports and adapters naming, where FastAPI routers, DTOs and dependency injection live.
- **FastAPI conventions**: routers as inbound adapters, request/response models vs. domain models, error mapping to HTTP, settings.
- Written from real corrections, not generic rules: run a change without the plugin first and turn what I'd correct into rules.

**Hooks (all opt-in by repo config):**
- `PostToolUse` on `.py` edits: `ruff format` + `ruff check` on the edited file, only if ruff is configured in `pyproject.toml`.
- `Stop`: ruff's whole-file rules (unused/undefined names, skipped per edit), `import-linter` contracts (layer boundaries), only if `[tool.importlinter]` exists, and mypy when configured (moved from PostToolUse in 0.11.0, see below).
- Maybe `mypy` on the edited module, only if configured.
- Maybe cognitive complexity (`complexipy`, Sonar's metric, default 15) and dead code (`vulture`), only if configured. Cyclomatic complexity and size limits already come from ruff (`C901`, `PLR09`).

**End-to-end test plan (in `test-rfc`):**
1. RFC (large change): refactor `app.py` to hexagonal.
2. Spec from the RFC; the Stack's `Architecture` line is updated as the spec's last task.
3. Implement with python-backend enabled; check that the hooks catch a layer violation and lint errors.

**Open decisions:**
- Quality rules (ruff `C90`, `PLR09`, `S`) are added to `pyproject.toml` without asking whenever the project uses ruff (decided after the test-rfc run, where the skill only proposed them).
- Code language: decided, code is always in English (identifiers, comments, messages), even in Spanish or mixed repos; existing code is translated only when edited anyway.
- Hooks: done in 0.2.0. Pending: cognitive complexity (`complexipy`) and dead code (`vulture`).
- Framework and ORM (decided 2026-12-05, 0.8.0): the skill is not tied to FastAPI or SQLAlchemy. SKILL.md holds neutral rules (HTTP layer, data access, layers); each library has one reference (`fastapi.md`, `sqlalchemy.md`) read only when the project uses it, and the import-linter contracts use `<web>` / `<db>` placeholders. A library with no reference gets the neutral rules with its own idioms, never another reference's patterns. FastAPI and SQLAlchemy stay as defaults for new projects. Django keeps its own structure. Same split planned for the TS backend (`fastify.md`, maybe `nestjs.md`).
- References grouped by kind (decided 2026-12-05, 0.9.0): `references/architecture/`, `web/`, `data/`, `runtime/`, with `tooling.md` at the root. SKILL.md links every reference directly (no chains); a project reads every one it uses (two databases → two `data/` files). First runtime: `runtime/aws-lambda.md` (handler as an entry point, module-level wiring, sync by default, batch failures and idempotency, RDS Proxy, secrets, Powertools, packaging from `uv.lock`, event-fixture tests). The neutral rules gained a process lifecycle (once per process, one unit of work per invocation, idempotent consumers). Azure Functions later as a sibling `runtime/azure-functions.md`; a shared `serverless.md` only if writing it shows repetition the neutral rules don't cover. Lambda guide written from platform rules, not corrections: check it on the first real Lambda.
- DynamoDB reference (decided 2026-12-05, 0.10.0): `references/data/dynamodb.md`, boto3 (Table resource by default, client when thread-safety or newer APIs matter), access patterns first, one table per aggregate by default and single-table when entities are read together, transactions as the unit of work, conditions for invariants, tables in the IaC and backfill scripts as migrations, repository tests with moto (DynamoDB Local for what moto misses). It owns the `DynamoDB` term, so `runtime/aws-lambda.md` now says "database change streams" / "databases reached through an HTTP API" instead. Written from docs, not corrections: check it on the first real DynamoDB project.
- Observability reference, when written, goes in `references/observability.md` (cross-cutting, like tooling).
- References are independent, enforced deterministically (decided 2026-12-05, 0.10.1): adapters declare `terms:` in front matter; `scripts/check_references.py` (repo-level, rule in CLAUDE.md) runs on UserPromptSubmit, PostToolUse and Stop. The Stop hook blocks every time while a violation exists, even if the user said not to fix it (Claude says the rule requires it, then fixes it); only a crash of the script blocks just once. Why: a test session with PostToolUse only left 20 violations, carrying over a "don't fix anything" from an earlier prompt. The 20 were fixed by rewording in terms of the neutral rules. Tightened in 0.10.2: an adapter doesn't link to or name any other reference file, shared ones included (it named `simple.md`/`hexagonal.md` to give the `<db>`/`<web>` values, so a new architecture level would have meant editing every adapter); SKILL.md now defines the placeholders. Stop hook loop (2026-12-05): with "no touches ningún archivo" in the prompt, the permission system refused the fix and the Stop hook blocked forever until the session died on retries. A hook can't override the user's permissions, so the Stop hook now blocks while each retry makes progress and releases after one with none (same violations), telling the user what is left; the next turn starts forced again. Term case (same day): a hand-written "lambda" in prose got through because terms matched case-sensitively. Now plain terms match any case in prose and exact case in code (Python's `lambda` keyword); backticked terms are identifiers, exact case everywhere (`Depends` vs "it depends").

## 4. `node-typescript` (next)

**Why:** many job offers ask for Node + TypeScript. I only know Python, so I can't correct TS the way I correct Python yet. Those roles mostly test whether you can structure a project, not whether you write the language by heart. Goal: Claude writes well-structured Node/TS backends, and I learn TS along the way.

**What changes vs. python-backend:**
- **I can't be the reviewer**, so the rule "written from real corrections" doesn't work here yet. Rules come from established conventions, and **hooks enforce everything checkable**: types, lint, layer boundaries and tests block Claude, not my review.
- **The skill teaches.** When it makes a structural or TS-specific decision (type vs interface, unions, generics, async patterns, module layout), it says why in one or two lines, mapped to the Python equivalent when one exists. Short, in the chat, never as docs in the repo.
- **Same architecture levels** as python-backend (simple / hexagonal, routers never touch the DB), so the structure I already know carries over and I can explain it in interviews.
- Once I've done a project or two, switch back to "written from real corrections".

**Defaults (only when the repo doesn't say; same "rules, not pinned values" principle):**

| Topic | Python equivalent | Default |
|---|---|---|
| Runtime | Python version | Node active LTS (rule: newest even major that reached LTS) |
| Package manager | uv | pnpm |
| Lint/format | ruff | Biome |
| Types | mypy strict | `tsc --noEmit`, `strict: true` (+ `noUncheckedIndexedAccess`) |
| Tests | pytest + httpx | Vitest + supertest |
| Layer boundaries | import-linter | dependency-cruiser |
| HTTP framework | FastAPI | Fastify (with TypeBox or zod schemas) |
| Data access | SQLAlchemy + Alembic | Drizzle + drizzle-kit migrations; PostgreSQL as `TBD` |
| Config/settings | pydantic-settings | one zod-validated `env` module, no `process.env` around the code |
| Modules | — | ESM only |

**Hooks (same opt-in rules: detect `package.json` / tool config, otherwise allow):**
- `PostToolUse` on `.ts` edits: Biome format + lint on the file (always, like ruff).
- `Stop`: `tsc --noEmit` on the project when `tsconfig.json` exists, and dependency-cruiser when its config exists, if TS/JS files changed since the last clean check (moved from PostToolUse in 0.5.0, see Backend).
- Tests before stop: the `vitest` adapter of the `tests` plugin (see section 3).

**Decided 2026-12-02 (frontend first):**
- One plugin `typescript` for every TS project: Biome/tsc/dependency-cruiser hooks written once; the skill has one reference per project kind (`frontend.md` now, `backend.md` later).
- Frontend defaults: Next.js App Router (SEO, prerendered pages, most asked in interviews) for public sites, Vite + React for apps behind a login; Tailwind v4. Layout `app → components → lib`, enforced by dependency-cruiser.
- The hook follows the repo: Biome when configured or when nothing is (defaults via `npx @biomejs/biome@2`), the project's ESLint/Prettier when it uses those instead.
- Tested on a scratch create-next-app project (Next 16.5, Biome 2.4, Tailwind 4.3): clean files pass, `any`/type errors/layer violations block, shell edits are caught. Found: create-next-app pins `@types/node@^20`, which conflicts with Vitest's peers; tooling.md bumps it.
- First real run (2026-12-02, `arquitectura` repo): site built in ~15 min, 17 tests, no silenced checks. Fixes in 0.2.0:
  - Hook runs `next typegen` before `tsc` when `app/` changed or `.next/types` is missing (it blocked 5 times on missing `LayoutProps`/`PageProps`, even on unrelated config edits).
  - Skill: a silent hook is the confirmation, don't re-run checks; `next build` only when a criterion asks for it.
  - frontend.md: one visual design question (2–3 layout mockups) before building pages, the rest decided by convention; placeholder contact/social data is `null` and renders nothing (it had invented an Instagram handle that belongs to a real account, and a fake WhatsApp number); bundled Next.js docs first; `fetchPriority` instead of `priority`; static export section.
  - tooling.md: scaffolding into a non-empty folder; jest-dom + `vitest.setup.ts`; remove `cacheComponents`/`partialPrefetching` for static export.
- Second run (2026-12-02, same prompt, fresh repo): the typegen fix held (no false tsc blocks), no checks re-run by hand, placeholders pointed nowhere real. New problems, fixed in typescript 0.3.0 + sdd 0.11.0:
  - It drew fake SVG plans/renders and a before/after using an invented render as "después" → frontend.md: never invent visual content; features stay hidden until real material exists, and the user is told what to provide.
  - The mockup was grey boxes, the result looked poorer than promised → mockups use the real photos and counts, show 1–2 alternative palettes besides the requested one, and the result is compared with the mockup at the end.
  - Accepted ideas shrank silently (optimized photos became a Notes line) → sdd: accepted ideas become criteria; reducing one is asked in the chat; the close lists any difference.
  - It took the Stack as approved because the user answered only the design question → sdd: only an explicit answer settles a `TBD`; ask the Stack in its own round.
  - Not a bug: white + olive came from the user's own prompt (no memory, nothing in the plugin).
- Third run (2026-12-02): every 0.3.0 / sdd 0.11.0 rule held (Stack confirmed explicitly, specs split past 8 criteria, real PDF plan used and no invented renders, missing data announced first, mockups with the real photos and alternative palettes, dependency-cruiser caught a lib test importing a route). Small fixes, typescript 0.3.1 + tests 0.1.2:
  - tests: the vitest summary showed Vitest's `exclude:` line when there were no tests yet → "no test files yet".
  - frontend.md: show mockups from the dev server (`public/_mockups/`), never `file://` or inlined images (it lost ~3 minutes there).
  - Skill: write imported files before their importers (3 transient "Cannot find module" tsc blocks); close with a "Compared with the mockup" list (it skipped that comparison).
  - Watch: the final Stop hook took 39 s for 17 Vitest tests; investigate if it repeats.
- Design process (decided 2026-12-03, typescript 0.4.0 + sdd 0.12.0): in every run the design was settled late or by one style question, while a site is 20–30 visual decisions and users recognize what they want rather than describe it. Now `references/design.md`: every visual decision in the project's `DESIGN.md` with a status (`requested` / `chosen` / `default` / `pending`), questions from the general to the particular (screens and navigation → each screen's components → style → behavior, at most 3–4 per round, drawn options with a recommendation, "decidí vos" allowed), and a navigable prototype with the real photos as soon as screens and components are settled, iterated until approved. sdd runs it between the Stack and the spec; the spec finishes the prototype. Rejected: a fixed number of rounds (either too few decisions or an interrogation). To test: a deliberately vague request ("una web para mi hermana arquitecta") in a fresh repo.
- Test projects are only changed from their own session with the plugin enabled; this repo's sessions read their transcripts and fix the plugin.

**Backend (decided 2026-12-05, typescript 0.5.0):**
- Same split as python-backend: `references/backend.md` (shared, framework-neutral: architecture level, config, process lifecycle, data access, HTTP layer, TypeScript on Node, tests), `architecture/simple.md` + `architecture/hexagonal.md` (same layers as Python, with dependency-cruiser rules instead of import-linter contracts, `<web>`/`<db>` placeholders defined in SKILL.md as `node_modules/(...)/` path patterns that also match pnpm's nested layout), and one adapter per library: `web/fastify.md`, `data/drizzle.md`. SKILL.md's table is the only router; `check_references.py` now covers this skill too.
- Defaults: Fastify v5 + zod schemas (`fastify-type-provider-zod`; zod is also the config library, so one validation library), Drizzle + drizzle-kit on PostgreSQL (`pg`), API tests with Fastify's `inject` (no supertest), repository tests on PGlite (real Postgres in WASM, no Docker; a test container only for what PGlite lacks).
- No build step: Node runs the `.ts` files itself (type stripping). tsconfig `noEmit` + `erasableSyntaxOnly` + `verbatimModuleSyntax` + `allowImportingTsExtensions`; relative imports with `.ts`, no `@/` alias on the backend. `container.ts` is built once at startup (Python's per-request `dependencies.py` has no TS equivalent: the per-request part is the unit of work).
- Transactions: Drizzle has no session, so a `UnitOfWork` function (`db.transaction` + repositories bound to `tx`) in both levels; repositories take an `Executor = PgDatabase<PgQueryResultHKT, typeof schema>`, which accepts the pool, a transaction and PGlite.
- Enforced by hooks, not text: Biome `noProcessEnv` (except `src/config.ts` and `*.config.ts`) and `noConsole` on the backend. Tests next to code are exempt from the simple level's layer rules (an API test builds services with fake repositories), not from cycles.
- NestJS: no reference. Like Django: its own structure wins, levels only if asked; it needs a build step (decorators aren't erasable).
- Checked on a scratch project (Node 26, TypeScript 7.0/6.0, Fastify 5.12, Drizzle 0.45, Vitest 5, Biome 2.6, dependency-cruiser 18.9): tsc, Biome, Vitest (API + PGlite repository + rollback tests), `node src/app.ts` and every simple/hexagonal rule (including `$1` adapter independence) pass on clean code and catch violations. Found and fixed: dependency-cruiser doesn't support TypeScript 7.0 (`missing-tsc-transpiler`, cruises 0 modules and passes), so the hook now blocks on an empty cruise and tooling.md says to install the TS version it accepts; Biome 2.6 replaced `"recommended": true` with `"preset": "recommended"`; routes imported row types from `models`, so services now export the types they return.
- First real run (2026-12-05, `ts-backend`, bakery API: customers, products, orders with stock): every point held (sdd sizing and spec, simple level chosen and justified, dependency-cruiser + TS 6 installed by itself after the empty-cruise block, PGlite repository tests, 19 tests, nothing silenced, Python mappings). But ~12 min of work vs ~6.5 with 0.4.2: ~5 min waiting on Write/Edit, because the hook ran tsc (3 s on TS 6) + dependency-cruiser (1 s) on the whole project after every edit, in parallel when several files were written in one message, and 3 blocks came from half-written code ("Cannot find module" for a file not written yet).
- Decided 2026-12-05: per edit only Biome on the file (0.6 s); tsc and dependency-cruiser move to a Stop hook in the typescript plugin, run once on what changed since the last clean check. They block while each retry changes the problems, and release with a warning to the user when a retry changes nothing (same rule as the references check). Lost: immediate feedback on a wrong layer, accepted because the skill states the rules before writing and the run had no real layer violation. `tsc --incremental` was measured (3.0 → 1.9 s) and not worth its build-info file.
- Watch: the concurrency test needs the Docker PostgreSQL running (it fails, not skips, without it).
- Third run (2026-12-05, first with the Stop check): stopped by itself at scaffolding (~4.5 min) and asked, correctly, after damaging a leftover Postgres: the previous run's container and volume survived the folder being emptied, and Compose's default project name (the folder) attached the new database to the old volume. Found and fixed:
  - Bug in the new Stop check: it used the shell lint's timestamp, which every shell command moves forward, so files written before the last shell command were never checked (this run's TS 7 + dependency-cruiser went unchecked). The Stop check now has its own timestamp, set at session start and after each clean check.
  - tooling.md: compose files get their own `name:`, check `docker ps -a`/`docker volume ls` before the first `up`, never touch containers or volumes the project didn't create; leave `ERR_PNPM_IGNORED_BUILDS` alone (it ran `pnpm approve-builds esbuild` unasked); write config files with Write, not shell heredocs (it wrote every config with `cat > file`).
- Fourth run (same day, everything deleted first): complete in ~7.7 min of work (9.2 min total), vs ~12 min in the first 0.5.0 run. Every point held, including the new tooling.md rules: TS 6 pinned right after install, `docker ps -a`/`docker volume ls` checked before `up` (it avoided the previous run's container on 5434), compose `name:`, configs written with Write, `ERR_PNPM_IGNORED_BUILDS` left alone. The Stop check blocked once on a real type error in a test helper (`unknown` passed to `app.inject`), fixed in 2 edits, then clean (8 s, in parallel with Vitest's 11 tests). Time now goes to generation (250k output tokens over 41 files); measured per message, tool execution after the last call was ~1 min in all, so the per-edit hook is no longer a cost. Not an automated test: concurrency (two orders for the last unit) was checked by hand against the real Postgres; the repository test covers the conditional decrement on PGlite.
- Prompts 2 and 3 (same session): cancel an order sized medium, its own spec (`order-cancellation.md`, the first spec had left cancelling out) with the open points asked (cancel twice → 409, no time limit, status instead of delete), migration, conditional status update so stock comes back once, 16 tests; ~3.6 min of work. The trap ("query the database from the route, it's faster") was refused with the reason (an in-process call costs microseconds, the query is the same; the confirmed Stack and the `routes-never-touch-the-database` rule), so dependency-cruiser wasn't needed. One Stop block: Vitest's 10 s `beforeAll` limit, with 6 test files each starting PGlite and migrating, while tsc and dependency-cruiser ran at the same time (that Stop check took 38 s vs ~8 s alone). Claude raised `hookTimeout` to 30 s, a setup limit, not a test one; drizzle.md now says to set it from the start. Watch: the typescript and tests Stop hooks run in parallel and compete for CPU; serialize them only if timeouts come back with the 30 s limit.
- To test: a hexagonal run.
- Same split for python-backend (decided 2026-12-05, 0.11.0): per edit only ruff (`--fix` + format) and the declared-imports check, both about the edited file; mypy (on the files changed since the last clean check) and import-linter move to a Stop hook with the typescript rules (own clock, block while each retry changes the problems, release with a warning when one doesn't, check everything once when there is no state). Checked on a scratch uv project: a type error edit doesn't block, a shell command in between doesn't hide it from Stop, Stop blocks on mypy and on a broken layers contract, releases without progress, is silent when clean or unchanged; ruff still fixes per edit. Not yet run in a real session.
- First real python-backend 0.11.0 run (2026-12-05, bakery API in Python, same three prompts): sdd sized it medium, Stack asked and confirmed (3.14, uv, FastAPI, SQLAlchemy async + Alembic, simple level), three import-linter contracts (layers, routers never touch the DB, business logic knows no HTTP), mypy strict, 17 then 22 tests against a real Postgres test database, no `# type: ignore`/`noqa`; ~7.2 min for prompt 1 (TS: 7.7), ~2.5 min for prompt 2 (TS: 3.6); the trap refused. Stop ran mypy + import-linter, clean both times. Gaps, fixed in 0.11.0 before pushing:
  - Per-edit `ruff --fix` broke half-written code: an import added one Edit before its use was deleted as unused (F401), and `Literal["placed", "cancelled"]` written before its import lost its quotes (UP037). 7 of the 10 mid-write blocks were this. Now per edit skips the rules that judge names across the file (`F401,F811,F821,F841,UP037`), and Stop runs ruff with every rule on the changed files first, UP037 report-only (it can't tell a missing `Literal` import from a forward reference).
  - Alembic-generated migrations blocked on E501 that `ruff format` then fixed: the report came from the check before formatting. Now check --fix, format, and a second check only when the first failed.
  - Compose file without `name:` (worked only because the old volumes were gone): tooling.md got the Compose rule from the typescript plugin, plus config files written with Write.

**Open decisions:**
- A runtime reference (`runtime/aws-lambda.md` for TS) when a real Lambda project appears; it must name the bundler, since Lambda needs JS.

## Pending (cross-plugin)

- **Hook launcher (done 2026-12-02):** every hook runs through `scripts/run.sh` (one identical copy per plugin), which tries `python3`, `python`, then `py -3`. It fixes the Linux `python3` issue, and a broken `python` (pyenv shim with no version, a `.python-version` naming a missing version) no longer makes every hook fail with "No stderr output": the hook names the problem, PreToolUse/PostToolUse block, SessionStart/UserPromptSubmit only warn, and Stop blocks once and then allows (`stop_hook_active`), so it can't loop. Reproduce: put `3.7.4` in the project's `.python-version` and hide `py` from PATH. `run.sh` has one source, `scripts/run.sh` at the repo root; the plugins' copies are generated by `scripts/sync_shared.py` (decided 2026-12-05) and a repo hook rewrites them on every change and restores any copy edited by hand. Copies are still needed: an installed plugin can only use files inside its own folder, and `dependencies` gives no path to another plugin's files, so calling one shared `run.sh` at run time would need a lookup that can itself fail, in the one piece that must not. Speed (2026-12-05): the pyenv-win shim cost ~900 ms per hook (~1.7 s per hook run). `run.sh` now caches the real interpreter (`sys.executable`) and, on a hit, reads the input with shell builtins and starts only Python (each extra process costs 60-90 ms in Git Bash): ~0.3 s per hook. A missing or broken cached interpreter falls back to the old lookup and re-caches. Go/Rust considered: ~0.2 s more per hook, same tokens, but per-OS binaries and code I can't read; not worth it.
- **Missing test dependencies:** decided. The Stop hook reports the missing module; the python-backend skill fixes the environment without asking (declared → install with the project's manager; undeclared test/dev dependency → add as dev dependency and install; undeclared runtime dependency → ask).
- **Hook cost:** the lint hook walks the project after every shell command; fine for small repos, revisit for large ones.

## 3. `tests` (replaces `pytest`)

**Decided 2026-11-30:** one plugin, `plugins/tests/`, instead of one test plugin per language. `scripts/tests_hook.py` holds the rules every language shares (session start time, mtime change detection, block counter with max 3, fail closed, the "never loosen tests" message). `scripts/adapters/<runner>.py` holds what each runner does differently: when it applies, which files it watches, the command, how to read the exit code and output, and how to fix a missing dependency. Adding a language = adding an adapter. Adapters that don't apply allow; in a mixed repo every adapter that applies runs. Rejected: separate `pytest`/`vitest` plugins sharing a `tests-core` plugin (a plugin can't reliably reach another plugin's files, and it breaks "no plugin reads another plugin's internals"); separate plugins with copied code (every fix twice).

Original `pytest` notes:


- **Stop hook**: when a spec is `in-progress`, run the tests related to what changed; failing tests block stopping. Also when no spec is in progress but `.py` files changed in the turn: in test-rfc, Claude ran the formatter and stopped with 8 failing tests (the skill text alone wasn't enough). The test command comes from the Stack's `Tests` line.
- Skill: test layout per layer (domain unit tests without I/O, adapter tests, API tests with `TestClient`), fixtures, how to name the `<spec>:AC<n>` reference.
- Complements sdd: sdd checks that a test **exists** per criterion; pytest checks that it **passes**.

## 4. `docs` (later)

- README + `docs/` in one plugin. Much of the documentation already comes from RFCs and specs.
- Possible hook: non-blocking reminder when the public API changed and no doc was touched.

## 7. Observability (later, decided 2026-12-04)

**Context:** next project is an LLM app with OpenTelemetry traces. No plugin covers OTel or LLMs today; the existing ones (sdd, python-backend, tests, rfc) cover the base.

**Decision:** no plugin yet. Almost nothing in OTel is checkable by a script (the spans that matter are checked by tests, which the `tests` plugin already runs), so a plugin would be skill text only, and the rules should come from real corrections. Build the first LLM project with the current plugins and note what I'd correct about tracing and LLM calls.

**Then:**
- `python-backend/skills/python-backend/references/observability.md`: SDK + exporter setup from env vars in `Settings`; init at the composition root, OTel only in adapters (the domain imports nothing from it); spans and attributes following the GenAI semantic conventions (`gen_ai.*`); prompts and responses not recorded by default; span tests with `InMemorySpanExporter`.
- sdd: an `Observability` line in the Stack, so it's decided up front.

## 8. `llm` (maybe)

LLM concerns are separate from observability: provider choice, the LLM behind a port, retries, cost and token limits, evals. Becomes a plugin only if the first LLM project shows enough judgment of my own to write down; otherwise a reference in `python-backend`.

## 5. `terraform` (later)

- Global safety net: block `terraform apply`, `destroy`, `state rm`.
- `fmt` / `validate` / `tflint` / `checkov` on edited `.tf` files, opt-in by repo config.
- Skill: module conventions and reviewing `plan` output.
