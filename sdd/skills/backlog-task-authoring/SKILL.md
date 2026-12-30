---
name: backlog-task-authoring
version: 1.1.0
description: >
  Use when creating or restructuring Backlog tasks, writing acceptance criteria, wiring
  dependencies or references, or creating board documents (decision records, proofs,
  validation reports). Covers the acceptance-criteria array, subtask versus flat top-level
  structure, upstream-first dependencies, fixing a wrong split, and document folders.
requires-mcp: ["backlog"]
created_at: "2026-09-23"
---

# Backlog task authoring

How to write Backlog tasks so the board shows what you meant, and so each task is the right kind for its scope. Use `backlog-mcp` for tool syntax and field details, including how archiving, restoring and deleting behave.

Act only within the changes the user authorised. Expanding scope, consolidating, archiving, restoring and deleting tasks each need approval for that exact action. Approval to draft a breakdown doesn't cover cleanup.

## 1. Before creating anything

- Confirm the board and the intended project. One board can serve several repositories; use the MCP tools, not a filesystem search of consumer repositories.
- Read the current milestone titles before assigning one. Never copy a milestone ID from memory or an old example. Ask if the board or milestone is unclear.
- Search for an existing parent or umbrella task with `task_search`. A search is cheaper than a duplicate.
- Decide the structure before creating; don't create and then re-parent.
  - Follow-up work on one existing task becomes its subtask (`parentTaskId`). Use a standalone task only for a different, loosely coupled component.
  - A new set of workstreams becomes flat top-level tasks. Don't invent a parent to group them. Express order with `dependencies` and cross-link with `addReferences`. Give each a short, implementation-shaped `# Todos` checklist (3 to 5 items) in its plan and its own plan or SDD session. Decision-only tasks stay top-level, become dependencies of the tasks they gate, and hold any deferral or out-of-scope notes.

## 2. Writing the task

- Pass acceptance criteria as an array: `acceptanceCriteria` on `task_create`, `acceptanceCriteriaAdd` on `task_edit`. Limits: 50 items, 500 characters each. Criteria written into the description aren't parsed; the task shows "No acceptance criteria defined" and nothing reports an error.
- Write plain text. Don't prefix items with `#1`; the board numbers them itself, so a prefix shows as `#1 #1`.
- The description says why; the criteria say what. Definition of Done items are completion hygiene, not criteria; add task-level ones with `definitionOfDoneAdd`.
- Use only labels the board already has. Leave out `ordinal` rather than inventing a value.

```json
{
  "title": "<one-line intended outcome>",
  "description": "<why: problem, trigger or user value>",
  "acceptanceCriteria": ["<plain text, testable>", "<edge case>", "<doc or test expectation>"],
  "type": "bug",
  "priority": "Medium",
  "status": "To Do"
}
```

## 3. Updating tasks

- Add links with `addReferences` and `addDocumentation`; these keep existing entries.
- `dependencies` replaces the whole list. Read the task first, keep its existing dependencies, and add only the approved new IDs.
- Use `acceptanceCriteriaAdd` for approved additions. Replacing criteria with `acceptanceCriteriaSet` needs authorisation for that replacement.
- Before wiring a dependency or reference to an ID you remember, `task_view` it and confirm its title, scope and whether it is live or archived. If a wrong link already exists, explain it and get authorisation before removing it with `removeReferences`.
- Also check the other direction: live tasks may still point at archived IDs.

## 4. Cross-repository dependencies

When a task needs something another repository doesn't have yet (a schema column, seeded data), fix it upstream rather than working around it locally.

1. Explain what is missing, and get approval for the new task and any widened criteria or plan change.
2. Create the upstream task on the verified board, with the right repository label and milestone.
3. Add its ID to the downstream task's existing `dependencies`, cross-link with `addReferences`, and name the blocker in the downstream plan, notes and chat. Use the board's own statuses; don't invent `BLOCKED`.
4. Don't start the dependent work until the upstream task is finished.

## 5. Fixing a wrong split

1. Propose the tasks to keep, their revised scope and criteria, the link and dependency changes, and the exact tasks to archive. Get approval before changing anything. Prefer repurposing tasks you keep over recreating them, and keep their plans, notes, links and dependencies unless removal is approved.
2. Archive the approved tasks. Don't judge success from the `task_archive` response; it can echo the task body as if it were still live.
3. Verify: confirm each ID shows as archived with the expected title, and check the unfiltered live list (no status, milestone or label filter, and not truncated). If you can't establish the archive state, report that gap.
4. Report the verified edited and archived IDs.

Restoring and permanently deleting each need authorisation for the exact action. Before `task_delete`, explain that it removes the record for good and strips incoming dependencies and references from other tasks. Don't delete tasks to tidy numbering. If deletion is approved, archive first, then delete, then create any replacement; never create first expecting an ID to be free.

## 6. Board documents

All project documents live on the Backlog board, never in a repository `docs/` folder. Pass the folder name alone as `path` in `document_create` and name the document with `title`. To link a document to a task, pass the reference `document_create` returned to `addDocumentation`. After `document_update`, verify with `document_view`, not by looking for a file in the workspace.

| Folder (`path`) | Holds |
|---|---|
| `conventions` | How-we-work documents: patterns, coding conventions, document management |
| `specifications` | Feature specifications and specification templates |
| `architecture` | System design, schema structures, design options |
| `analysis` | Research outputs, trade-off studies, coverage analysis |
| `data` | Data dictionaries, seed tables, JSON structures |
| `decisions` | Formal decision records, one per decision |
| `reviews` | Code reviews |
| `proofs` | One proof document per implemented task, title `Proof: TASK-XXX` (written by `sdd-implement`) |
| `validation` | One report per validation round, title `Validation: TASK-XXX round N` (saved by the validator) |
| `working-notes` | Short-lived notes for one task |

Decision records:

- Create a record only for a decision the user approved. Unapproved options stay in the plan as proposals.
- Reuse and link an existing record rather than writing a duplicate.
- One decision per document, about one screen long. Working notes and derivations go in `working-notes`; source tables go in `data`.
- If implementation deliberately departs from a reference method, ask, then append the departure to the feature's decision record. Don't leave it only in a handoff or chat.

```markdown
# Decision: {title}

**Date:** YYYY-MM-DD
**Status:** Decided | Superseded by doc-XXX
**Task:** TASK-XXX
**Author:** {agent or person}

## Context
One short paragraph on the situation that forced the decision.

## Options considered
| Option | Pros | Cons |
|---|---|---|
| Option A | ... | ... |
| Option B | ... | ... |

## Decision
The chosen option, in one sentence.

## Rationale
Two to four sentences on why, citing source data or constraints.

## Consequences
What changes as a result, and what future decisions this rules out.
```

## 7. Report and verify

After creating or changing tasks, `task_view` each one and confirm the criteria rendered as a list, and the parent, milestone, dependencies and links are right. Report each task's ID, title, description, criteria, milestone and type, and say whether the board changes are committed. Board writes are usually left for the user to commit.
