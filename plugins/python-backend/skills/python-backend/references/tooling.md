# Tooling for a new project

Only for projects that don't have this configured yet. An existing project's config is never rewritten to match this file; propose changes separately.

## Setup with uv

```bash
uv init --package <name>          # src/<pkg>/ layout + pyproject.toml
uv python pin 3.X                 # the version settled in the Stack
uv add pydantic-settings
uv add --dev pytest ruff mypy import-linter
```

Then the web framework and data access library settled in the Stack: the reference SKILL.md's table points to for each has the setup; for one without a reference, its own docs. Drop what the project doesn't need (e.g. no database → no data access library). Every new dependency is confirmed with the user first.

## pyproject.toml sections

```toml
[tool.ruff]
line-length = 100
src = ["src", "tests"]

[tool.ruff.lint]
select = [
    "E", "W", "F",  # pycodestyle, pyflakes
    "I",            # isort
    "UP",           # pyupgrade (modern syntax for requires-python)
    "B",            # bugbear
    "SIM",          # simplify
    "ASYNC",        # blocking calls inside async code
    "N",            # naming
    "RUF",
    "C90",          # cyclomatic complexity
    "PLR09",        # too many arguments / branches / returns / statements
    "S",            # security (bandit rules)
]

[tool.ruff.lint.mccabe]
max-complexity = 10

[tool.ruff.lint.pylint]
max-args = 5
max-branches = 12
max-returns = 6
max-statements = 50

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101"]  # assert is how pytest works

[tool.mypy]
strict = true
plugins = ["pydantic.mypy"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

ruff reads the target Python version from `requires-python`; don't repeat it.

## Async tests

Async tests run with anyio (`@pytest.mark.anyio`), which most ASGI frameworks already depend on (otherwise `uv add --dev anyio`); the web framework's reference has the `conftest.py`. If the project already uses pytest-asyncio, keep it.

## Config skeleton

```python
# src/<pkg>/config.py
from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: SecretStr  # required: no default
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
```
