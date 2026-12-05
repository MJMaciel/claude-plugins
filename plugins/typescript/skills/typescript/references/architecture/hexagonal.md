# Hexagonal level: adapters → application → domain

For projects with real business rules or several integrations. The domain and the use cases are plain TypeScript and are tested without I/O; the web framework, the data access library and external clients are adapters at the edge. Library specifics come from the framework and data access references; the layout below is the same for any of them. It is the Python hexagonal level with `.ts` files.

## Layout

```
src/
  server.ts              # entry point: loadConfig(), create clients, buildApp(), listen, graceful shutdown
  app.ts                 # buildApp(deps): registers inbound adapters and the error handler
  config.ts              # zod schema over process.env + loadConfig()
  container.ts           # composition root: builds use cases with concrete adapters
  domain/                # plain TypeScript: entities, value objects, domain errors
    orders.ts
    errors.ts
  application/
    ports.ts             # types the use cases need: OrderRepository, PaymentGateway, Clock...
    orders.ts            # use cases: one class per action (PlaceOrder, CancelOrder...)
    orders.test.ts       # tested with the fakes below
  adapters/
    http/                # inbound: routes, request/response schemas, error handler
      orders.ts
      schemas.ts
      errors.ts
    persistence/         # outbound: table schema, repositories implementing ports, mappers, db client
      schema.ts
      orders.ts
      db.ts
    <integration>/       # outbound: one folder per external system (payments/, email/...)
tests/
  fakes.ts               # InMemoryOrderRepository, FixedClock... implementing the ports
<migrations>/            # the migration tool's folder
```

## What goes where

| Layer | Contains | Must not import |
|---|---|---|
| `domain` | Entities and value objects (`type`s + functions, or classes that guard invariants), domain errors | Anything outside `domain`: no `application`, `adapters`, `config`, frameworks, zod |
| `application` | Ports (`type` or `interface`) and use cases that orchestrate domain + ports | `adapters`, the web framework, the data access library, HTTP clients |
| `adapters/http` | Routes, request/response schemas, mapping of domain errors to HTTP | `adapters/persistence` or other outbound adapters; the data access library |
| `adapters/persistence` | Table schema, repositories implementing the ports, entity ↔ row mapping | `adapters/http`; the web framework |
| `container.ts` | The only place that knows concrete adapters and wires them into use cases | (it may import everything) |

## Naming and TypeScript shape

- Ports are named by what the application needs, not by technology: `OrderRepository`, `PaymentGateway`, `Clock`. A port is a TypeScript type: any object with the right methods satisfies it (structural typing, like Python's `Protocol`), so adapters don't `implements` anything unless it helps readability.
- Adapters are named by technology + port: `<Library>OrderRepository`, `StripePaymentGateway`, `SystemClock`.
- Use cases are verbs: `class PlaceOrder` with `async execute(command: PlaceOrderCommand): Promise<Order>`. Inputs and outputs are types from `application` or domain entities, never HTTP schemas.
- IDs that must not be mixed up are branded: `type OrderId = string & { readonly __brand: "OrderId" }`, created only by one function that validates them (like `NewType` in Python, checked by tsc).
- Fakes for tests implement the same port, in `tests/fakes.ts`.

## Flow of a request

1. The route in `adapters/http` validates the request against its schema and calls the use case it received from `buildApp(deps)`.
2. It maps the request to the use case's command and calls `execute`.
3. The use case loads entities through ports, applies domain rules, saves through ports.
4. Domain errors bubble up; the error handler in `adapters/http/errors.ts` maps them to status codes.
5. The route maps the result to a response schema.

Transactions: as the main backend rules say, a `UnitOfWork` port (`run<T>(work: (repos: Repositories) => Promise<T>): Promise<T>`) when a use case writes more than once; the persistence adapter implements it with the library's transaction.

## dependency-cruiser rules

Add `dependency-cruiser` as a dev dependency, write this `.dependency-cruiser.cjs`, and replace `<web>` and `<db>` with the path patterns SKILL.md defines. A rule whose folders don't exist yet simply matches nothing.

```js
/** @type {import('dependency-cruiser').IConfiguration} */
module.exports = {
  forbidden: [
    { name: "no-circular", severity: "error", from: {}, to: { circular: true } },
    {
      name: "domain-is-pure",
      severity: "error",
      from: { path: "^src/domain/" },
      to: { path: ["^src/(application|adapters)/", "^src/(config|container|app|server)\\.ts$", "<web>", "<db>", "node_modules/zod/"] },
    },
    {
      name: "application-knows-no-infrastructure",
      severity: "error",
      from: { path: "^src/application/" },
      to: { path: ["^src/adapters/", "^src/(container|app|server)\\.ts$", "<web>", "<db>"] },
    },
    {
      name: "inbound-adapters-dont-touch-outbound",
      severity: "error",
      from: { path: "^src/adapters/http/" },
      to: { path: ["^src/adapters/(?!http/)", "<db>"] },
    },
    {
      name: "outbound-adapters-dont-know-http",
      severity: "error",
      from: { path: "^src/adapters/(?!http/)" },
      to: { path: ["^src/adapters/http/", "<web>"] },
    },
    {
      name: "outbound-adapters-are-independent",
      severity: "error",
      from: { path: "^src/adapters/([^/]+)/" },
      to: { path: "^src/adapters/", pathNot: "^src/adapters/$1/" },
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

`$1` in the last adapter rule is the folder the import comes from: an adapter may import its own files, never another adapter's. Shared helpers between adapters are a sign one adapter is two; ask before adding an `adapters/shared/`.
