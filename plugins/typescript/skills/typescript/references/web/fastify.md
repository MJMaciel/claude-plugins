---
terms: Fastify, fastify-type-provider-zod, fastify-plugin, `FastifyInstance`, `FastifyPluginAsyncZod`, `ZodTypeProvider`, `setErrorHandler`, `app.inject`, `withTypeProvider`
---

# Fastify

Read only when the project uses Fastify (v5). The neutral backend rules still apply; this file says how to follow them with Fastify. It is the closest thing to FastAPI in Node: schemas on each route validate requests and type the handler.

## App factory

- `src/app.ts` exports `buildApp(deps)`: creates the instance, sets the zod compilers, registers the error handler and one plugin per resource, passing each the services or use cases it needs as plugin options. No clients are created here and no port is opened.
- Request and response schemas are zod, through `fastify-type-provider-zod`. If the project already uses TypeBox or plain JSON Schema, keep it.
- Prefer passing dependencies as plugin options over `app.decorate(...)`: options are typed per plugin and explicit, decorators are global strings. `fastify-plugin` only for a plugin that must share something with its siblings (it breaks encapsulation on purpose).

```ts
import Fastify, { type FastifyInstance } from "fastify";
import { serializerCompiler, validatorCompiler } from "fastify-type-provider-zod";
import type { Config } from "./config.ts";
import { orderRoutes } from "./api/orders.ts";
import type { OrderService } from "./services/orders.ts";
import { errorHandler } from "./api/errors.ts";

export type AppDeps = { readonly config: Config; readonly orders: OrderService };

export function buildApp(deps: AppDeps): FastifyInstance {
  const app = Fastify({ logger: { level: deps.config.LOG_LEVEL, redact: ["req.headers.authorization"] } });
  app.setValidatorCompiler(validatorCompiler);
  app.setSerializerCompiler(serializerCompiler);
  app.setErrorHandler(errorHandler);
  app.register(orderRoutes, { prefix: "/orders", orders: deps.orders });
  return app;
}
```

(Hexagonal: routes and the error handler live in `adapters/http/`, and the deps are use cases.)

## Routes

Each resource is a plugin typed with `FastifyPluginAsyncZod<Options>`, so `request.params`, `request.body` and the return value are typed from the schemas. Always declare a `response` schema: Fastify then serializes only the declared fields, so a persistence row can't leak extra columns.

```ts
import type { FastifyPluginAsyncZod } from "fastify-type-provider-zod";
import type { OrderService } from "../services/orders.ts";
import { OrderOut, OrderParams, toOrderOut } from "./orders.schemas.ts";

export const orderRoutes: FastifyPluginAsyncZod<{ orders: OrderService }> = async (app, { orders }) => {
  app.get("/:id", { schema: { params: OrderParams, response: { 200: OrderOut } } }, async (request) => {
    const order = await orders.get(request.params.id);
    return toOrderOut(order);
  });
};
```

Handlers are `async` and return the value (or `reply.code(201).send(...)` for another status); never mix `return` and `reply.send` in one handler.

## Errors

One handler set with `setErrorHandler` in `api/errors.ts` (simple) or `adapters/http/errors.ts` (hexagonal): business errors by class → status code; requests that failed schema validation → 400 with Fastify's message; anything else → logged with `request.log.error(error)` and answered with a generic 500 that leaks no details. Fastify's `httpErrors`/`reply.code` stay in the HTTP layer.

## Lifecycle and logging

- `src/server.ts`: `loadConfig()`, create the clients, `buildApp(deps)`, `await app.listen({ port, host: "0.0.0.0" })`. On `SIGTERM`/`SIGINT`: `await app.close()` (stops taking requests and waits for the ones in flight), then close the clients, then exit.
- Fastify's logger is pino: `request.log` inside handlers (it carries the request id), `app.log` at startup. Services and use cases don't log through Fastify; if they need to, they receive a small logger type.

## dependency-cruiser

`<web>` is `node_modules/(fastify|@fastify/[^/]+|fastify-[^/]+)/`.

## Tests

API tests build the app with fakes and use `app.inject`, which runs a request in-process without opening a port (no supertest needed):

```ts
const app = buildApp({ config: testConfig, orders: new OrderService(fakeRepos) });
afterAll(() => app.close());

it("order-lookup:AC2 returns 404 for an unknown id", async () => {
  const res = await app.inject({ method: "GET", url: "/orders/unknown" });
  expect(res.statusCode).toBe(404);
});
```

## Setup

```bash
pnpm add fastify fastify-type-provider-zod
```
