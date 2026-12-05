# RFC: <Short, descriptive title>

| Field | Value |
|---|---|
| Status | Draft · In review · Accepted · Rejected · Superseded |
| Author | <name> |
| Date | <YYYY-MM-DD> |
| Reviewers | <names> |
| Related | <RFCs, issues, PRs> |

## Summary

<2–4 sentences: what the problem is, what we propose, and the expected impact. Someone who reads only this should understand the decision.>

## Context and problem

<What happens today, who it affects, and why it needs solving now. Include concrete evidence: metrics, incidents, tickets, code excerpts. Describe the problem without mentioning the solution.>

<Optional: diagram of the current state.>

```mermaid
flowchart LR
    A["Component A"] --> B["Component B"]
```

## Goals and out of scope

**Goals**
- <Measurable outcome this RFC must achieve.>

**Out of scope**
- <What this RFC deliberately does not solve, even if related. Add the condition that would bring it back, if any: "not until <condition>".>

## Proposed solution

<Overview in a few lines.>

```mermaid
flowchart LR
    A["Component A"] --> C["New component"] --> B["Component B"]
```

### Details

<Only what's needed to evaluate the proposal: flows, contracts, data model changes, API changes. Use subsections, tables, and sequence diagrams where they help.>

<Optional: API or data changes table.>

| Element | Before | After |
|---|---|---|
| | | |

## Alternatives considered

| Criterion | Proposal: <name> | Alt. 1: <name> | Alt. 2: Do nothing |
|---|---|---|---|
| <criterion 1> | | | |
| <criterion 2> | | | |
| <criterion 3> | | | |

### Alt. 1: <name>

<What it is, in 1–2 lines.>
**Why rejected:** <concrete reason.>

### Alt. 2: Do nothing

<What happens if we do nothing.>
**Why rejected:** <concrete cost of not acting.>

## Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| | Low/Medium/High | Low/Medium/High | |

## Implementation plan *(optional)*

| Phase | Scope | Exit criteria |
|---|---|---|
| 1 | | |

**Rollback:** <how to revert if something goes wrong.>

## Open questions *(optional)*

<Only questions blocked on information nobody in the discussion had. Decisions and deferred items go in the body or in "Out of scope". Usually this section is dropped.>

- **<Topic>:** <the question.> **Blocked on:** <the missing information and who or what can provide it.>

## References *(optional)*

- <Links to docs, benchmarks, issues.>
