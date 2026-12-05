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

## tsconfig.json (add to `compilerOptions`)

```json
"noUncheckedIndexedAccess": true,
"noImplicitOverride": true,
"noFallthroughCasesInSwitch": true,
"forceConsistentCasingInFileNames": true
```

`noUncheckedIndexedAccess`: `list[0]` is `T | undefined`, like Python's `IndexError` risk made visible at compile time.

## biome.json

Keep what create-next-app writes (it already enables the `next` and `react` rule domains and Tailwind directives) and add the formatter width and the complexity rule:

```json
"formatter": { "enabled": true, "indentStyle": "space", "indentWidth": 2, "lineWidth": 100 },
"linter": {
  "enabled": true,
  "rules": {
    "recommended": true,
    "complexity": {
      "noExcessiveCognitiveComplexity": { "level": "error", "options": { "maxAllowedComplexity": 15 } }
    },
    "suspicious": { "noExplicitAny": "error" },
    "style": { "noNonNullAssertion": "error" }
  },
  "domains": { "next": "recommended", "react": "recommended" }
}
```

A project with no `biome.json` at all (not created by create-next-app): write the whole file with these settings plus `files.includes` ignoring `node_modules`, `.next`, `dist`, `build`, and `css.parser.tailwindDirectives: true` when Tailwind is used.

## vitest.config.mts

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

## vitest.setup.ts

Adds the DOM matchers (`toBeInTheDocument`, `toHaveAttribute`) and unmounts components between tests, which Testing Library only does by itself when Vitest globals are on:

```ts
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  cleanup();
});
```

## .dependency-cruiser.cjs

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
