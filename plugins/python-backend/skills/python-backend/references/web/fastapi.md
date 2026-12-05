---
terms: FastAPI, fastapi, Starlette, starlette, `Depends`, `dependency_overrides`, `HTTPException`
---

# FastAPI

Read only when the project uses FastAPI. The neutral HTTP rules in the main skill (section 4) still apply; this file says how to follow them with FastAPI.

## App and routers

- The app is built in a `create_app()` factory in `main.py`: includes the routers, registers the exception handlers and sets the `lifespan` (start and close the database engine and other clients).
- Routers are thin: validate the request schema, call one service/use case, map the result to a response model. No business rules in a router.
- Request/response models are Pydantic, separate from persistence models and domain entities, and mapped explicitly. Always set `response_model` or a return type. From an ORM object: `OrderOut.model_validate(order)` with `from_attributes=True`.
- Use `async def` endpoints with async drivers. Never call blocking I/O (sync DB driver, `requests`, `time.sleep`) inside them; a sync library goes in a plain `def` endpoint or `anyio.to_thread.run_sync`.

## Dependencies

- Settings, sessions, repositories and services/use cases reach the routers through `Depends`. The wiring lives in `dependencies.py` (simple) or `container.py` (hexagonal), never in the routers.
- Per-request resources (e.g. a database session) are `yield` dependencies, so cleanup runs after the response.

## Errors

- The business layer raises its own exceptions (e.g. `OrderNotFound`). Handlers registered with `app.add_exception_handler` map them to status codes (in `main.py`, `api/errors.py` or `adapters/http/errors.py`).
- `HTTPException` is raised only inside the HTTP layer, never in services, use cases or the domain.

## import-linter

In the import-linter contracts, `<web>` is `"fastapi", "starlette"`.

## Tests

API tests run in-process with httpx against the app from the factory, overriding dependencies with fakes and test settings. FastAPI already depends on anyio, so no extra pytest plugin is needed:

```python
# tests/conftest.py
import pytest
from httpx import ASGITransport, AsyncClient

from <pkg>.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def client():
    app = create_app()
    # app.dependency_overrides[...] = ...  (fake repositories, test settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
```

Mark async tests with `@pytest.mark.anyio`. If the project already uses pytest-asyncio, keep it.

## Setup

```bash
uv add "fastapi[standard]"
uv add --dev httpx
```
