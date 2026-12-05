# Tooling for a new project

Only for projects that don't have this configured yet. An existing project's config is never rewritten to match this file; propose changes separately. Lint and type options (Biome, tsconfig) are the exception: add them without asking, as the skill says.

## Create a Next.js site

create-next-app refuses a folder that already has files (`images/`, `.claude/`, `CLAUDE.md`, `specs/`). In that case create it in the session's scratchpad, copy everything except `node_modules/`, `.git/` and `.next/` into the project folder without overwriting existing files, and run `pnpm install` there. When the project folder is empty, create it in place with `.` as the name.

```bash
pnpm create next-app@latest <name> --ts --tailwind --biome --app --src-dir --import-alias "@/*" --use-pnpm --no-agent-feedback --yes
cd <name>
pnpm add -D "@types/node@^<node major>" vitest @vitejs/plugin-react jsdom @testing-library/react @testing-library/dom @testing-library/user-event @testing-library/jest-dom vite-tsconfig-paths dependency-cruiser
```

create-next-app pins `@types/node` to an old major, which conflicts with Vitest's peer dependencies: bumping it to the project's Node major (same command) fixes both. Then, in this order:
1. `.nvmrc` with the Node major from the Stack, and `"engines": { "node": ">=<major>" }` in `package.json`.
2. The `tsconfig.json`, `biome.json`, Vitest and dependency-cruiser changes below.
3. `package.json` scripts: `"test": "vitest run"`, `"typecheck": "tsc --noEmit"`, `"lint": "biome check"`, `"depcruise": "depcruise src"`.
4. Replace the starter page and its assets with the real content; keep `AGENTS.md` (Next.js docs for agents) if create-next-app wrote it.
5. Static export (`output: "export"`, see frontend.md): remove the experimental options create-next-app may enable that need a server (`cacheComponents`, `partialPrefetching`), and say so in one line.

Every new runtime dependency is confirmed with the user first.

## Create a backend

There is no scaffolder: start from an empty `package.json`.

```bash
pnpm init
pnpm add zod
pnpm add -D typescript "@types/node@^<node major>" vitest dependency-cruiser @biomejs/biome
```

dependency-cruiser reads TypeScript through the compiler's API, and not every TypeScript release has the API it needs (7.0 doesn't; it says `missing-tsc-transpiler` and cruises 0 modules, which looks like a pass). When it reports that, install the newest TypeScript version its message accepts (`pnpm add -D typescript@^6`); the typescript hook blocks until then.

pnpm may end an install with `ERR_PNPM_IGNORED_BUILDS` (e.g. esbuild, pulled in by dev tools): the packages are installed and the tools work without their build scripts. Leave it: approving build scripts (`pnpm approve-builds`) lets a package run code on the user's machine, so only when a tool actually fails without it, and after asking.

Write every file, config included, with the Write tool (not `cat > file` in the shell): the hooks and the user follow Write and Edit.

Then, in this order:
1. `package.json`: `"type": "module"`, `"engines": { "node": ">=<major>" }`, and `.nvmrc` with the Node major from the Stack.
2. The backend `tsconfig.json`, the backend `biome.json`, `vitest.config.ts` (node) and the `.dependency-cruiser.cjs` of the chosen architecture level.
3. `package.json` scripts: `"dev": "node --watch --env-file-if-exists=.env src/server.ts"`, `"start": "node src/server.ts"`, `"test": "vitest run"`, `"typecheck": "tsc --noEmit"`, `"lint": "biome check"`, `"depcruise": "depcruise src"`.
4. `.gitignore` (`node_modules`, `.env`, `coverage`) and `.env.example`.
   A `docker-compose.yml` for local services gets a top-level `name:` with the project's name: by default Compose names everything after the folder, so a leftover container or volume from an earlier project in a folder of the same name gets reused, with its data. Before the first `docker compose up`, list what's running (`docker ps -a`, `docker volume ls`): if a name or a port is taken, pick another and tell the user; never start, stop or attach to a container or volume this project didn't create.
5. The web framework's and the data access library's setup, from their references.

## Backend tsconfig.json

Node runs the `.ts` files itself, so tsc only checks (`noEmit`) and the options keep the code runnable without a build step:

```json
{
  "compilerOptions": {
    "target": "esnext",
    "lib": ["esnext"],
    "module": "nodenext",
    "types": ["node"],
    "noEmit": true,
    "allowImportingTsExtensions": true,
    "erasableSyntaxOnly": true,
    "verbatimModuleSyntax": true,
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "noImplicitOverride": true,
    "noFallthroughCasesInSwitch": true,
    "forceConsistentCasingInFileNames": true,
    "skipLibCheck": true
  },
  "include": ["src", "tests", "*.ts"]
}
```

- `erasableSyntaxOnly`: tsc rejects syntax Node can't strip (`enum`, `namespace`, parameter properties).
- `verbatimModuleSyntax`: type-only imports must say `import type`, so Node never tries to load a type at runtime.
- `module: "nodenext"`: resolves imports the way Node does, which is why relative imports carry their `.ts` extension.

## Backend biome.json

The formatter and linter settings of "Frontend biome.json" below, without the `next`/`react` domains, plus two backend rules: `process.env` only in the config module and config files, and a logger instead of `console`:

```json
"linter": {
  "rules": {
    "style": { "noProcessEnv": "error" },
    "suspicious": { "noConsole": "error" }
  }
},
"overrides": [
  { "includes": ["src/config.ts", "*.config.ts"], "linter": { "rules": { "style": { "noProcessEnv": "off" } } } }
]
```

## Backend vitest.config.ts

```ts
import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "node",
    include: ["src/**/*.test.ts", "tests/**/*.test.ts"],
  },
});
```

## Frontend tsconfig.json (add to `compilerOptions`)

```json
"noUncheckedIndexedAccess": true,
"noImplicitOverride": true,
"noFallthroughCasesInSwitch": true,
"forceConsistentCasingInFileNames": true
```

`noUncheckedIndexedAccess`: `list[0]` is `T | undefined`, like Python's `IndexError` risk made visible at compile time.

## Frontend biome.json

Keep what create-next-app writes (it already enables the `next` and `react` rule domains and Tailwind directives) and add the formatter width and the complexity rule:

```json
"formatter": { "enabled": true, "indentStyle": "space", "indentWidth": 2, "lineWidth": 100 },
"linter": {
  "enabled": true,
  "rules": {
    "preset": "recommended",
    "complexity": {
      "noExcessiveCognitiveComplexity": { "level": "error", "options": { "maxAllowedComplexity": 15 } }
    },
    "suspicious": { "noExplicitAny": "error" },
    "style": { "noNonNullAssertion": "error" }
  },
  "domains": { "next": "recommended", "react": "recommended" }
}
```

`"preset": "recommended"` replaced `"recommended": true` in Biome 2.6; with an older Biome, or a config that still has the old key, follow what Biome says (`biome migrate --write` updates it).

A project with no `biome.json` at all (not created by create-next-app): write the whole file with these settings plus `files.includes` ignoring `node_modules`, `.next`, `dist`, `build`, and `css.parser.tailwindDirectives: true` when Tailwind is used.

## Frontend vitest.config.mts

```ts
import react from "@vitejs/plugin-react";
import tsconfigPaths from "vite-tsconfig-paths";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [tsconfigPaths(), react()],
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["./vitest.setup.ts"],
  },
});
```

## Frontend vitest.setup.ts

Adds the DOM matchers (`toBeInTheDocument`, `toHaveAttribute`) and unmounts components between tests, which Testing Library only does by itself when Vitest globals are on:

```ts
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  cleanup();
});
```

## Frontend .dependency-cruiser.cjs

Enforces `app → components → lib` (see frontend.md) and forbids cycles:

```js
/** @type {import('dependency-cruiser').IConfiguration} */
module.exports = {
  forbidden: [
    { name: "no-circular", severity: "error", from: {}, to: { circular: true } },
    {
      name: "lib-is-pure",
      comment: "src/lib holds plain logic: no UI, no routes",
      severity: "error",
      from: { path: "^src/lib" },
      to: { path: "^src/(app|components)" },
    },
    {
      name: "components-dont-import-routes",
      severity: "error",
      from: { path: "^src/components" },
      to: { path: "^src/app" },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    tsConfig: { fileName: "tsconfig.json" },
    tsPreCompilationDeps: true,
  },
};
```
