---
name: typescript
description: Conventions for writing and changing TypeScript projects, frontend (Next.js App Router + React + Tailwind CSS) and backend (Node APIs, services and workers, with framework-neutral rules and one reference per library: Fastify, Drizzle), and teaching the user TypeScript along the way. Detects the project's stack from the repo first and only proposes defaults for what the repo doesn't say (Node LTS rule, pnpm, Biome, tsc strict, Vitest, dependency-cruiser, zod config). Backends get the same simple or hexagonal architecture levels as Python backends, enforced by dependency-cruiser. Explains each TypeScript, React or Node decision in one or two lines, mapped to Python when there is an equivalent. Use this skill whenever the user asks to build, add, change or refactor code in a TypeScript/JavaScript project (e.g. "create a Next.js site", "add a gallery page", "create a Fastify API", "add an endpoint", "agregá un componente", "agregá un repositorio"), when the sdd skill fills in the Stack of a Node/TypeScript project, or when the user asks about the layout, config, components, data access or tooling of a TS project. Works with requests in any language.
---

# TypeScript

The goal: well-structured TypeScript that follows the project's own choices, and a user who learns TS by reading what you write. **The repo always wins.** The defaults below are only proposals for what the repo doesn't say yet.

Talk to the user in their language. **Code is always in English**: identifiers, comments, UI-independent messages, commit messages. User-facing text on a site is in the site's language (an Argentine client's site is in Spanish), kept in one place per page or in a content module, not scattered through logic.

The user knows Python well and is learning TypeScript. **They can't review TS yet**, so the hooks (section 7) block everything a tool can check, and you explain the rest (section 5).

## 0. Size the change first

Before changing any code (not before reading or reviewing it), if the `sdd` skill is available, invoke it and size the change with it: small goes ahead; medium or large means asking spec-or-no-spec in the chat **before the first edit**. Creating a new project is never small.

## 1. Read the repo first

| Topic | Where to look |
|---|---|
| Node version | `.nvmrc`, `.node-version`, `engines.node` in `package.json`, `FROM node:` in Dockerfiles |
| Package manager | Lockfile (`pnpm-lock.yaml`, `package-lock.json`, `yarn.lock`, `bun.lock`), `packageManager` in `package.json` |
| Framework | Dependencies: `next`, `react` + `vite`, `astro`, `fastify`, `@nestjs/core`… |
| Lint/format | `biome.json(c)`, `eslint.config.*`, `.prettierrc*` |
| Types | `tsconfig.json` (`strict`, `noUncheckedIndexedAccess`, `paths`) |
| Styling | `tailwindcss` / `@tailwindcss/postcss` dependency, `*.module.css`, CSS-in-JS libraries |
| Tests | `vitest`, `jest`, `@testing-library/*`, `@playwright/test` dependencies and their config files |
| Boundaries | `.dependency-cruiser.*` |
| Architecture (backend) | Folders under `src/` (`api/ services/ repositories/` or `domain/ application/ adapters/`), the dependency-cruiser rules |
| Data access (backend) | Dependencies (`drizzle-orm`, `prisma`, `kysely`, `typeorm`, `pg`, `mongodb`…), migration folders and configs (`migrations/`, `drizzle.config.ts`, `prisma/`) |
| Config (backend) | A config module, `.env.example`, scattered `process.env` reads |
| Runtime (backend) | `Dockerfile`/compose (long-running server), `serverless.yml`, SAM/CDK templates, build scripts (`tsc` emit, `tsup`, `esbuild`) |

If the sdd plugin is in use, its `## Stack` section in `CLAUDE.md` already records most of this: read it, don't redo it.

What the repo shows is followed even if it differs from the defaults (npm instead of pnpm, ESLint + Prettier instead of Biome, CSS Modules instead of Tailwind, Pages Router instead of App Router). Don't migrate tools or layouts as a side effect of a feature: say it in one line and leave it for its own change.

## 2. Defaults (only for what the repo doesn't say)

**Lint, format, types and tests are never a question.** The hooks run them (section 7). A project with no Biome config gets the `biome.json` from [references/tooling.md](references/tooling.md) without asking (say it in one line); the same for the strict `tsconfig.json` options.

**`none` is a gap, not a decision** for everything else: propose it once with its default; if the user declines, write `none (by choice)` in the Stack so it isn't asked again.

With sdd, each default goes into the Stack as `TBD: <proposal>` and the user confirms it; never pick silently.

| Topic | Python equivalent | Default |
|---|---|---|
| Node version | Python version | Newest **even** major that has reached LTS. Node N (even) ships in April of year 2013 + N/2 and enters LTS that October, so: month ≥ 10 → `2 × (year − 2013)`, otherwise `2 × (year − 2014)`. Example: Dec 2026 → 26. Pin it in `.nvmrc` and `engines.node`. |
| Package manager | uv | pnpm. Every command goes through it: `pnpm add`, `pnpm add -D`, `pnpm exec`, never `npm install -g`. If pnpm isn't installed, ask the user to install it (`npm install -g pnpm`): installing global tools is their call. |
| Modules | — | ESM only: `import`/`export`, never `require` (config files that must be CommonJS use `.cjs`). `"type": "module"` in `package.json` outside Next.js. |
| Lint/format | ruff | Biome (lint + format + import sorting in one tool). |
| Types | mypy strict | `tsc --noEmit`, `strict: true` + `noUncheckedIndexedAccess`. |
| Tests | pytest | Vitest + Testing Library (unit and component). Playwright for end-to-end only when the project needs it. |
| Boundaries | import-linter | dependency-cruiser. |
| Frontend framework | — | **Next.js (App Router)** for sites that need SEO or prerendered pages (portfolios, marketing, content). Vite + React for apps behind a login where SEO doesn't matter. |
| Styling | — | Tailwind CSS (v4, CSS-first config). |
| Backend framework | FastAPI | Fastify, with zod schemas. |
| Data access (backend) | SQLAlchemy + Alembic | Drizzle + drizzle-kit migrations. The database itself (PostgreSQL proposed) is always asked. |
| Config (backend) | pydantic-settings | One zod-validated config module (see the backend rules). |
| Runtime (backend) | — | A long-running Node server that runs the `.ts` files directly (no build step). Serverless only when the user asks or the repo already deploys that way. |
| Architecture (backend) | Same | Not a default: simple or hexagonal, chosen per project (section 3) and recorded in the Stack. |

Tool versions live in the project's `package.json` and lockfile, never in this skill.

## 3. Project kind

- **Frontend** (Next.js, React): read [references/frontend.md](references/frontend.md) before writing code. Three of its rules apply before the first page is built: the **design process** in [references/design.md](references/design.md) (every visual decision recorded in the project's `DESIGN.md`, asked from the general to the particular, and a navigable prototype approved before the spec), **placeholder content** (missing contact or social data is `null` and renders nothing; never a made-up handle, number or URL that could belong to someone) and **missing material** (never draw fake plans, renders or before/after images; the feature stays hidden until the real material exists, and the user is told what to provide).
- **Backend** (APIs, services, workers): read [references/backend.md](references/backend.md) before writing code: the architecture level, config, process lifecycle, data access, HTTP layer, TypeScript on Node and tests, all framework-neutral. Then the level's file, which has the layout and the dependency-cruiser rules:
  - Simple (`api → services → repositories`): [references/architecture/simple.md](references/architecture/simple.md)
  - Hexagonal (`adapters → application → domain`): [references/architecture/hexagonal.md](references/architecture/hexagonal.md)
- **Tooling for a new project** (create, configs, scripts): [references/tooling.md](references/tooling.md).

**Backend framework, library and runtime references.** How to follow the neutral backend rules with a specific library lives in one reference each. Read every one the project uses (two databases → both):

| Kind | The project uses | Read |
|---|---|---|
| Web framework | Fastify | [references/web/fastify.md](references/web/fastify.md) |
| Data access | Drizzle ORM + drizzle-kit | [references/data/drizzle.md](references/data/drizzle.md) |

The dependency-cruiser rules in the level files use two placeholders, path patterns for a package's files under `node_modules` (they match pnpm's nested layout too): `<web>`, the web framework's packages, and `<db>`, the data access library's and its driver's packages. Each reference above gives its value; for a library with no reference, write `node_modules/(<package>|<other package>)/` with its package names.

A library or runtime with no reference (Express, Hono, Prisma, Kysely, TypeORM, AWS Lambda…) gets the neutral rules with its own idioms and docs. Never carry another reference's patterns into it, and never switch libraries as a side effect. **NestJS** brings its own structure (modules, providers, decorators, its own DI): there its conventions win, the levels apply only if the user asks, and it needs a build step (its decorators aren't erasable syntax), so its tsconfig differs from the backend one in tooling.

## 4. TypeScript rules (every project)

- **No `any`.** Use `unknown` for data from outside (JSON, `fetch`, `localStorage`, form input) and narrow it, or parse it with zod when the shape matters. `any` disables the checker for everything it touches.
- **No `as` casts or `!` non-null assertions** to make an error go away. Narrow with `if`, `in`, `typeof` or a type guard. Allowed: `as const`, and `satisfies` (checks a value against a type without widening it).
- **`type` by default**, `interface` only for object shapes meant to be extended or merged. Be consistent within a file.
- **Unions of literals instead of `enum`**: `type Category = "residential" | "commercial"`, or a `const` array + `(typeof list)[number]` when the values are also needed at runtime.
- **Discriminated unions** for states (`{ status: "loading" } | { status: "error"; message: string } | { status: "ok"; data: T }`), checked exhaustively with `switch` + a `never` default.
- **Explicit return types** on exported functions; inferred inside a function body.
- **`readonly`** on props and data that shouldn't change (`readonly Project[]`).
- **Named exports**, except where the framework requires a default export (Next.js `page.tsx`, `layout.tsx`, configs).
- **Async**: always `await` or return a promise, never leave one floating; `Promise.all` for independent work; `try/catch` only where you can do something useful with the error.
- **Write imported files first.** When creating several files, write the ones that others import (types, `lib`, components) before the files that import them (pages, layouts): easier to follow, and nothing half-written is left if the turn stops early.
- **Imports**: in a frontend, the path alias `@/` → `src/` (from `tsconfig.json` `paths`) instead of `../../..`. In a backend that Node runs directly, relative imports with the `.ts` extension (Node doesn't read `paths`; see the backend rules).
- **Complexity**: functions and components small enough to read at once. Biome's cognitive complexity limit is 15; a component over ~150 lines or with more than one responsibility gets split. A function you didn't touch that breaks the limit: mention it, don't refactor unasked.
- Dependencies are added with the package manager, never by editing the lockfile. **Ask before adding a runtime dependency**; dev dependencies (types, test and lint tools) need no question.

## 5. Teach as you go

The user is learning TypeScript and React from your code. When you make a decision that is specific to TS, React or Next.js, or a structural one, explain it **in the chat** in one or two lines, mapped to Python when there is an equivalent. Examples:

- "`type Project = {...}`: like a `TypedDict`/dataclass without runtime cost; it disappears at build time, so it validates nothing at runtime."
- "Union `"residential" | "commercial"`: like `Literal["residential", "commercial"]`; tsc rejects any other string."
- "`unknown` instead of `any`: like a value you must `isinstance`-check before using."
- "Server Component (no `"use client"`): renders on the server/at build time and sends HTML, zero JS; there's no Python equivalent, think of a Jinja template that can `await`."
- "`"use client"` here because the lightbox needs `useState` (state that lives in the browser)."
- "`z.infer<typeof OrderIn>`: the zod schema validates at runtime and gives the type for free, like a Pydantic model; a plain `type` would only exist for tsc."
- "`OrderRepository` is a `type` with methods: any object with those methods fits, like a `Protocol`; no `implements` needed."
- "`async`/`await` works like in Python, but Node has one event loop for everything and no `asyncio.run`: a forgotten `await` doesn't fail, it just runs later."

Rules: only for the **first** time a concept shows up in the session, not every line; never as comments in the code or docs in the repo; a short "Conceptos nuevos" list at the end of a turn that introduced several is fine. If the user asks for more depth, give it.

## 6. Tests

- If the project has specs in `specs/`, a test that verifies an acceptance criterion keeps the reference `<spec-slug>:AC<n>` in its name or description (`it("project-gallery:AC2 opens the lightbox on click", ...)`). Carry references over when renaming tests.
- Pure logic (`src/lib`, data helpers) gets unit tests with Vitest. Client components get Testing Library tests that use the component the way a user does (`getByRole`, `userEvent`), never internal state.
- Async Server Components can't be rendered by Testing Library: test the logic they call, and cover the page end to end with Playwright when the project has it. Say what isn't covered instead of faking it.
- Backends: business logic with fakes, API tests in-process, repository tests on the real engine (the backend rules and each library's reference say how).
- Test files sit next to the code: `gallery.tsx` → `gallery.test.tsx`.

## 7. Lint, types and tests run by themselves

Hooks do this on every turn, with no questions and no permission prompts:

- **After every TS/JS edit** (typescript hook): `biome check --write` on the file, always (project config, or the skill defaults when there is none; a project that uses ESLint + Prettier instead gets those). The file may change under you (autofix, formatting): re-read it before editing again. When the hook reports problems, fix them before anything else.
- **When the turn ends** (typescript hook): if TS/JS files changed since the last clean check, `tsc --noEmit` on the project when `tsconfig.json` exists, and dependency-cruiser when it is configured. They read the whole project, so they run once the code is complete, not after each file. The turn can't end while they fail: fix what they report, then finish again.
- **When the turn ends** (tests plugin's Stop hook): if any TS/JS file changed since the last passing run, Vitest runs, and the turn can't end while it fails.

Since types and layers are checked at the end, get them right while writing: follow the level's layer rules and type every boundary as you go, instead of leaving it to the final check.

**Change code and config with the Edit and Write tools** (`package.json`, `tsconfig.json`, `biome.json`… included), never with shell scripts or heredocs that write files. Shell commands are for running tools (pnpm, next, scaffolding).

**Never run the checks by hand to verify your work** (`biome`, `tsc`, `vitest`, `pnpm lint`, `pnpm test`, `next build` "to confirm"): the hooks already ran them, or will when the turn ends. **A hook that stays silent means that check passed**: after fixing what Biome reported, the next silent edit is the confirmation; after fixing what tsc or dependency-cruiser reported at the end of the turn, finishing again is the confirmation. Don't re-run `biome check` or `tsc` yourself. Route types are the hook's job too: in Next.js projects it runs `next typegen` before `tsc` when routes change, so don't run it yourself. Run a check by hand only to debug a failure a hook reported, narrowed to that failure. `next build` is fine when a spec criterion asks for the build itself (e.g. "produces a static export"). If you think a hook didn't run, say so to the user.

Rules for what the hooks report:
- Fix the cause. Never `// biome-ignore`, `// eslint-disable`, `@ts-ignore`, `@ts-expect-error`, `any`, `as` casts, loosened `tsconfig`/Biome/dependency-cruiser rules, or skipped/deleted tests to get green.
- Problems in code you didn't touch, or failures that predate your change: name them and ask whether to fix them now or later.
- A hook that says it can't validate (tool missing, crash): stop and tell the user.
- **"Declared but not installed" / missing `node_modules`**: run the project's install command (`pnpm install`) yourself. **A missing dev dependency** (a type package, test or lint tool): add it with `pnpm add -D` yourself. **A runtime package application code imports but isn't declared**: ask the user. Say in one line what you installed.
- **When a frontend feature or site is finished**, the closing message includes a short "Compared with DESIGN.md" list: take screenshots of the main pages and say which recorded decisions the site doesn't follow and why (missing material, a technical limit), plus one line naming the decisions still `default`. This is separate from sdd's list of what was proposed and isn't built: both go in.
- When you changed TS/JS files, end the turn with one line built from what the hooks already told you, without claiming what hasn't run yet: the end-of-turn checks run after your closing message (e.g. "Biome clean on every edit; tsc, dependency-cruiser and the tests run as I finish, and I fix anything they report").
