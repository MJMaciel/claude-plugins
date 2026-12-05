# Backend

Read before writing code in a Node/TypeScript backend (APIs, services, workers). These rules are framework-neutral: how to follow them with a specific web framework, data access library or runtime comes from the reference SKILL.md's table links for it. The user already knows these rules from Python backends, so when one applies, say in one line what the TypeScript version looks like.

## Architecture level

Two levels, the same ones the user uses in Python, picked by size. Over-engineering a CRUD is as wrong as a domain buried in route handlers.

| Level | When | Layers |
|---|---|---|
| **Simple** | CRUD-like resources, little business logic, one database, few or no integrations | `api → services → repositories` |
| **Hexagonal** | Real business rules worth testing without I/O, several integrations (DB + queue + external APIs), or adapters likely to change | `adapters → application → domain` |

- The repo's current layout and the Stack's `Architecture` line decide. Propose a level only for a new project or a repo with no structure yet, with one line of reasoning, and let the user confirm.
- When unsure, propose **simple**: moving to hexagonal later is a planned change (an RFC with sdd), not a drift.
- Never mix both in one project, and never add hexagonal pieces (ports, use cases) to a simple project "just in case".
- Rule shared by both levels: **the HTTP layer never touches the database** and **business logic never imports the web framework**.

Each level's folders, what goes in each layer and its dependency-cruiser rules are in its architecture file (SKILL.md links both). Read the one that applies before writing code.

## Config

- One `src/config.ts` that parses `process.env` with a zod schema once, at startup, and exports the typed result (`type Config = z.infer<typeof ConfigSchema>`). Required values have no default, so the process fails at startup when one is missing. Like pydantic-settings: one class, validated once.
- `loadConfig(env = process.env)` is called in the entry point and the result is passed in (to the app factory, the composition root). No `process.env` anywhere else; Biome's `noProcessEnv` rule enforces it (see tooling).
- `.env` is gitignored and loaded by Node itself (`node --env-file-if-exists=.env`), no dotenv package. `.env.example` is committed and lists every variable with a dummy value; update it whenever a setting is added.
- Secrets never reach logs: redact them in the logger config.

## Process lifecycle

- Clients (database pool, HTTP clients, cloud SDKs) are created once per process and reused: built in the entry point at startup, closed at shutdown. The entry point listens for `SIGTERM`/`SIGINT`, stops taking requests, closes the app and the clients, then exits.
- One unit of work per request, job or invocation. Anything stored between them is a cache, never state the next call depends on.
- Event consumers (queues, streams, schedules) assume a message can arrive more than once: handling it twice must give the same result.
- An unhandled promise rejection crashes Node: let it, and let the process manager restart it. Never swallow errors with an empty `catch`.

## Data access (any library)

- The database client follows the process lifecycle above. When many processes open connections (serverless, many workers), keep each pool small and use a connection proxy or pooler when the database needs one.
- Repositories own every query: no query building or client use outside them. What they return depends on the level (rows of the persistence schema in simple, domain entities in hexagonal); either way the HTTP layer maps results to response schemas and never imports persistence types.
- Transactions: writes that must hold together run in one transaction, opened **outside** the repositories (the service receives a `transaction` function in simple; a `UnitOfWork` port in hexagonal) and committed by the code that opened it. Repositories receive the client or the open transaction and never commit.
- Every schema change ships with a migration in the project's migration tool, reviewed by hand before applying. Never edit a migration that was already applied somewhere.

## HTTP layer and other entry points (any framework or runtime)

- Handlers are thin: validate the request, call one service/use case, map the result to a response schema. No business rules in a handler. A serverless handler or an event consumer is an entry point like a route: same rule.
- Request/response schemas are separate from persistence types and domain entities, and mapped explicitly. They are validated at runtime (TypeScript types disappear at runtime, so a type alone validates nothing coming from outside).
- Errors: the business layer throws its own error classes (`class OrderNotFound extends Error`), mapped to status codes only at the HTTP edge, in one error handler. HTTP errors are thrown only inside the HTTP layer.
- The app is built by a factory (`buildApp(deps)`) that receives its dependencies, so tests build it with fakes. The entry point (`src/server.ts`) is the only file that loads config, creates clients, builds the app and listens.
- Logging: one structured logger (the framework's, or pino), with the request id on every line. Never `console.log` (Biome's `noConsole` rule enforces it).

## TypeScript on the backend

- **Runtime**: Node runs `.ts` files itself (type stripping), so there is no build step: `node --watch src/server.ts` in development, `node src/server.ts` in production. `tsc` only checks types. This needs code that only *erases* types (`erasableSyntaxOnly` in tsconfig): no `enum`, no `namespace`, no constructor parameter properties (`constructor(private repo: X)`); declare the field and assign it. A deploy target that needs a bundle (serverless) builds one with the bundler its runtime reference names.
- **Imports**: relative, with the `.ts` extension (`import { placeOrder } from "../application/orders.ts"`), and `import type` for types only (`verbatimModuleSyntax` enforces it). No `@/` alias: Node doesn't read tsconfig `paths`.
- **Dates and money**: `Date` only at the edges; amounts in integer minor units (cents) or a decimal library, never floats.
- Classes are fine for services, use cases and adapters (they mirror Python and read well); entities and values are plain `type`s with functions, or classes when they guard invariants.

## Tests

- If the project has specs in `specs/`, a test that verifies an acceptance criterion keeps the reference `<spec-slug>:AC<n>` in its name (`it("order-lookup:AC2 returns 404 for an unknown id", ...)`).
- Business logic (services or domain/application) is tested without HTTP or a real database: fakes or in-memory repositories implementing the same type.
- API tests run in-process against the app from the factory, with fakes and a test config passed in, without opening a port (how: the web framework's reference).
- Repository tests run against a real database of the same engine (how: the data access reference). If none is available, say they're missing rather than testing against another engine as if it were the real one.
