# Design process: from a vague request to the site the user imagined

A website is many decisions: which screens exist and how they connect, header, footer, the kind of gallery, cards, viewer, filters, contact, colors, typography, spacing, how photos are treated, hover and mobile behavior. Most users can't describe all of that up front; they recognize it when they see it. So the process is: **record every decision, ask from the general to the particular, and show a navigable prototype early.** Nothing is decided where the user can't see it.

## When it applies

- A new site or app, new screens, or a redesign: always, unless the request already settles every decision (rare).
- A change inside screens that already have a `DESIGN.md`: follow it; ask only about decisions it doesn't cover yet, and record them.
- Not for bug fixes or changes with no visible design.

With sdd, this runs **after the Stack is confirmed and before the spec**: the spec is written from the approved prototype and `DESIGN.md`.

## 1. The decision record: `DESIGN.md`

Create `DESIGN.md` at the project root from [../assets/design-template.md](../assets/design-template.md), and point to it from a `## Design` line in `CLAUDE.md`. Fill it from the user's request, then mark everything else `pending`. Each decision has a status:

| Status | Meaning |
|---|---|
| `requested` | The user said it in a request. |
| `chosen` | The user picked it from options you showed. |
| `default` | You decided it (the user said "decide you", or it's a detail not worth a question). Visible, and changeable at any time. |
| `pending` | Not decided yet. |

Rules:
- **Every** decision that shapes what the user sees goes in, including the ones you take yourself (as `default`). A choice that isn't in `DESIGN.md` is a hidden decision: don't make one.
- Update it **as soon as** an answer arrives or the prototype changes, before touching code.
- Keep it short: one line per decision. It's a record, not a design document.

Tell the user in one line that the file exists, how many decisions are `pending`, and that you'll go from the general to the particular.

## 2. Ask from the general to the particular

Levels, in order. Finish one before opening the next, because each one changes the next:

1. **Screens and navigation**: which screens, what each is for, how they link (menu, cards that open a detail page, back links), header, footer, mobile menu.
2. **Each screen's layout and main components**: sections in order, and for each component the kind (e.g. gallery: uniform grid / masonry / carousel / one big photo with thumbnails; project card: photo only / photo + title / photo + title + data).
3. **Style**: palette, typography, density (white space), photo treatment (corners, borders, full-bleed or framed), buttons and links.
4. **Behavior**: hover effects, transitions, how the viewer opens, what changes on a phone.

How to ask:
- Ask only what `DESIGN.md` doesn't already have as `requested` or `chosen`. A detailed request may need one round; a vague one ("a website for my sister") needs several.
- **At most 3–4 questions per round**, each with **2–3 drawn options** and one marked as recommended. Levels 1–2 as quick wireframes (boxes and labels, black and white) in an inline visual widget when the client offers one, otherwise as a static page served by the dev server (see "Showing options" below). Level 3 with the real photos.
- Options are **generic patterns** named in plain words ("magazine grid", "featured project", "split screen"), never copies of a real site or brand.
- The user can answer "decidí vos" / "decide you" to any question or level: record your recommendation as `default` and move on.
- Never present more than one level in a round.

## 3. Prototype early, then iterate on it

As soon as levels 1 and 2 are settled, build a **navigable prototype**: the real Next.js pages, real navigation, the real photos, with the style decided so far (or the defaults). No tests, no polish, no SEO yet; placeholder rules still apply (no invented material or contacts). The sdd hook allows these edits once the change was sized.

Open it in the Browser pane and ask the user to click through it: "¿Qué cambiarías?". Then:
- Each change the user asks for updates `DESIGN.md` first, then the prototype.
- Levels 3 and 4 are asked **on top of the prototype** (e.g. two palettes applied to the real home page) instead of in the abstract.
- Repeat until the user says it's approved. Then write the spec: each screen's criteria come from `DESIGN.md`, and the tasks finish the prototype (tests, accessibility, SEO, edge cases) instead of rebuilding it.

## Showing options

- Wireframes (levels 1–2): inline widget, or a static page.
- Anything with real photos: one static HTML page at `public/_mockups/index.html` that references the photos by URL path (copy them under `public/_mockups/` if needed), opened from the dev server at `http://localhost:3000/_mockups/`. Never `file://` pages, never images or fonts inlined into the HTML: the Browser pane refuses large local files and that path wastes minutes. Scaffold the project first if the dev server doesn't exist yet. Delete `public/_mockups/` when the choice is made.

## At the end

The closing message compares the result with `DESIGN.md`: screenshots of the main pages, then one line per decision the site doesn't follow and why (missing material, a technical limit). Decisions still `default` are listed in one line, so the user knows what they never chose.
