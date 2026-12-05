---
name: rfc
description: Write a concise, well-structured technical RFC (Request for Comments) covering the problem, the proposed solution, rejected alternatives and why, risks, and rollout plan, with comparison tables and Mermaid diagrams. Use this skill whenever the user asks for an RFC, a technical proposal, a design doc, an extended ADR, or wants to "document a decision", "propose an architecture change", "justify why we chose X", or "write up the proposal before implementing", even if they never say "RFC". Also use it to review or improve an existing RFC. Works in any language (e.g. Spanish requests like "armame un RFC" or "documento de diseño").
hooks:
  PreToolUse:
    - matcher: "*"
      hooks:
        - type: command
          command: 'sh "${CLAUDE_PLUGIN_ROOT}/scripts/run.sh" rfc_guard.py'
          onFailure: block
          timeout: 30
---

# RFC

An RFC exists so that someone else can understand **what the problem is, what we propose, and why this option over the others**, and weigh in before code is written. Anything that doesn't serve that is noise. A busy reader should be able to read the summary and the alternatives table and already understand the decision.

## Guardrails

This skill only produces documents. From the moment it's invoked until the session ends, a guard hook blocks every action except:

- reading and searching (Read, Grep, Glob, web search, single read-only shell commands such as `git status`, `git diff`, `git log`, `ls`, `cat`, `grep`);
- asking the user questions;
- creating or editing Markdown files directly inside `<repo>/rfcs/` with Write/Edit.

The other way round, outside an RFC session `rfcs/` is read-only: a plugin-level hook blocks every write, edit or delete there unless this skill has been invoked in the same session. That is why changing an RFC, even only its status, always goes through this skill.

Editing code, deleting files, state-changing git commands (add, commit, branch, checkout, push…), other shell commands, and subagents are blocked. Don't try to work around a block. If the user asks for something outside these limits, tell them it has to happen outside this RFC session (themselves, or in a new session).

## Workflow

### 1. Research, then discuss before writing anything

The value of an RFC is in the decision, not the document. If you write the file straight away, you pick the solution and the alternatives yourself, and the user ends up reviewing a finished document instead of shaping the decision. So **don't create the RFC file in the same turn the user asks for it.** First research, then discuss, and write only after the user agrees on the direction.

**1a. Research.** If you're in a repo, explore the relevant code so the discussion is grounded in real facts (module names, existing flows, how to reproduce the problem) rather than assumptions.

**1b. Bring a short discussion brief to the chat** (not to a file), with:

- **Problem as you understand it**: what happens today, who it affects, why it matters now, and the evidence you found.
- **Candidate solutions**: 2–4 options, including "do nothing" when it makes sense, each with its main trade-off in one line, and which one you'd lean towards and why.
- **Decisions the user has to make**: scope limits, constraints, things only they know (other clients, deadlines, team, compatibility).
- **Concrete questions**, all at once in one message, not an interrogation across several rounds.

Then stop and wait for the user's answer.

**1c. Iterate until the direction is agreed.** The user may pick an option, push back, or add alternatives. Keep the discussion short.

**1d. Close the remaining decisions before writing.** Writing the RFC surfaces new design details (formats, limits, timeouts, error codes, edge cases). Any decision the user could answer now belongs in the discussion, not in the document: an open question that only needed a "yes" or "no" from the user is a decision you postponed to a reviewer who has less context. So before writing, go through the design one more time, list every detail you'd otherwise have to assume, and ask about them in one message (with your recommendation for each, so the user can answer "ok" to all). Write the RFC only after that.

Every point raised during the discussion ends up as a decision, and decisions go in the body of the RFC, never in "Open questions":

- Agreed design choices go in "Proposed solution".
- Things the user decided not to tackle now go in "Out of scope", with the condition that would bring them back if there is one ("Durable key store: not until the service runs more than one process"). Deferring something is a decision, not an open question.

"Open questions" is reserved for questions that are blocked on **information nobody in this conversation has**: a measurement, another team's answer, a legal or business call. Each one says what it's blocked on and who or what can unblock it. Before adding one, check that it wasn't already settled in the discussion or listed in "Out of scope", and that it was raised with the user at all; if it wasn't, ask now instead. If nothing qualifies, drop the section; an RFC with no open questions is the expected outcome of a good discussion, not a gap. Never invent data or metrics to avoid an open question.

Skip the discussion only if the user explicitly says so ("just write it", "no questions", "sin debate") or if the request already states the problem, the chosen solution, and the rejected alternatives with reasons. In that case, list the assumptions you made at the end.

### 2. Decide the language

Write the RFC in **English**, even when the user writes to you in another language. Use another language only if the user explicitly asks for it ("write it in Spanish"). Keep talking to the user in the language they write in.

When the user asks for Spanish, translate the section headings using the glossary at the end of this file, so the terminology is identical across RFCs. For other languages, translate headings naturally and keep them consistent within the document.

### 3. Place the file

Save the RFC in the same repository it is about, at `rfcs/<rfc-name>.md` relative to the repository root (the git root, not the current subfolder), so the proposal lives and is reviewed next to the code it changes.

- `<rfc-name>` is a short, descriptive kebab-case slug of the title, in English, with no number prefix (e.g. `rfcs/migrate-auth-to-jwt.md`).
- Create the `rfcs/` folder if it doesn't exist. If `rfcs/` already has a file with that name and it's a different proposal, pick a more specific slug instead of overwriting it.
- If the user is revising an existing RFC, edit that file in place.
- If you're not inside a repository, ask where to save it instead of guessing.

### 4. Write from the template

Read `assets/template.md` and follow its section structure. Remove sections marked optional when they add nothing; never leave them empty or filled with "N/A". Don't add, rename, or number top-level (`##`) sections: extra material goes under `###` subsections of the closest existing section.

### 5. Validate the structure

Before any write or edit to a file under `rfcs/` happens, a hook runs `scripts/validate_rfc.py` (in this plugin) on the content the file would end up with. If it finds errors, the write is blocked (the file is not changed) and the errors come back to you: missing or extra sections, order, metadata, separators, tables, Mermaid diagrams, alternatives, leftover placeholders, file name. Fix every error it reports and save again until it passes; warnings are judgment calls. Always create and edit RFCs with the Write/Edit tools: shell commands that write to `rfcs/` are blocked.

If the hook itself fails (the script can't be found, Python is missing, any error that isn't a list of RFC validation errors), stop and tell the user the validation hook is broken, quoting the error. Don't locate and run the validator yourself, and don't work around it: the point of the hook is that validation doesn't depend on your judgment, so a broken hook must be fixed by the user, not hidden.

### 6. Review the content before delivering

The validator only checks structure. Reread the RFC as the most skeptical reviewer on the team would, and check:

- [ ] The summary stands alone: problem + proposal + impact in 2–4 sentences.
- [ ] The problem is understandable without knowing the solution (it isn't phrased as "we lack X").
- [ ] There are at least 2 rejected alternatives, including "do nothing" when it makes sense, each with a concrete reason for rejection.
- [ ] The comparison table uses the same criteria for every option, including the chosen one.
- [ ] There's at least one diagram, and each diagram explains something that would take longer in prose.
- [ ] No filler paragraphs, no repetition across sections, no generic phrases ("scalable, robust and maintainable").
- [ ] Every open question is blocked on information nobody in the conversation has, and none repeats a decision or an "Out of scope" item. If the user could have answered it, go back and ask instead of leaving it in the document.
- [ ] No hidden assumptions: anything you assumed was either confirmed in the discussion or is an open question.

When done, tell the user where the file is and, if there are open questions, who or what can resolve them. Don't summarize or restate the RFC in the chat: the user reads the file. Mention only what the file can't say, such as a validator warning you chose to keep. Don't offer to implement the RFC or start on code changes: this session can only write documents. If the user wants to implement it, tell them to do it in a new session.

## Style

**Concise.** Aim for 1–3 pages. Each section answers one question; if a section has nothing to answer, drop it. Prefer short bullets over long paragraphs, and one table over three paragraphs comparing things.

**Tables** for anything compared or listed with attributes: alternatives vs. criteria, risks (likelihood, impact, mitigation), rollout phases, API changes (before/after).

**Mermaid diagrams** (they render on GitHub, GitLab, and in VS Code). Pick the type by what needs showing:

| To show… | Use |
|---|---|
| Components and dependencies | `flowchart LR` |
| Interaction over time between services/actors | `sequenceDiagram` |
| States of an entity | `stateDiagram-v2` |
| Data model | `erDiagram` |
| Rollout timeline | `gantt` (only with real dates) |

A "before / after" architecture diagram is often the most useful part of the whole RFC. Keep diagrams small (≈10 nodes max); split them if they grow. Quote node labels (`A["My label"]`) to avoid Mermaid syntax errors with special characters.

**Justified decisions.** Every "we chose X" comes with a "because Y". Rejection reasons must be concrete ("adds ~200 ms per request due to the extra network hop"), not vague ("it's more complex").
## Spanish heading glossary

| English | Spanish |
|---|---|
| Summary | Resumen |
| Context and problem | Contexto y problema |
| Goals and out of scope | Objetivos y fuera de alcance |
| Goals | Objetivos |
| Out of scope | Fuera de alcance |
| Proposed solution | Solución propuesta |
| Details | Detalle |
| Alternatives considered | Alternativas consideradas |
| Do nothing | No hacer nada |
| Why rejected | Por qué se descarta |
| Risks and mitigations | Riesgos y mitigaciones |
| Implementation plan | Plan de implementación |
| Rollback | Rollback |
| Open questions | Preguntas abiertas |
| Blocked on | Bloqueada por |
| References | Referencias |
| Status: Draft · In review · Accepted · Rejected · Superseded | Estado: Borrador · En revisión · Aceptado · Rechazado · Reemplazado |
| Author · Date · Reviewers · Related | Autor · Fecha · Revisores · Relacionados |
