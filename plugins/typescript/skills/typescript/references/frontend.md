# Frontend: Next.js (App Router) + React + Tailwind

Read before writing frontend code. The repo's existing structure wins over this file.

**Check the installed version's docs.** Next.js ships its documentation in `node_modules/next/dist/docs/` (and create-next-app writes an `AGENTS.md` pointing there). Before using an API you're not sure about for this version (image props, metadata, caching, static export), grep those docs instead of relying on memory: APIs change between majors.

## Design: follow the design process

Before building the pages of a new site, new screens or a redesign, follow [design.md](design.md): every visual decision recorded in the project's `DESIGN.md`, questions from the general to the particular (screens and navigation → each screen's components → style → behavior), and a navigable prototype shown early and iterated until the user approves it. Options and mockups always use the real material:

- The project's actual photos and real counts (3 projects look like 3 projects, not a full grid of 12). A mockup of grey boxes promises a richer site than the one that can be built.
- When the user gave colors or typography, also show one or two alternatives next to them, so they see options instead of only their first idea.
- Only features that will actually be built with the material available (see "Missing material" below).

## Missing material: never invent visual content

Some features need material that may not exist yet: plans, renders, "before" photos, a logo, a portrait. **Never draw fake versions** (SVG "plans", invented renders, a render used as the "after" of a before/after) to make a feature show up: they look amateur, mislead whoever visits the site, and hide what the client still has to provide.

Instead:
- Build the feature so it **appears only when its material exists** (a project with no plans shows no "Plano" tab; no before/after pair, no slider), and test both cases.
- **Before building it**, tell the user what material each feature needs and that it will stay hidden until it's added; list it again at the end with the folder and file where it goes.
- The only placeholder allowed is a neutral one that can't be mistaken for real content and is needed for the layout to make sense (e.g. a plain monogram for a missing logo), and the user agrees to it.

## Placeholder content

Real data is often missing at first (name, bio, phone, email, social accounts, address, project texts). Rules:

- **Never invent values that resolve to something real.** A made-up Instagram handle, phone number, email domain or URL may belong to someone else, and the site would send visitors there. Contact and social fields with no real value are `null` in the type (`instagram: string | null`), and the component renders nothing for them: no link, no button.
- Placeholder **text** (bio, project descriptions) is fine, written so it's obviously generic, and kept in `src/content/`.
- Say what's missing **before building** (when proposing the spec or the plan), not only in the final message, and list the pending data again at the end with the file where each value goes.

## Layout

```
src/
  app/                    # routes only: page.tsx, layout.tsx, loading.tsx, not-found.tsx, metadata
    layout.tsx            # root layout: <html lang>, fonts, header/footer
    page.tsx              # home
    projects/[slug]/page.tsx
  components/             # reusable UI; one component per file, kebab-case file names
    ui/                   # generic pieces (button, container) with no domain knowledge
  content/                # the site's data as typed TS modules (projects, texts), no CMS by default
  lib/                    # pure logic and helpers: no React, no Next.js imports
public/                   # files served as-is (favicon, robots.txt); images that need no optimization
```

**Dependency rule** (like "routers never touch the database"): `app → components → lib`, and `content` is data any of them may read. `lib` imports nothing from `app` or `components`; `components` never import from `app`. The dependency-cruiser config in [tooling.md](tooling.md) enforces it once the project has it.

## Server and Client Components

- Everything is a **Server Component** by default: it renders at build/request time and ships HTML, no JS.
- Add `"use client"` only to the **smallest component** that needs the browser: state (`useState`), effects, event handlers, browser APIs. A lightbox is a client component; the gallery grid around it is not.
- Server Components can be `async` and read data directly (`await getProjects()`). Client components get data through props, already shaped; never pass functions or non-serializable values from server to client.
- No data fetching in `useEffect` for data that exists at build time.

## Data for a content site

- Content lives in `src/content/` as typed modules: a `type Project = {...}` and a `readonly Project[]` with `satisfies`. Images referenced by static `import` get width, height and blur placeholder for free.
- Helpers to query it (`getProjectBySlug`) live in `src/lib/` and are unit tested.
- A CMS or database is a separate decision, asked when the client needs to edit content without a developer.

## Routes and pages

- Dynamic routes use `generateStaticParams` so every page is prerendered, and call `notFound()` for unknown slugs.
- Every page exports `metadata` or `generateMetadata` (title, description, Open Graph image). The root layout sets `metadataBase` and a title template.
- `app/sitemap.ts` and `app/robots.ts` for SEO on any public site.
- Shared chrome (header, nav, footer) goes in `layout.tsx`, not repeated per page.

## Images (`next/image`)

- Always `next/image`, never a bare `<img>`. Static imports for local images; remote images need `images.remotePatterns` in `next.config.ts`.
- Always meaningful `alt` text (what the photo shows, in the site's language); `alt=""` only for purely decorative images.
- `sizes` on every responsive image (e.g. `"(min-width: 1024px) 33vw, 100vw"`), otherwise the browser downloads the largest version.
- The main image above the fold (LCP) gets `fetchPriority="high"` (or `loading="eager"`), nowhere else. `priority` is deprecated in current versions, and `preload` is only for special cases (check the bundled docs).
- `placeholder="blur"` with static imports for galleries.
- Hosting decides how images are optimized: on a Node/Vercel host `next/image` optimizes on demand; a fully static export (`output: "export"`) needs `images.unoptimized` or a custom loader, so photos are served at their original size. With a static export, say so and mention the weight of the heaviest photos; propose resizing them (or a host with optimization) when a gallery grows past a handful of photos.

## Static export

- `output: "export"` (plain HTML/CSS/JS, any static host) is the default for content sites with no server needs. It requires `generateStaticParams` on every dynamic route and rules out features that need a server: route handlers that read the request, cookies, rewrites/redirects, and experimental options like `cacheComponents` and `partialPrefetching` (remove them if create-next-app enabled them). The bundled `static-exports.md` guide has the current list.
- `metadataBase` needs the final domain: until it's known, list it as pending (link previews on WhatsApp/Instagram need it), don't invent one.

## Styling (Tailwind v4)

- Config lives in CSS: `@import "tailwindcss";` and `@theme { ... }` in `src/app/globals.css` for colors, fonts and spacing tokens. No `tailwind.config.js` unless the project already has one.
- Utility classes in the JSX. Repeated class lists become a component, not `@apply`.
- Conditional classes with a small `cn()` helper (`clsx` + `tailwind-merge`) only when there are real conditions.
- Mobile first: base classes for small screens, `md:` / `lg:` for larger.
- Fonts through `next/font` (self-hosted, no layout shift), exposed as CSS variables in `@theme`.

## Accessibility (part of "done")

- Semantic HTML: `header`, `nav`, `main`, `footer`, one `h1` per page, headings in order.
- Interactive things are `button` or `a`, never a clickable `div`. A lightbox/modal traps focus, closes with Escape and returns focus.
- Color contrast AA; visible focus styles (don't remove outlines without a replacement).

## Tests

- `src/lib` and `src/content` helpers: Vitest unit tests.
- Client components: Testing Library, by role and visible text (`getByRole("button", { name: /next/i })`), with `userEvent`.
- Pages and async Server Components: Playwright, only when the project has it; otherwise say they're untested.
