---
terms: SQLAlchemy, sqlalchemy, SqlAlchemy, SQLModel, sqlmodel, Alembic, alembic, `AsyncSession`, `AsyncEngine`, `sessionmaker`, `async_sessionmaker`, `NullPool`
---

# SQLAlchemy + Alembic

Read only when the project uses SQLAlchemy (SQLModel included, since it is built on it). The neutral data access rules in the main skill (section 4) still apply; this file says how to follow them with SQLAlchemy 2.0.

## Engine and session

- Async (`AsyncEngine`, `AsyncSession`, `async_sessionmaker`) when the entry points are async (an ASGI app); sync (`Engine`, `Session`, `sessionmaker`) when they are sync (a serverless function handler, a sync worker). Never both in one project.
- One engine per process, following the main skill's process lifecycle: created at startup and disposed at shutdown in a server (the web framework's lifespan, or the worker's start/stop); at module level in a serverless function, with a small pool (`pool_size=1, max_overflow=0`), or `NullPool` behind a connection proxy or pooler.
- One session per request, job or invocation, from the session maker. The code that opens it commits on success and rolls back on error (a `yield` dependency in a web app, the handler's wiring in a function); repositories never call `commit()`.
- With hexagonal, introduce a `UnitOfWork` port only when a use case needs explicit control (several commits, an outbox).

## Models and queries

- Typed 2.0 models: `DeclarativeBase` subclass, `Mapped[...]` and `mapped_column()`. No legacy `Column` / `declarative_base()` in new code.
- Queries use 2.0 style (`select(...)`, `session.execute`, `session.scalars`), only inside repositories. No `session.query(...)` in new code.
- Avoid lazy loading in async code (it raises at runtime): load what you need with `selectinload` / `joinedload`, or set `lazy="raise"` on relationships.
- Simple level: repositories return ORM models from `models/`. Hexagonal: ORM models live in `adapters/persistence/models.py` and repositories map them to domain entities; ORM models never leave the adapter.

## Migrations (Alembic)

- Every schema change ships with a migration: `uv run alembic revision --autogenerate -m "<what>"`, reviewed by hand before applying (autogenerate misses renames, server defaults and some constraint changes).
- Never edit a migration that was already applied somewhere; write a new one.
- `alembic/env.py` reads the database URL from `Settings`, not from `alembic.ini`.

## import-linter

In the import-linter contracts, `<db>` is `"sqlalchemy"` (add `"sqlmodel"` when the project uses it).

## Setup

```bash
uv add "sqlalchemy[asyncio]" alembic asyncpg   # asyncpg for PostgreSQL; the driver follows the database
uv run alembic init -t async alembic
```
