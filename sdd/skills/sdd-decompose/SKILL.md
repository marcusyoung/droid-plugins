---
name: sdd-decompose
version: 2.0.0
description: >
  Decompose an approved plan or feature into Backlog tasks with descriptions and
  acceptance criteria, or apply the Todos shape to a single task. Use after planning, or
  when asked to decompose, split into tasks, or create tasks for a feature.
requires-mcp: ["backlog"]
---

# Decompose skill

Requires MCP server: `backlog`. Load `backlog-mcp` for tool details and `backlog-task-authoring` for task structure and board documents.

First check that the task has a `Checkpoint #1 approved` comment; if not, stop and ask. Then apply the execution shape approved at checkpoint #1:

- Subtasks: follow the workflow below.
- Single task with Todos: follow Todos shape. There is no checkpoint #2.
- Single task: there is nothing to decompose.

For an implementation issue found in a session on the parent, or noted on it from a `Done` subtask, see Fix subtasks. Outside SDD, see the last section.

## Workflow (subtasks)

1. Read the parent with `task_view`: description (including Non-goals), acceptance criteria, plan, Task Manifest and milestone.
2. Draft one subtask per manifest row, using the manifest as approved: don't re-derive tasks from prose or change approved boundaries or criteria. Each draft has a title, a description (see Subtask description), acceptance criteria, dependencies, labels, references, documentation (including relevant decision records) and a plan slice (see Plan slices).
3. Present the drafts for checkpoint #2 and stop. Show each draft's description, criteria and plan slice, and list any row marked `Needs full plan` with its reason. Ask which branching the user wants: `child PRs` (the default: a child branch and PR per subtask), `one branch` (sequential commits) or `PRs to main` (see `sdd-branching`). **Stop until the user approves.**
4. Create all the subtasks with `task_create`, rows without dependencies first. If some already exist from an interrupted run, create only the missing ones. Set `parentTaskId` to the parent, `milestone` to the parent's milestone and `labels` to the row's labels plus `sdd`. Pass criteria as plain strings in `acceptanceCriteria`, and give dependencies as task IDs.
5. Once every subtask exists, replace row numbers with task IDs in each plan slice and store it with `task_edit` `planSet`. For a `Needs full plan` slice, in the same `task_edit`, append `Needs full plan: <reason>` to the subtask's notes with `notesAppend` (read by `sdd-plan` and `sdd-implement`).
6. Check each subtask with `task_view`:
   - parent, title, milestone, labels and dependencies;
   - criteria, listed as criteria rather than prose;
   - the `Proof required` and `Non-goals` lines in the description;
   - the plan slice, with its Base and Status lines, and the `Needs full plan` note where the slice has one;
   - references and documentation.

   Report any mismatch and resolve it with the user before step 7; a successful create response doesn't prove the task is right.
7. Add the comment `Checkpoint #2 approved; branching: <choice>` to the parent with `commentsAppend`, where `<choice>` is `child PRs`, `one branch` or `PRs to main`. Later sessions treat this comment as the end of Phase 2.
8. Report the created IDs and stop. Recommend a new session for Phase 3 and give the prompt for the first subtask (see `sdd` Sessions).

## Manifest to subtask

| Manifest column | Subtask field |
|---|---|
| Title | Title, verbatim |
| Files | "Files affected" in the description, and `references` |
| Depends On | `dependencies`, as task IDs |
| Labels | `labels`, verbatim, plus `sdd` |
| Acceptance Criterion | `acceptanceCriteria`, approved wording verbatim. Don't append "and all tests pass" or otherwise widen it. |
| Proof | `Proof required:` line in the description, verbatim |

## Subtask description

Write a short paragraph or line for each:

- What the task implements and why.
- Files affected.
- Risks and constraints, as concrete warnings ("the API returns numbers as strings; convert them with `int()`").
- What it provides for later tasks.
- `Proof required:` the manifest Proof, verbatim.
- `Non-goals (from TASK-XXX):` the parent's Non-goals that bear on this row, verbatim.

The subtask must make sense without the parent plan, so don't point to it.

## Plan slices

Each subtask gets its own plan, cut from the approved parent plan, so `sdd-implement` can start without a new planning round.

- Use only the approved parent plan and the subtask's manifest row. Do no new research and make no new decisions. A choice the parent plan doesn't settle is an open question for checkpoint #2.
- Make the slice self-contained. Restate what the implementer needs rather than pointing to the parent plan. Naming sibling tasks for inputs and outputs is fine.
- Record `Base`: after `git fetch`, the head of `origin/task/TASK-XXX` if the integration branch exists, otherwise of `origin/main`. `sdd-implement` uses it to check whether the slice is still current.
- Mark a slice `Needs full plan`, with the reason, when the parent plan gives no approach for the row, the row's files are unknown, or a deferred open question (gate A3) affects it. That subtask runs `sdd-plan`, with its own checkpoint #1, before implementation.

````markdown
**Base:** {commit SHA}
**Status:** Slice of approved parent plan | Needs full plan: {reason} | Fix

### Approach
{the parent plan's approach for this row, in 1–3 sentences}

### Steps
1. {step}

### Files
- `{path}`: create | modify; {what changes}

### Risks and constraints
- {concrete warning carried from the parent plan}

### Inputs and outputs
- Needs: {what earlier tasks provide, by task ID}
- Enables: {what later tasks rely on, by task ID}
````

The Proof stays in the description and isn't repeated in the slice.

## Todos shape

Checkpoint #1 already approved the breakdown. Before implementation:

1. Add each manifest row's criterion to the task with `acceptanceCriteriaAdd`, unless an existing criterion already says it. Approving the manifest at checkpoint #1 covers this change.
2. Append a `# Todos` checklist to the plan with `planAppend`: one item per row, in dependency order, each naming its Files and Proof.
3. Check both with `task_view`.

## Fix subtasks

Use for an implementation issue found in a session on the parent (a 4b FAIL or the parent's PR review), wherever its cause, and for an issue in a `Done` subtask that another subtask's session noted on the parent. Run it on the parent, preferably in its own session. Never reopen a `Done` subtask; each issue becomes a new fix subtask.

1. Draft one fix subtask per issue:
   - Title `Fix: {issue}`.
   - A description as in Subtask description, stating what is wrong and its evidence (the parent's validation report or the review comment). With no manifest row, propose its `Proof required:` line for approval.
   - Acceptance criteria that state the correct behaviour.
   - A plan in the plan slice format, with `**Status:** Fix` and `Base` recorded as for slices.
   - Dependencies: the unfinished subtasks it needs. Subtasks that need the fix get it in step 5.
2. Present the drafts to the user and stop. Approval here is each fix subtask's checkpoint #1. **Stop until the user approves.**
3. Create each with `task_create`: `parentTaskId` the parent, `milestone` the parent's milestone, `labels` including `sdd`, criteria as plain strings. Then, in one `task_edit`, store its plan with `planSet`, add the comment `Checkpoint #1 approved` with `commentsAppend`, and link the parent's validation report with `addDocumentation` or the review comment's URL with `addReferences`.
4. If the parent is `In Review`, set it to `In Progress`. Phase 4b sets it back to `In Review` once every subtask is `Done`.
5. If an unfinished subtask needs the fix, add the fix subtask to that subtask's `dependencies`, keeping its existing IDs.
6. Check each with `task_view`, report the IDs and stop. Recommend a new session for each fix subtask, which runs 3 → 4a → #3 → 5 like any subtask.

## Outside SDD

- Follow-up work on one existing task becomes its subtasks. Use the workflow above; write plan slices only if an approved plan exists.
- A new set of independent workstreams becomes flat top-level tasks, as `backlog-task-authoring` section 1 describes.
- With no Task Manifest, search for prior work (`task_search`, `document_search`), read the relevant code, size tasks by the row rules in `sdd-plan`'s Task Manifest section, and get the breakdown approved before creating anything.
- With no parent to inherit from, find the milestone with `task_list` filtered by `milestone`. If it is unclear, ask.
- If the user approves a new design decision here, record it following "Board documents" in `backlog-task-authoring`.
