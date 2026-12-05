# Simple level: api → services → repositories

For CRUD-like services with little business logic. Three layers plus the persistence schema, and a few root modules that wire them. Library specifics (clients, schema definitions, route registration) come from the framework and data access references; the layout below is the same for any of them. It is the Python simple level with `.ts` files.

## Layout

```
src/
  server.ts          # entry point: loadConfig(), create clients, buildApp(), listen, graceful shutdown
  app.ts             # buildApp(deps): registers routes and the error handler; no clients created here
  config.ts          # zod schema over process.env + loadConfig()
  db.ts              # database client factory + transaction helper
  container.ts       # wiring: builds repositories and services once, from the clients
  errors.ts          # business errors (OrderNotFound, ...), shared by services and the error handler
  api/               # routes + request/response schemas, one module per resource
    orders.ts
    orders.schemas.ts
  services/          # business logic; plain classes/functions, no web framework
    orders.ts
    orders.test.ts
  repositories/      # all queries; receive the client or an open transaction
    orders.ts
  models/            # persistence schema (tables), when the library has one
    orders.ts
<migrations>/        # the migration tool's folder
```

`container.ts` is Python's `dependencies.py`, built once at startup instead of per request: services hold no request state, so one instance serves every request, and the per-request part (the transaction) is opened inside the service call.

## What goes where

| Layer | Contains | Must not |
|---|---|---|
| `api` | Routes, request/response schemas, mapping results to responses | Import `repositories`, `models` or the data access library; hold business rules |
| `services` | Business rules, orchestration of repositories, transactions through the helper they receive | Import the web framework or `api`; build queries |
| `repositories` | Queries; return rows typed from `models` | Import `services` or `api`; commit |
| `models` | Table definitions and the row types inferred from them | Import anything above them |

- Routes receive the services they need as arguments (from `buildApp(deps)`), never import `container.ts`.
- Services may return persistence rows, and export the types they return (`export type Order = OrderRow`): routes import types only from `services`, never from `models`, and turn them into response schemas.
- Business errors live in `errors.ts`; the error handler registered in `app.ts` maps them to status codes.

## dependency-cruiser rules

Add `dependency-cruiser` as a dev dependency, write this `.dependency-cruiser.cjs`, and replace `<web>` and `<db>` with the path patterns SKILL.md defines. A rule whose folders don't exist yet simply matches nothing.

```js
// Tests build layers with fakes (an API test builds a service with fake repositories):
// exempt from the layer rules, not from cycles.
const TESTS = "\\.test\\.ts$";

/** @type {import('dependency-cruiser').IConfiguration} */
module.exports = {
  forbidden: [
    { name: "no-circular", severity: "error", from: {}, to: { circular: true } },
    {
      name: "layers-point-down",
      comment: "api > services > repositories > models",
      severity: "error",
      from: { path: "^src/(services|repositories|models)/", pathNot: TESTS },
      to: { path: "^src/api/" },
    },
    {
      name: "repositories-dont-call-services",
      severity: "error",
      from: { path: "^src/(repositories|models)/", pathNot: TESTS },
      to: { path: "^src/services/" },
    },
    {
      name: "models-are-the-bottom",
      severity: "error",
      from: { path: "^src/models/", pathNot: TESTS },
      to: { path: "^src/repositories/" },
    },
    {
      name: "routes-never-touch-the-database",
      severity: "error",
      from: { path: "^src/api/", pathNot: TESTS },
      to: { path: ["^src/(repositories|models|db\\.ts)", "<db>"] },
    },
    {
      name: "business-logic-doesnt-know-http",
      severity: "error",
      from: { path: "^src/(services|repositories|models)/", pathNot: TESTS },
      to: { path: "<web>" },
    },
    {
      name: "only-the-entry-point-wires",
      severity: "error",
      from: { pathNot: "^src/server\\.ts$" },
      to: { path: "^src/container\\.ts$" },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    tsConfig: { fileName: "tsconfig.json" },
    tsPreCompilationDeps: true,
  },
};
```

`tsPreCompilationDeps: true` counts `import type` too: a route that imports a repository's type still breaks the rule, which is the point.

## When it outgrows this level

Signs: services full of rules that need a database to test, several external integrations mixed into services, the same rule duplicated across services. Then propose moving to hexagonal as its own change (an RFC with sdd), not bit by bit inside a feature.
