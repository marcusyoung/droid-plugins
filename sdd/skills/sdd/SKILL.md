---
name: sdd
version: 2.0.0
description: >
  Entry point for Spec-Driven Development on a Backlog board: decision gate, routes, where
  a task stands, checkpoints and Phase 5 integration. Load first for new features,
  refactors, multi-file changes or new behaviour; the phase skills hold their procedures.
requires-mcp: ["backlog"]
icon: rocket
color: blue
---

# SDD workflow

Requires MCP server: `backlog`.

This skill says which skill each phase loads, what it leaves behind and where to stop. The phase skills hold the procedures; follow them, not this summary. Diagrams for people: `references/sdd-overview.html` and `references/sdd-flow.html`.

## Decision gate

Typo, one-line change, factual answer or config tweak: do it directly. New feature, refactor, multi-file change or new behaviour: ask "This looks like SDD work. Enter the SDD workflow?" with the choices `Enter SDD workflow` and `Handle directly`. If the user declines, don't offer SDD again for this task. Don't ask if the user has already chosen SDD or the task has the `sdd` label. When the user chooses SDD for an existing task, add the `sdd` label with `task_edit` `labels`, keeping its other labels.

## Phases

| Phase | Load | Leaves behind | Ends at |
|---|---|---|---|
| 0 Task setup (if no task exists) | `backlog-mcp`, `backlog-task-authoring`, `sdd-plan` | Task with the `sdd` label, acceptance criteria and Non-goals, after `sdd-plan`'s clarification check | Task ID confirmed |
| 1 Plan | `sdd-plan` | Plan with gateboard, execution shape and Task Manifest | Checkpoint #1 |
| 2 Decompose | `sdd-decompose` | Subtasks with plan slices, or a `# Todos` checklist | Checkpoint #2 (subtasks only) |
| 3 Implement | `sdd-implement`, `sdd-branching` | Committed code, proof document, status `In Review` | Phase 4a |
| 4a Validate task | `sdd-validate` (task mode) | Validation report | Checkpoint #3 |
| 4b Validate feature | `sdd-validate` (feature mode) | The parent's validation report | Checkpoint #4 |
| 5 Integrate | this skill | Merged PR; task `Done` | Merge |

## Routes

Checkpoint #1 approves one execution shape:

- Single task: 0 → 1 → 3 → 4a → #3 → 5 (PR to `main`).
- Single task with Todos: 0 → 1 → 2 (Todos only, no #2) → 3 → 4a → #3 → 5 (PR to `main`).
- Subtasks: 0 → 1 → 2 → #2; then each subtask runs 3 → 4a → #3 → 5, with Phase 1 first if it is marked `Needs full plan`; then the parent runs 4b → #4 → 5. Phase 5 says where each PR goes. Fix subtasks follow the subtask route.

A subtask starts once the subtasks it depends on are `Done`. Independent subtasks may run in parallel in separate worktrees, except under one branch.

## Sessions

- The agent can't start or end sessions. Recommend one session for Phases 0 to 2 on the parent, one per subtask, and one for 4b and 5 on the parent; this keeps the context small. A session waiting for PR review can be resumed.
- When a session's task is finished (after checkpoint #2, Phase 5 or creating fix subtasks), stop, recommend a new session and give its prompt, such as `Implement TASK-12.2`. If the user carries on here, work out where the next task stands as below, not from the conversation.

## Where a task stands

<!-- BEGIN GENERATED: decision where_a_task_stands (edit sdd/references/decisions.yaml, then run sdd/scripts/sdd_decisions.py generate) -->

From the code repository, run `python "${DROID_PLUGIN_ROOT}/skills/sdd/scripts/sdd_status.py" where TASK-XXX`. It uses the repository's own board (`backlog/config.yml` in that folder or at its git root) if there is one, otherwise `BACKLOG_CWD`, otherwise the repository; add `--board <folder>` if the task is on another board. Act on the first line of its output, not the exit code. `Outcome:` do what it says. `Needs an answer:` get the answer it asks for and rerun with the `--answer` it shows. `Not set up for SDD:` ask the user to add what it names to the board and restart the session. `Can't route:`, or the script can't run: answer the questions below yourself, looking up each input in `${DROID_PLUGIN_ROOT}/skills/sdd/references/inputs.md` only when a question needs it. Start at the top, take the one branch that fits at each level, and state your path, such as `status is In Review → sdd_label is yes → kind is task → plan_approved is yes → shape is single → todos_list is yes → report is PASS → approval is no → Checkpoint #3`. If no branch fits, stop and ask the user.

- status is Done? → Nothing to do; a new problem is a new task
- status is To Do, In Progress or In Review?
  - sdd_label is no? → Not in SDD yet (see Before you start in `sdd-implement`)
  - sdd_label is yes? → go to **By kind**

**By kind**

- kind is parent?
  - plan_approved is no? → Phase 1 (load `sdd-plan`)
  - plan_approved is yes?
    - subtasks_approved is no? → Phase 2 (load `sdd-decompose`)
    - subtasks_approved is yes?
      - subtasks_done is no? → The subtask that is `In Progress` or `In Review`, if there is one; otherwise the first `To Do` subtask whose dependencies are `Done`. Route it from the top and recommend a session on it
      - subtasks_done is yes? → go to **Parent review**
- kind is subtask?
  - subtasks_approved is no? → Phase 2 on the parent (load `sdd-decompose`)
  - subtasks_approved is yes?
    - needs_full_plan is yes, plan_approved is no? → Phase 1 (load `sdd-plan`)
    - Otherwise → go to **Task by status**
- kind is task?
  - plan_approved is no? → Phase 1 (load `sdd-plan`)
  - plan_approved is yes?
    - shape is subtasks? → Phase 2 (load `sdd-decompose`)
    - shape is todos, todos_list is no? → Phase 2 (load `sdd-decompose`)
    - shape is unstated? → Stop and ask the user
    - Otherwise → go to **Task by status**

**Parent review**

- status is To Do or In Progress? → Phase 4b, which sets `In Review` (load `sdd-validate` in feature mode)
- status is In Review?
  - report is none? → Phase 4b, which sets `In Review` (load `sdd-validate` in feature mode)
  - report is FAIL? → Loops and exits
  - report is PASS?
    - approval is no? → Checkpoint #4 (see Checkpoints)
    - approval is yes? → Phase 5 (see Phase 5: integrate)

**Task by status**

- status is To Do or In Progress? → Phase 3 (load `sdd-implement`, `sdd-branching`)
- status is In Review?
  - report is none? → Phase 4a (load `sdd-validate` in task mode)
  - report is FAIL? → Loops and exits
  - report is PASS?
    - approval is no? → Checkpoint #3 (see Checkpoints)
    - approval is yes? → Phase 5 (see Phase 5: integrate)

<!-- END GENERATED -->

A new commit after an approval sends the task back to 4a (or 4b), so the approval is repeated.

## Checkpoints

At each checkpoint, stop and wait for the user, then record the approval with `commentsAppend` (#2 only once the subtasks exist; see the table). `<sha>` is the full SHA of the task's HEAD: the head of its branch after `git fetch`, not whatever is checked out (for a parent, see HEAD in `references/inputs.md`). `sdd_status.py` prints it on its `HEAD:` line.

| # | The user approves | Comment | Then |
|---|---|---|---|
| 1 | Plan, gateboard and execution shape. No code before this. | `Checkpoint #1 approved` | `sdd-plan` step 10, then Phase 2 or 3 |
| 2 | Subtasks, criteria, plan slices and branching | `Checkpoint #2 approved; branching: <choice>` (on the parent; `<choice>` is `child PRs`, `one branch` or `PRs to main`) | `sdd-decompose` creates and checks the subtasks, then adds this comment (its step 7); recommend a new session |
| 3 | One task's summary and PASS validation report at HEAD | `Checkpoint #3 approved at <sha>` | Phase 5 for the task |
| 4 | The parent's PASS validation report at its HEAD | `Checkpoint #4 approved at <sha>` (on the parent) | Phase 5 for the parent |

## Phase 5: integrate

1. With authorisation, push and open the PR shown in the branching table in `sdd-branching`, and link it with `addReferences`. If the task already references a PR, push to it.
2. Read the PR's review comments with `gh pr view <url> --comments` and its inline comments with `gh api repos/{owner}/{repo}/pulls/<n>/comments`. Route a review comment that needs a code change as in Loops and exits.
3. Merge only with authorisation, or confirm with `gh pr view` that the user has merged. Add the comment `Merged as <sha>` for the record.
4. Tick Definition of Done items left for this phase. Write `finalSummary`: for a task, from its latest `Summary:` note; for the parent, a summary of the whole feature from the subtasks' final summaries and its validation report, after ticking the criteria that report shows as met. Set `Done`.

If the table shows no PR for the task, push with authorisation if it says to, then do step 4.

## Loops and exits

<!-- BEGIN GENERATED: decision loops_and_exits (edit sdd/references/decisions.yaml, then run sdd/scripts/sdd_decisions.py generate) -->

Answer the questions from the top; at each level exactly one branch fits. Look up an input only when a question needs it; each block lists its inputs and where to find them. State the path you took in one line, such as `issue is implementation → three_fails is no → issue_in is parent → Create fix subtasks`. If no branch fits, stop and ask the user.

Inputs:
- **issue** (implementation / directional / stale_slice): implementation: a bug, missed criterion or missing proof; directional: wrong approach or scope; stale_slice: `sdd-implement` step 4 found the slice no longer fits
- **issue_in** (open_task / parent / done_subtask / done_task): open_task: a task or subtask not yet `Done`; parent: found in a session on the parent (a 4b FAIL or its PR), wherever the cause; done_subtask: a `Done` subtask, found while working on another subtask; done_task: a `Done` single task or feature
- **three_fails** (yes / no): three FAIL rounds on the same gate and criterion or file

Questions:

- issue is directional? → Stop, present it, and propose a plan revision or a new task; don't patch it in. Once the user approves a revision: update the plan and criteria, add `Revision approved after round N` (N: the task's latest report round, or 0) to each task whose plan or criteria changed, untick the changed criteria, set `In Progress` and route again
- issue is stale_slice? → `sdd-implement` stops and proposes a revised slice
- issue is implementation?
  - three_fails is yes? → Stop, present the reports, and ask whether to revise the plan, split the task or keep fixing
  - three_fails is no?
    - issue_in is open_task? → Set `In Progress` and do a fix run of `sdd-implement` on the same branch; 4a follows with no checkpoint
    - issue_in is parent? → Create fix subtasks; never reopen a `Done` subtask (see Fix subtasks in `sdd-decompose`)
    - issue_in is done_subtask? → Never reopen it: note it on the parent with `notesAppend`, tell the user and carry on; recommend a session on the parent to create fix subtasks
    - issue_in is done_task? → A new problem is a new task

<!-- END GENERATED -->

## Hard rules

- Authorisation means the user approved that exact action in this conversation. Pushes, PRs, merges, branch deletion, and changes to a task's description or criteria always need it. A checkpoint comment records a decision for later sessions; it doesn't authorise a push or merge.
- If a result is unsatisfactory, keep the existing plan and notes, explain the proposed revision, and ask before replacing them. Suggest a fresh session if that would help.
