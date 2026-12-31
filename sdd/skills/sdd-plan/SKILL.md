---
name: sdd-plan
version: 2.0.0
description: >
  Research a Backlog task and write a self-contained implementation plan into it, with a
  plan audit, execution shape and Task Manifest, then present it for approval (SDD
  Phase 1). Use when asked to plan TASK-X or when a task has no plan yet.
requires-mcp: ["backlog"]
---

# Plan skill

Requires MCP server: `backlog`. For Backlog tool details, load `backlog-mcp`.

## Workflow

1. Read the task with `task_view`: description (including Non-goals), acceptance criteria, and linked documents.
2. Run the clarification check below, unless SDD Phase 0 already ran it for this task.
3. If the task already has a plan, check it against the current code; propose changes and get approval before replacing it with `planSet`. A `Needs full plan` slice is simply replaced in step 7.
4. Gather decision evidence with the decision evidence sweep below.
5. Search related tasks with `task_search` for work that constrains or depends on this one.
6. Explore the code: load `codebase-memory`, choose the evidence tier you need and start its droid (`codebase-memory-scout` for Scout, `codebase-memory` for Verify, `codebase-memory-auditor` for Auditor), then read the source it points to. If the repository isn't indexed or its index is stale, index it first with `index_repository`. If you can't start a droid, use the graph tools yourself at that tier.
7. Write the plan into the task with `task_edit` `planSet`. It must stand on its own, so put any architectural context it needs in the plan body. Cover:
   - the approach and why;
   - files to create or change;
   - constraints, risks and open questions;
   - steps and their dependencies;
   - the Non-goals that apply, citing the task description, plus any you propose to add;
   - the `**Execution shape:**` line and the reasons for it (see Execution shape);
   - the plan audit gateboard, then the Task Manifest, at the end.
8. Run the plan audit. Fix failures and rerun it after every revision.
9. Present the plan for checkpoint #1. If a REQUIRED gate still fails, say the plan is not ready and name the gate.
   - Save the plan to a file outside the repository, load `plannotator`, and open the file with its approval gate. Annotations without an approval are feedback, not approval.
   - If Plannotator is unavailable, present the plan and gateboard in chat.
   - **Stop until the user approves. Write no code before then.** If the user asks for changes, revise, rerun the audit and present again.
10. After approval:
    - If the plan changed during review, write the approved text with `planSet` and check it with `task_view`.
    - Add the comment `Checkpoint #1 approved` to the task with `commentsAppend`. Later sessions look for this comment.
    - Add any approved new Non-goals to the task description.
    - For a subtask whose notes contain `Needs full plan`, replace the `Proof required:` and "Files affected" lines in its description with the approved manifest's Proof and Files. Approval at checkpoint #1 covers this edit.
    - Create one decision record for each significant decision the user approved, following "Board documents" in `backlog-task-authoring`. Unapproved choices stay in the plan as proposals.
    - Link the decision records and relevant existing documents with `addDocumentation`. Use the `documentation` field, which replaces the whole list, only if the user asks for that.

## Clarification check

1. State exactly `Clarification status: sufficient` or `Clarification status: insufficient, questions follow`.
2. If it is insufficient, ask with `AskUser`, giving options and a recommended answer for each question.
3. Repeat the check with the answers until it is sufficient.

## Decision evidence sweep

1. List the plan's consequential decisions: data sources, methods, default values, definitions, and any choice a domain expert would need to confirm.
2. For each one, search the project knowledge base and the board's `decisions` and `working-notes` documents. Read the document that records the choice.
3. Before proposing a new mechanism, check whether related code already encodes the same contract, and reuse it.
4. In the plan, cite the document (doc-NNN) that settles each decision, and propose edits where evidence is relevant but uncited. Credit a person or an email only if that document names them.
5. If evidence overturns wording the task or plan already carries, update every place that repeats it once the user approves the new text. Don't hold an agreed text change behind an unrelated open question.

## Plan audit

The audit checks the plan, not the code. A REQUIRED gate that still fails after revision blocks the plan. A FLAG gate does not block but must be shown.

| Gate | Type | Passes when |
|---|---|---|
| A1 Traceability | REQUIRED | Every acceptance criterion maps to at least one manifest row, and every row maps to a criterion or to supporting work the plan justifies. |
| A2 Verifiable proof | REQUIRED | Every row's Proof meets the Proof rule in Task Manifest. "Works correctly" fails. |
| A3 Open questions | REQUIRED | No open question blocks a row. Any that remain name the row they affect, and the user has agreed to defer them. |
| A4 Standards reviewed | REQUIRED | The applicable AGENTS.md files and the project's check commands were read, and the plan's checks use them. |
| A5 Execution shape | REQUIRED | The plan's `**Execution shape:**` line names one shape, and its reasons match the table in Execution shape. |
| F1 Regression blind spots | FLAG | Callers, shared data and existing tests the change could break are named, with how each will be checked. |
| F2 Non-goal leakage | FLAG | No row does work listed under Non-goals. |

Gateboard format:

```markdown
## Plan audit

| Gate | Status | Evidence |
|---|---|---|
| A1 Traceability | PASS | AC1 → row 1; AC2 → row 2 |
| A2 Verifiable proof | PASS | All rows name a command or test |
| A3 Open questions | PASS | None open |
| A4 Standards reviewed | PASS | AGENTS.md (root), pytest |
| A5 Execution shape | PASS | Todos: rows 1–2 share one module and fit one session |
| F1 Regression blind spots | FLAG | parse_date() is also used by src/import.py; row 1's proof covers it |
| F2 Non-goal leakage | PASS | None |
```

## Execution shape

Propose one shape, with reasons, for approval at checkpoint #1. Judge by coupling, size and risk, not by counting rows or files. Put it on a line of its own, exactly as `**Execution shape:** Single task`, `**Execution shape:** Single task with Todos` or `**Execution shape:** Subtasks`; `sdd_status.py` in the `sdd` skill reads it.

| Shape | Choose when |
|---|---|
| Single task | The manifest has one row. |
| Single task with Todos | The rows are tightly coupled (their in-between states are not useful on their own), the whole change fits one session with room to spare, one review and one validation make sense, and no row needs its own plan. |
| Subtasks | Any of these: the work is too big for one session; rows can be reviewed or shipped on their own; a row is risky enough to deserve its own validation; a row's approach is uncertain; rows could usefully run in parallel. |

When the signals conflict, choose subtasks if one session would come close to its context limit; otherwise choose Todos.

A feature lives on one board and changes one code repository. If rows span repositories or boards, stop and ask the user to split the work into separate tasks.

For a subtask marked `Needs full plan`, the manifest must have one row, so the shape is Single task. If it needs more rows, stop and go back to the user to split it into sibling subtasks; don't create grandchildren.

## Task Manifest

The plan ends with a Task Manifest. Each row becomes a subtask or a todo.

```markdown
## Task Manifest

| # | Title | Files | Depends On | Labels | Acceptance Criterion | Proof |
|---|---|---|---|---|---|---|
| 1 | Add date parser + tests | src/dates.py, tests/test_dates.py | — | logic | parse_date() accepts ISO and UK dates and rejects anything else | `pytest tests/test_dates.py` reports 0 failures |
| 2 | Show parsed dates in the report | src/report.py, tests/test_report.py | 1 | view | The report header shows dates as DD/MM/YYYY | `pytest tests/test_report.py -k dates` passes; screenshot of the report header |
```

Rows:

- Title: short and imperative. Files: paths relative to the project root. Depends On: row numbers needed first, or `—`. Labels: labels the board already has.
- Acceptance Criterion: one concrete, checkable statement, not a list.
- Proof: how someone who didn't do the work can see it is done: an exact command and its expected result, a named test, a query or file result, or a captured UI state. It must be repeatable and must not show secrets.
- One row is one outcome that can be checked on its own; file count doesn't set boundaries. Keep code and its tests in the same row, and split view from logic only when each can be built and checked alone.
- Open questions and risks go in the plan body, not the manifest.
