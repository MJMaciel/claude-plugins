# Hexagonal level: adapters → application → domain

For projects with real business rules or several integrations. The domain and the use cases are plain Python and are tested without I/O; the web framework, the data access library and external clients are adapters at the edge. Library specifics come from the framework and data access references; the layout below is the same for any of them.

## Layout

```
src/<pkg>/
  main.py              # app factory: includes routers, exception handlers, startup/shutdown of clients
  config.py            # Settings(BaseSettings) + get_settings()
  container.py         # composition root: builds use cases with concrete adapters
  domain/              # pure Python: entities, value objects, domain errors
    orders.py
    errors.py
  application/
    ports.py           # Protocols the use cases need: OrderRepository, PaymentGateway, Clock...
    orders.py          # use cases: one class per action (PlaceOrder, CancelOrder...)
  adapters/
    http/              # inbound: routers, request/response schemas, error handlers
      orders.py
      schemas.py
      errors.py
    persistence/       # outbound: persistence models, repositories implementing ports, mappers, db client
      models.py
      orders.py
      db.py
    <integration>/     # outbound: one folder per external system (payments/, email/...)
tests/
<migrations>/          # the migration tool's folder (e.g. migrations/)
```

## What goes where

| Layer | Contains | Must not import |
|---|---|---|
| `domain` | Entities (`@dataclass(slots=True)`), value objects, invariants, domain errors | Anything outside `domain`: no `application`, `adapters`, `config`, frameworks, Pydantic |
| `application` | Ports (`typing.Protocol`) and use cases that orchestrate domain + ports | `adapters`, the web framework, the data access library, HTTP clients |
| `adapters/http` | Routers/handlers, request/response schemas, mapping of domain errors to HTTP | `adapters.persistence` or other outbound adapters; the data access library |
| `adapters/persistence` | Persistence models, repositories implementing the ports, entity ↔ persistence mapping | `adapters.http`; the web framework |
| `container.py` | The only place that knows concrete adapters and wires them into use cases | (it may import everything) |

## Naming

- Ports are named by what the application needs, not by technology: `OrderRepository`, `PaymentGateway`, `Clock`.
- Adapters are named by technology + port: `SqlAlchemyOrderRepository`, `StripePaymentGateway`, `SystemClock`.
- Use cases are verbs: `PlaceOrder`, with `async def execute(self, command) -> result`. Inputs and outputs are dataclasses from `application` or domain entities, never Pydantic HTTP schemas.
- Fakes for tests implement the same port: `InMemoryOrderRepository` (in `tests/fakes.py`).

## Flow of a request

1. `adapters/http` router validates the request schema and gets the use case from `container.py` (through the framework's dependency injection).
2. It maps the schema to the use case's command and calls `execute`.
3. The use case loads entities through ports, applies domain rules, saves through ports.
4. Domain errors bubble up; handlers in `adapters/http/errors.py` map them to status codes.
5. The router maps the result to a response schema.

Transactions: one unit of work per request, committed by the code that opens it (as in the main skill). Introduce a `UnitOfWork` port only when a use case needs explicit control (e.g. several commits, an outbox).

## import-linter contracts

Add `import-linter` as a dev dependency (`uv add --dev import-linter`), replace `<pkg>`, `<web>` (the web framework's packages) and `<db>` (the data access library's packages) with what the project uses (SKILL.md says where their values come from), and run `uv run lint-imports`. Every internal module a contract names must exist, or import-linter fails with "Module ... does not exist": drop the ones the project doesn't have yet and add them back when they appear.

```toml
[tool.importlinter]
root_package = "<pkg>"
include_external_packages = true

[[tool.importlinter.contracts]]
name = "Layers: adapters > application > domain"
type = "layers"
layers = [
    "<pkg>.adapters",
    "<pkg>.application",
    "<pkg>.domain",
]

[[tool.importlinter.contracts]]
name = "Domain is pure Python"
type = "forbidden"
source_modules = ["<pkg>.domain"]
forbidden_modules = ["<pkg>.config", "<pkg>.container", "<web>", "<db>", "pydantic", "httpx"]

[[tool.importlinter.contracts]]
name = "Application doesn't know frameworks or infrastructure"
type = "forbidden"
source_modules = ["<pkg>.application"]
forbidden_modules = ["<pkg>.container", "<web>", "<db>", "httpx"]

[[tool.importlinter.contracts]]
name = "Inbound adapters don't touch outbound adapters"
type = "forbidden"
source_modules = ["<pkg>.adapters.http"]
forbidden_modules = ["<pkg>.adapters.persistence", "<db>"]
allow_indirect_imports = true  # wiring goes through container.py

[[tool.importlinter.contracts]]
name = "Outbound adapters don't know HTTP"
type = "forbidden"
source_modules = ["<pkg>.adapters.persistence"]
forbidden_modules = ["<pkg>.adapters.http", "<web>"]
```

Add one more `forbidden` contract per new outbound adapter folder when it appears, so adapters stay independent of each other.
