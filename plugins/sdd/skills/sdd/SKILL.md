---
name: sdd
description: Spec-driven development workflow for changing code in a project. Sizes every change (small, medium, large), keeps a short spec in specs/<feature>.md with numbered acceptance criteria and a task checklist for medium and large changes, keeps a short "Stack" profile of the project in CLAUDE.md, and verifies each criterion before calling the work done. Use this skill whenever the user asks to build, add, change, refactor, migrate, or fix something in a codebase (e.g. "add an endpoint", "change the logging of the whole app", "cambiá el logging"), when they mention a spec or specs/, or when the sdd hook asks whether to continue without a spec. Works with requests in any language.
---

# SDD (spec-driven development)

A spec exists so that **what "done" means is agreed before code is written**, and so it can be checked afterwards. It is not documentation for its own sake: a spec nobody reads is waste, so specs stay short (one page at most) and there is one file per feature.

**Never repeat a document in the chat.** Whatever is in a file (spec, Stack section, RFC) the user reads there. Chat messages point to the file and say only what the file can't: what needs a decision, what changed, what failed.

## Language

Everything this skill writes is in **English by default**: specs, the Stack section, task names, code comments, commit messages. Use another language only if the user explicitly asks for it. Talk to the user in the language they write in.

## 1. Size the change first

Before researching or editing anything, size the request. **If an RFC in `rfcs/` already covers the request, it is large by definition**: don't size it again, the user already did by writing the RFC.

| Size | Criteria | Examples | What it needs |
|---|---|---|---|
| **Small** | One module, no change to visible behavior or contracts | Bug fix, rename, tweak a validation | Nothing: implement directly |
| **Medium** | New or changed behavior, several modules, easy to revert | New endpoint, change the log format | A spec in `specs/<feature>.md` |
| **Large** | Cross-cutting, changes the architecture, or hard to revert | Replace the logging library across the app, migrate auth | An RFC (rfc plugin) + a spec |

- **Small**: say the size in one line ("Small change, no spec needed") and go ahead.
- **Medium or large, and no matching spec with `status: in-progress`**: **stop and ask before doing anything else**, in one short message: the size you propose and why (one line), and whether to write the spec first or continue without one. Do not research, edit, or "start meanwhile": the user may simply have forgotten the spec. Wait for the answer.
- When the size is borderline (e.g. "change the logging of the whole app" could be medium or large), say so and let the user pick.
- If the user says to continue without a spec, do it and don't ask again for this request.

Large changes: the RFC comes first, with the rfc skill. That skill locks its session to writing documents only, so the RFC is written in its own session, and the spec and the code in a later one. The spec links the RFC with an `**RFC:**` line and does not repeat it.

### The RFC is the contract

Outside an RFC session, everything in `rfcs/` is read-only: never write, edit, move or delete it, its status included (the rfc plugin's hook blocks it). Follow the RFC's decisions as written; the spec and the code can add detail but never contradict it (a different design, a dropped requirement, something the RFC puts out of scope). If while specifying or implementing you find the RFC can't be followed (it's wrong, incomplete, or the code proves it unworkable), stop and tell the user what conflicts and why, in a few lines. Don't adapt the design on your own and don't route around the hook: changing the RFC is the user's decision, made with the rfc skill in its own session.

## 2. Know the stack

Medium and large changes need the project's stack, and the spec is written on top of it. So **the Stack is settled first, in its own round of questions, and the spec is written only after the user answers.** The validator enforces it: no spec can be written (not even a draft) while the project has no `## Stack` section in `CLAUDE.md` or it still has a `TBD`.

0. **Language-specific skill.** If the project is a Python backend and the `python-backend` skill is available, or a TypeScript/JavaScript project and the `typescript` skill is available, invoke it before anything else in this step. Its defaults are your `TBD` proposals, and the gaps it flags (e.g. a line that says `none` for lint/format, or no declared Python version) are open questions in this same round.
1. **Collect the facts.** Run `python scripts/stack_facts.py <project-root>` (the script is in this skill's directory). It prints, per Stack key, what the repo shows: declared Python version and the syntax the code uses, dependencies, application modules vs. standalone scripts, test and lint config, infra files. Read the relevant code too where the facts aren't enough.
2. **Compare or write, key by key.**
   - **Stack exists:** check each of the seven lines against the facts. A line that contradicts them (e.g. "Python 2" when the code uses `str | None`; "multiple modules" when the facts show one application module plus a script) is a mismatch. Don't fix it and don't keep it silently: the user may have written it on purpose, or it may be stale.
   - **Stack missing:** write it into `CLAUDE.md` with what the facts show (create the file if needed; never rewrite other sections). Anything the facts can't settle, or that is a proposal (e.g. a test framework the project doesn't have yet), is written as `TBD: <your proposal>`.
   - **Existing `TBD` items** are open questions either way.
3. **Ask, then stop.** One message, only: each mismatch as "Stack says X, the repo shows Y (evidence)", and each `TBD` with your proposal. Don't restate the lines that are fine. Don't research the feature or write the spec in this turn: wait for the answers, update `CLAUDE.md`, then go on to step 3.
4. **Only an explicit answer settles a `TBD`.** Silence is not approval, and neither is an answer to another question asked in the same message (e.g. the user picks a design but says nothing about the Stack). Never write "since you didn't object, I took it as accepted". If the user's reply doesn't answer the `TBD` items, ask again in one line ("¿Confirmás el Stack de CLAUDE.md?") and wait. To avoid this, ask the Stack in a round of its own, without other questions competing with it.

If there is nothing to ask (the Stack exists, matches the facts, and has no `TBD`), say nothing about it and go straight to the spec. Lines the facts can't confirm or deny (e.g. a deployment target) are left alone.

Format: always these seven keys, in this order, one line each, as `- **Key:** value`. Use `none` when a key doesn't apply. Commands go in backticks in parentheses. Extra keys (e.g. `Run`) may follow the seven. A hook validates the format on every write to `CLAUDE.md` and blocks malformed ones.

```markdown
## Stack

- **Language:** Python 3.13
- **Framework:** FastAPI
- **Architecture:** Hexagonal (domain / application / adapters)
- **Data:** PostgreSQL via SQLAlchemy 2
- **Tests:** pytest + httpx (`uv run pytest`)
- **Lint/format:** ruff, mypy (`uv run ruff check`)
- **Infra:** none
```

If the stack is unknown because the project is new (e.g. "I need to build an API"), ask the same questions before proposing a design: language, framework, architecture, data, tests. Don't pick a stack on the user's behalf.

**The Stack describes the code as it is now, not as it will be.** When a spec changes the stack (a new framework, a new tool, a different architecture), updating the Stack line is the **last task** of that spec, done when the code actually matches it. Until then, sessions that read `CLAUDE.md` must see the current state. The exception is new tooling the spec sets up first (e.g. adding pytest): update the line in the same task that sets it up.

### Frontend work: design before the spec

When the change creates or redesigns screens a user will see (a site, an app's pages), and the language skill has a design process (the `typescript` skill's `references/design.md`), run it **after the Stack is confirmed and before writing the spec**: the decisions recorded in `DESIGN.md`, asked from the general to the particular, and a navigable prototype the user approves. The prototype's code is allowed (the change is already sized) and is kept: the spec finishes it instead of rebuilding it. Don't write the spec until the user approves the prototype; the user can skip the process by saying so, and then every design decision is recorded as `default`.

## 3. Write the spec

1. **Research first**: read the relevant code so the criteria refer to real modules and behaviors. For frontend work, the criteria of each screen come from `DESIGN.md` and the approved prototype.
2. **Write** `specs/<feature>.md` from `assets/template.md`, with `status: draft`. `<feature>` is a short English kebab-case slug, no number prefix. When the spec implements an RFC, use the RFC's file name (`rfcs/foo.md` → `specs/foo.md`). One file per feature, directly inside `specs/`; never split a spec into plan/tasks/research files.
3. **Acceptance criteria** are observable and testable: "`GET /orders/{id}` returns 404 when the order does not exist", not "handle errors properly". Number them `AC1`, `AC2`… in order. Usually 2–6; more than 8 means the feature should be split.
4. **Every criterion gets an automated test.** If the project has no tests yet, setting them up is a task of this spec, using the test tooling already settled in the Stack (step 2). Mark a criterion `*(manual)*` only when no automated test can verify it (e.g. running an external script end to end), and keep those rare.
5. **What you promised is in the spec.** Every idea you proposed and the user accepted becomes a criterion (or a task, when it isn't observable), at the scope you described it: "optimized photos (light formats, lazy loading)" can't turn into a Notes line saying "no resizing for now". If something can't be built as proposed (missing material, a technical limit such as a static export), say it **in the chat** with the reason and ask whether to drop it, reduce it or wait for what's missing. A line in Notes is not telling the user. If the accepted ideas need more than 8 criteria, propose splitting them into specs (e.g. a first version and the extras), in the chat, instead of merging or dropping criteria to fit.
6. **Tasks** are small, concrete steps in the order you'll do them. No sub-tasks.
7. **Keep it short.** The validator blocks specs over the length limit. Cut prose before cutting criteria; anything that needs pages belongs in an RFC.
8. **Ask the user to review it, without repeating it.** The user reads the file; don't restate its criteria, tasks or context in the chat. Your message is: the file path, then only **what needs a decision**, as a short numbered list: assumptions you made, new dependencies, anything that goes beyond or differs from the RFC. Stack questions don't belong here: they were settled in step 2. If nothing needs a decision, just ask for approval. On approval, set `status: in-progress` and start. If the user changes something, edit the spec first, then the code.

A hook validates every write to `specs/*.md` before it happens and blocks invalid ones: sections and their order, status, numbered criteria, task checklist, length, leftover placeholders, file name. Fix what it reports and write again. Always edit specs with the Write/Edit tools. If the hook itself fails (crash, Python missing), stop and tell the user the sdd hook is broken, quoting the error; don't work around it.

## 4. Implement

- In a Python backend, make sure the `python-backend` skill is loaded before writing code (invoke it if it isn't): it sets the layout and conventions. The same for the `typescript` skill in a TypeScript/JavaScript project.
- Change files with the Edit and Write tools, not with shell scripts that rewrite them: the spec guard hook only sees Edit/Write, and the user only gets a diff from them.
- Work through the tasks in order and tick each one (`- [x]`) as soon as it's done, in the same turn.
- If the scope changes while implementing, update the spec first (criteria and tasks), then the code. The spec must always describe what the code does.
- **Never shrink an approved criterion on your own.** If a feature turns out smaller than approved, or can only "work" with fake data (e.g. a before/after slider with no real before photos), stop and ask the user before changing the criterion or faking the content.
- Every test names the criterion it verifies as `<spec-file-slug>:AC<n>`, e.g. in the docstring: `"""order-lookup:AC2 returns 404 when the order does not exist."""`. The slug keeps `AC1` of one spec apart from `AC1` of another.

## 5. Close

Before saying the work is done:

1. **Don't run the test suite yourself.** When the `tests` plugin is enabled, its Stop hook runs the tests after your last message and won't let the turn end while they fail, so "done" can't be reported over red tests. Running them first is the same check twice. Run the suite by hand only if no hook runs tests in this project (no `tests` plugin, or a test runner it has no adapter for), and then only once.
2. In the chat, give one line per criterion with its evidence: the test that covers it (by name), or for a `*(manual)*` one, the command you ran and its result. Manual criteria are the one thing you do verify by hand, because no hook covers them. Don't restate the criteria themselves; the IDs are enough. A criterion without evidence is not done.
3. Compare with what you proposed: if any idea the user accepted earlier in the conversation is missing, smaller, or depends on material that isn't there yet, say so in one line each. "Done" must never hide a difference.
4. All tasks ticked, then set `status: done`. The validator blocks `done` while a task is unticked or a criterion that isn't `*(manual)*` has no test referencing `<slug>:AC<n>`. Finished specs stay where they are.
5. If the Stop hook then reports failing tests, fix them. If you can't fix them, set the spec back to `status: in-progress` and tell the user which tests fail.

## The spec guard hook

While this plugin is enabled, a hook runs on every file write or edit in the project:

- Files in `specs/`, `.claude/`, and `CLAUDE.md` are never gated (specs are validated instead).
- Any other file, when no spec in `specs/` has `status: in-progress` and this skill hasn't been invoked yet in the session: the edit is **blocked** with a message to invoke this skill and size the change. Do that, then retry: small changes go ahead with no question to the user; medium or large ones need the spec-or-no-spec question in the chat first. Once the skill was invoked in the session, edits pass. (Only if the hook can't read the session transcript does it fall back to asking the user "continue without a spec?"; if they deny it, stop and offer to write the spec.)

At session start, another check lists `done` specs whose criteria lost their `<slug>:AC<n>` test references (tests rewritten or renamed). Restoring them is bookkeeping: do it in the same turn as your first code change of the session, whatever the request, without asking or proposing it as a follow-up.

The hook is a safety net, not the workflow: invoke this skill and size the change before the first edit, and the block never fires.
