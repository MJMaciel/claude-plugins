# claude-plugins

Local marketplace of personal Claude Code plugins.

| Plugin | What it does |
|---|---|
| `rfc` | Skill to write concise RFCs with tables and Mermaid diagrams. Discusses the options before writing, and a `PreToolUse` hook validates every write to `rfcs/` before it happens and blocks invalid ones (fails closed if the validator cannot run). Outside an RFC session, the same hook makes `rfcs/` read-only (writes, edits, deletes and shell writes are blocked). Once the skill is invoked, a guard hook blocks everything except reading, asking, and writing `rfcs/*.md` for the rest of the session (`plugins/rfc/scripts/validate_rfc.py`, needs `python` on PATH). |
| `sdd` | Spec-driven development. Sizes every change (small: no spec; medium: spec; large: RFC + spec) and asks before starting when a medium/large change has no spec. Keeps one short spec per feature in `specs/<feature>.md` (numbered acceptance criteria + task checklist, max ~1 page) and a `## Stack` profile in the project's `CLAUDE.md`, detected first and asked only for what it can't detect. The RFC is the contract: if it can't be followed, Claude stops and asks. A `PreToolUse` hook validates every write to `specs/` and, when no spec is `in-progress` and the sdd skill hasn't sized the change in that session yet, blocks the code edit and sends Claude to the skill (you only get a question in the chat for medium/large changes). At session start it warns (never blocks) when a `done` spec's criteria lost their test references (`plugins/sdd/scripts/sdd_hook.py`, needs `python` on PATH). |
| `python-backend` | Skill for Python backends. Reads the repo first and only proposes defaults for what it doesn't say (Python version by rule, uv, ruff, mypy, pytest + httpx, SQLAlchemy 2 + Alembic, pydantic-settings). Picks a simple (`api / services / repositories`) or hexagonal (`domain / application / adapters`) architecture by project size, with import-linter contracts for each, plus FastAPI conventions. A `PostToolUse` hook runs after every `.py` change, with no questions (the edited file for Edit/Write; after a Bash/PowerShell command, every `.py` modified since the last check, by modification time): `ruff check --fix` + `ruff format` always (project config plus quality rules `C90`/`PLR09`/`S`, or the skill's defaults when there's no config), `lint-imports` / `mypy` when configured, and a check that every third-party import is declared (resolved in the project's `.venv`, transitive dependencies allowed); failures go back to Claude (`plugins/python-backend/scripts/pb_hook.py`). |
| `typescript` | Skill for TypeScript projects, frontend first, written for someone learning TS: it explains each TS/React decision in one or two lines, mapped to Python. Reads the repo first and only proposes defaults for what it doesn't say (Node LTS by rule, pnpm, Biome, tsc strict + `noUncheckedIndexedAccess`, Vitest + Testing Library, dependency-cruiser, Next.js App Router + Tailwind for public sites). Frontend layout `app → components → lib` enforced by dependency-cruiser. A `PostToolUse` hook runs after every TS/JS change (same file detection as python-backend): `biome check --write` always (project config, or defaults via `npx @biomejs/biome@2` when there's none; the project's ESLint/Prettier instead when it uses them), `tsc --noEmit` when `tsconfig.json` exists, `depcruise` when configured; failures go back to Claude (`plugins/typescript/scripts/ts_hook.py`). |
| `tests` | Claude can't stop while changed code has failing tests. A `Stop` hook runs every test runner that applies to the project when its files changed since its last passing run, detected by modification time so shell edits and formatters count too: **pytest** for `.py` (command from the Stack's `Tests` line, else `uv run pytest`, using the project's `.venv` when it has pytest) and **vitest** for `.ts`/`.js` (command from the `Tests` line, else `vitest run` through the lockfile's package manager). Blocks at most 3 times in a row, then lets Claude stop and warns you. A missing dependency is reported as an environment problem, not a test failure. Shared rules in `plugins/tests/scripts/tests_hook.py`; one adapter per runner in `scripts/adapters/` (add a language = add an adapter). |
| `git-guard` | Git is read-only for Claude. A `PreToolUse` hook on Bash/PowerShell finds every `git` invocation (chained, in `$(...)`, with `-C`) and blocks anything that changes the repository: add, rm, mv, commit, checkout, switch, restore, reset, stash, push, pull, fetch, branch/tag creation... Default deny for unknown subcommands and aliases; fails closed (`plugins/git-guard/scripts/git_guard.py`, needs `python` on PATH). |

Everything the plugins write (RFCs, specs, stack profiles) is in English unless you ask for another language.

Validate by hand:

```
python plugins/rfc/scripts/validate_rfc.py <repo>/rfcs/<rfc-name>.md
python plugins/sdd/scripts/validate_spec.py <repo>/specs/<feature>.md
```

## Usage: enable per project only

These plugins are **not** installed at user level (`~/.claude`), so they don't affect other Claude accounts used on this same machine. They are enabled project by project.

In each personal project, create or edit `.claude/settings.json`. The marketplace comes from GitHub, so the same file works on any machine (the repo is private: git on that machine needs access to it):

```json
{
  "extraKnownMarketplaces": {
    "plugins": {
      "source": {
        "source": "github",
        "repo": "<github-user>/claude-plugins"
      }
    }
  },
  "enabledPlugins": {
    "rfc@plugins": true,
    "sdd@plugins": true,
    "python-backend@plugins": true,
    "git-guard@plugins": true,
    "tests@plugins": true,
    "typescript@plugins": true
  },
  "permissions": {
    "allow": [
      "Bash(uv run pytest:*)", "Bash(uv run ruff:*)", "Bash(uv run mypy:*)", "Bash(uv run lint-imports:*)",
      "PowerShell(uv run pytest:*)", "PowerShell(uv run ruff:*)", "PowerShell(uv run mypy:*)", "PowerShell(uv run lint-imports:*)"
    ]
  }
}
```

The `permissions.allow` rules are optional: the hooks run lint and tests without them, and they only stop the prompt when Claude runs a check by hand to debug.

The first time you open Claude Code in that project, it asks you to trust the marketplace and install the plugin.

**Trying unpushed plugin changes** (only while developing this repo): point the marketplace at your local clone in that project's `.claude/settings.local.json`, which is per machine and not committed. It overrides the GitHub source above:

```json
{
  "extraKnownMarketplaces": {
    "plugins": {
      "source": { "source": "directory", "path": "<path to your clone of claude-plugins>" }
    }
  }
}
```

Never put a machine path in a committed file: it breaks on another computer and exposes your user name and folders.

## Layout

```
.claude-plugin/marketplace.json   # plugin catalog
plugins/
  rfc/
    .claude-plugin/plugin.json
    hooks/hooks.json              # gates every write to rfcs/
    scripts/validate_rfc.py       # deterministic structure checks
    scripts/rfc_guard.py          # skill-scoped guard: only rfcs/*.md may change
    skills/rfc/
      SKILL.md                    # skill instructions
      assets/template.md          # RFC template
  sdd/
    .claude-plugin/plugin.json
    hooks/hooks.json              # validates specs/, asks before code edits without a spec
    scripts/validate_spec.py      # deterministic spec structure checks
    scripts/sdd_hook.py           # PreToolUse/PostToolUse entry point
    skills/sdd/
      SKILL.md                    # workflow: size, stack, spec, implement, close
      assets/template.md          # spec template
      scripts/stack_facts.py      # repo facts to check the Stack against
  python-backend/
    .claude-plugin/plugin.json
    hooks/hooks.json              # PostToolUse on .py edits
    scripts/pb_hook.py            # ruff / import-linter / mypy, only if configured
    skills/python-backend/
      SKILL.md                    # repo-first defaults, architecture level, conventions
      references/tooling.md       # uv setup, ruff/mypy/pytest config for new projects
      references/architecture/    # simple.md, hexagonal.md: layers + import-linter contracts
      references/web/             # one per web framework: fastapi.md
      references/data/            # one per data access library: sqlalchemy.md
      references/runtime/         # one per runtime: aws-lambda.md
  typescript/
    .claude-plugin/plugin.json
    hooks/hooks.json              # PostToolUse on TS/JS edits
    scripts/ts_hook.py            # Biome always; tsc / dependency-cruiser when configured
    skills/typescript/
      SKILL.md                    # repo-first defaults, TS rules, teach-as-you-go
      references/frontend.md      # Next.js App Router + Tailwind conventions
      references/tooling.md       # create-next-app, Biome/tsconfig/Vitest/dependency-cruiser config
      references/design.md        # design process: DESIGN.md record, general → particular, prototype first
      assets/design-template.md   # template for the project's DESIGN.md
  git-guard/
    .claude-plugin/plugin.json
    hooks/hooks.json              # PreToolUse on Bash/PowerShell
    scripts/git_guard.py          # blocks git commands that change the repo
  tests/
    .claude-plugin/plugin.json
    hooks/hooks.json              # SessionStart/UserPromptSubmit (init), Stop
    scripts/tests_hook.py         # shared rules: change detection, block counter, messages
    scripts/adapters/pytest.py    # Python: detection, command, missing modules
    scripts/adapters/vitest.py    # TypeScript/JavaScript: same, for Vitest
```

## Adding a new plugin

1. Create `plugins/<name>/.claude-plugin/plugin.json`.
2. Add skills in `plugins/<name>/skills/<skill>/SKILL.md` and hooks in `plugins/<name>/hooks/hooks.json`. Python hooks run through the launcher: copy `plugins/tests/scripts/run.sh` into `plugins/<name>/scripts/` and use `sh "${CLAUDE_PLUGIN_ROOT}/scripts/run.sh" <script.py> [args]` as the command (it finds a working Python and explains itself when none starts). The hook script must exit only 0 or 2.
3. Register it in `.claude-plugin/marketplace.json`.
4. Enable it in the `.claude/settings.json` of the projects that use it.
