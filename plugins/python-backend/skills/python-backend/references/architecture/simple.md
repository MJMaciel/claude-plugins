# Simple level: api → services → repositories

For CRUD-like services with little business logic. Three layers plus the persistence models, and a few root modules that wire them. Library specifics (sessions, ORM models, dependency injection) come from the framework and data access references; the layout below is the same for any of them.

## Layout

```
src/<pkg>/
  main.py           # app factory: routers, exception handlers, startup/shutdown of clients
  config.py         # Settings(BaseSettings) + get_settings()
  db.py             # database client + per-request unit of work (commit/rollback)
  dependencies.py   # wiring: builds services with their repositories per request
  errors.py         # business exceptions (OrderNotFound, ...), shared by services and handlers
  api/              # routers/handlers + request/response schemas, one module per resource
    orders.py
    schemas/orders.py
  services/         # business logic; plain classes/functions, no web framework
    orders.py
  repositories/     # all queries; receive the unit of work (session/connection)
    orders.py
  models/           # persistence models (ORM tables), when the library has them
    orders.py
tests/
<migrations>/       # the migration tool's folder (e.g. migrations/)
```

## What goes where

| Layer | Contains | Must not |
|---|---|---|
| `api` | Routers/handlers, request/response schemas, exception handlers | Import `repositories`, `models` or the data access library; hold business rules |
| `services` | Business rules, orchestration of repositories | Import the web framework or `api`; build queries |
| `repositories` | Queries with the session/connection; return persistence models | Import `services` or `api`; commit |
| `models` | Persistence model definitions | Import anything above them |

- Services receive their repositories in `__init__`; `dependencies.py` builds them per request from the unit of work in `db.py`.
- Services may return persistence models; the HTTP layer turns them into response schemas.
- Business errors live in `errors.py` and are mapped to HTTP in `main.py` (or `api/errors.py`).

## import-linter contracts

Add `import-linter` as a dev dependency (`uv add --dev import-linter`), replace `<pkg>`, `<web>` (the web framework's packages) and `<db>` (the data access library's packages) with what the project uses (SKILL.md says where their values come from), and run `uv run lint-imports`. Every internal module a contract names must exist, or import-linter fails with "Module ... does not exist": drop the ones the project doesn't have yet and add them back when they appear.

```toml
[tool.importlinter]
root_package = "<pkg>"
include_external_packages = true

[[tool.importlinter.contracts]]
name = "Layers: api > services > repositories > models"
type = "layers"
layers = [
    "<pkg>.api",
    "<pkg>.services",
    "<pkg>.repositories",
    "<pkg>.models",
]

[[tool.importlinter.contracts]]
name = "Routers never touch the database"
type = "forbidden"
source_modules = ["<pkg>.api"]
forbidden_modules = ["<pkg>.repositories", "<pkg>.models", "<db>"]
allow_indirect_imports = true  # wiring goes through dependencies.py

[[tool.importlinter.contracts]]
name = "Business logic doesn't know about HTTP"
type = "forbidden"
source_modules = ["<pkg>.services", "<pkg>.repositories", "<pkg>.models"]
forbidden_modules = ["<web>"]
```

## When it outgrows this level

Signs: services full of rules that need a database to test, several external integrations mixed into services, the same rule duplicated across services. Then propose moving to hexagonal as its own change (an RFC with sdd), not bit by bit inside a feature.
