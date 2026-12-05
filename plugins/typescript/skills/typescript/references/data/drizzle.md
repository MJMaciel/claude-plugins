---
terms: Drizzle, drizzle-orm, drizzle-kit, PGlite, `pgTable`, `$inferSelect`, `$inferInsert`, `PgDatabase`, `PgQueryResultHKT`, `NodePgDatabase`
---

# Drizzle + drizzle-kit

Read only when the project uses Drizzle ORM. The neutral backend rules still apply; this file says how to follow them with Drizzle on PostgreSQL (`pg` driver). Drizzle is closer to SQLAlchemy Core than to the ORM: queries look like SQL, there is no session, no lazy loading and no implicit unit of work.

## Client and schema

- `src/db.ts` (simple) or `src/adapters/persistence/db.ts` (hexagonal) exports `createDb(url)`: a `pg` `Pool` plus `drizzle(pool, { schema, casing: "snake_case" })`. The entry point calls it once and calls `pool.end()` at shutdown.
- Tables are defined with `pgTable` in `src/models/` (simple) or `adapters/persistence/schema.ts` (hexagonal). Row types are inferred, never written by hand: `type OrderRow = typeof orders.$inferSelect` (what a query returns) and `typeof orders.$inferInsert` (what an insert takes).
- The type repositories receive works for the database, an open transaction and the test database alike:

```ts
import type { PgDatabase, PgQueryResultHKT } from "drizzle-orm/pg-core";
import type * as schema from "./models/index.ts";

export type Executor = PgDatabase<PgQueryResultHKT, typeof schema>;
```

## Repositories and transactions

- Repositories are classes built from an `Executor` (`new OrderRepository(executor)`) and hold every query: `executor.select().from(orders).where(eq(orders.id, id))`, or the relational API (`executor.query.orders.findFirst(...)`) for nested reads. Nothing else imports `drizzle-orm`.
- A missing row is `undefined` (`const [row] = await ...`; `noUncheckedIndexedAccess` makes you check it): the repository returns `undefined` and the service throws the business error.
- Transactions follow the neutral rule (opened outside repositories). The wiring builds the unit of work from Drizzle's `db.transaction`, giving the work repositories bound to the transaction:

```ts
// simple: repositories/index.ts
export type Repositories = { readonly orders: OrderRepository };
export type UnitOfWork = <T>(work: (repos: Repositories) => Promise<T>) => Promise<T>;
export function repositories(executor: Executor): Repositories {
  return { orders: new OrderRepository(executor) };
}

// container.ts
const unitOfWork: UnitOfWork = (work) => db.transaction((tx) => work(repositories(tx)));
```

  A throw inside the callback rolls back; returning commits. In hexagonal, the same function is the persistence adapter's implementation of the `UnitOfWork` port.
- Simple level: repositories return rows. Hexagonal: they map rows to domain entities, and rows never leave the adapter.

## Migrations (drizzle-kit)

- Every schema change: edit the schema, `pnpm exec drizzle-kit generate --name <what>`, read the generated SQL by hand (renames are asked interactively; a rename answered as drop + create loses data), then `pnpm exec drizzle-kit migrate`.
- Never `drizzle-kit push` against a database someone else uses: it applies changes with no migration file. Never edit a migration already applied somewhere; generate a new one.
- `drizzle.config.ts` takes the URL from the config module, not from its own `process.env` reads:

```ts
import { existsSync } from "node:fs";
import { defineConfig } from "drizzle-kit";
import { loadConfig } from "./src/config.ts";

if (existsSync(".env")) process.loadEnvFile();

export default defineConfig({
  dialect: "postgresql",
  schema: "./src/models/index.ts", // hexagonal: ./src/adapters/persistence/schema.ts
  out: "./migrations",
  casing: "snake_case",
  dbCredentials: { url: loadConfig().DATABASE_URL },
});
```

## dependency-cruiser

`<db>` is `node_modules/(drizzle-orm|pg|@electric-sql/pglite)/`.

## Tests

Repository tests run against PGlite, PostgreSQL compiled to WebAssembly running in-process: the same engine as production, no Docker, a fresh database per test file, with the project's own migrations applied:

```ts
import { PGlite } from "@electric-sql/pglite";
import { drizzle } from "drizzle-orm/pglite";
import { migrate } from "drizzle-orm/pglite/migrator";
import * as schema from "../models/index.ts";

const db = drizzle(new PGlite(), { schema, casing: "snake_case" });
await migrate(db, { migrationsFolder: "./migrations" });
```

Starting PGlite and applying the migrations takes seconds per test file, and more when the files start in parallel while other end-of-turn checks run: give the test runner's setup hooks a 30 s timeout in its config from the start (it bounds the setup, like `beforeAll`, not the tests), instead of raising it after a timeout.

When a test needs what PGlite lacks (an extension it doesn't ship, the `pg` driver's own behavior, real concurrency), use a PostgreSQL test container for that test and say why.

## Setup

```bash
pnpm add drizzle-orm pg
pnpm add -D drizzle-kit @types/pg @electric-sql/pglite
```

Package scripts: `"db:generate": "drizzle-kit generate"`, `"db:migrate": "drizzle-kit migrate"`.
