---
name: sdd-implement
version: 2.0.0
description: >
  Implement a planned Backlog task on its branch, with checks, a proof document and a
  commit; resume it in a new session, or fix it after a validation FAIL or review comments
  (SDD Phase 3). Use when asked to implement TASK-X or to start work on a planned task.
requires-mcp: ["backlog"]
---

# Implement skill

Requires MCP server: `backlog`. For Backlog tool details, load `backlog-mcp`.

If the task has the `sdd` label, it is in SDD: load `sdd` too; it holds the checkpoints and Phase 5.

## Before you start

<!-- BEGIN GENERATED: decision before_you_start (edit sdd/references/decisions.yaml, then run sdd/scripts/sdd_decisions.py generate) -->

Before step 1 of the workflow.

From the code repository, run `python "${DROID_PLUGIN_ROOT}/skills/sdd/scripts/sdd_status.py" before TASK-XXX`. It uses the repository's own board (`backlog/config.yml` in that folder or at its git root) if there is one, otherwise `BACKLOG_CWD`, otherwise the repository; add `--board <folder>` if the task is on another board. Act on the first line of its output, not the exit code. `Outcome:` do what it says. `Needs an answer:` get the answer it asks for and rerun with the `--answer` it shows. `Not set up for SDD:` ask the user to add what it names to the board and restart the session. `Can't route:`, or the script can't run: answer the questions below yourself, looking up each input in `${DROID_PLUGIN_ROOT}/skills/sdd/references/inputs.md` only when a question needs it. Start at the top, take the one branch that fits at each level, and state your path, such as `sdd_label is yes → status is In Progress → latest_report is FAIL → Fix run`. If no branch fits, stop and ask the user.

- sdd_label is yes? → go to **Run kind**
- sdd_label is no?
  - status is Done? → Not a run of `sdd-implement` (see Where a task stands in `sdd`)
  - status is In Progress? → go to **Adopt existing**
  - Otherwise
    - has_plan is yes? → go to **Adopt existing**
    - has_plan is no?
      - status is To Do? → Ask the decision gate question; if the user chooses SDD, add the `sdd` label (keeping other labels) and start at Phase 1 (see Decision gate in `sdd`)
      - Otherwise → Outside SDD: skip the SDD-only steps

**Run kind**

- status is To Do? → First run
- status is In Progress?
  - latest_report is FAIL? → Fix run
  - Otherwise
    - pr_changes is yes? → Fix run
    - pr_changes is no? → Resumed run
- Otherwise → Not a run of `sdd-implement` (see Where a task stands in `sdd`)

**Adopt existing**

- user_says_sdd is no? → Outside SDD: skip the SDD-only steps
- user_says_sdd is yes?
  - plan_complete is no? → Add the `sdd` label (keeping other labels; on the parent too, for a subtask), then run `sdd-plan` to complete the plan (the parent's, for a subtask) and get checkpoint #1
  - plan_complete is yes? → Add the `sdd` label (keeping other labels; on the parent too, for a subtask) and the missing checkpoint comments (for a subtask, ask which branching); confirm which branch holds any existing work; then work out the run kind

<!-- END GENERATED -->

## Workflow

Run these steps every time you work on the task: the first run, a resumed session, and fixes after a validation FAIL or review comments while the task isn't `Done`. Before you start (above) says which kind of run this is.

1. Read the task with `task_view`, then every linked document (`document_view` for board documents). On a fix run, also read the latest validation report for this task and the PR's review comments that need a code change; they say what to fix. Don't go on until you have read them.
2. Summarise your understanding and confirm the task is ready:
   - The approval in Required approval below must be on the board.
   - The tasks it depends on must be `Done`.
   - If the plan is missing or unclear, stop and ask. For a subtask with no slice, propose one cut from the parent plan (see `sdd-decompose`).
3. Select the branch by following `sdd-branching`, before any change. On a resumed or fix run, that is the task's existing branch. Keep any existing work.
4. First run only: if the plan has a `Base` line, check it is still current. Run `git diff --stat <Base>..HEAD -- <slice files>`. Changes made by the subtasks the slice lists under Needs are expected; check them against those tasks' final summaries.
   - If the slice still holds, record that with `notesAppend` and go on.
   - If it no longer fits (a file moved, an interface changed, or an earlier task took an approved deviation), stop and propose a revised slice. Don't overwrite the stored plan before approval.
5. First run only: run the baseline checks the project or plan requires, before editing. Record pre-existing failures. Don't invent lint or type-check commands for projects that don't have them.
6. First run only: set the status to `In Progress` with `task_edit`. For the first subtask of a feature, also set the parent to `In Progress` if it is still `To Do`.
7. Do the work:
   - First run: implement the plan.
   - Resumed run: carry on from where the working tree, commits and `Todo N done` notes show the work stopped.
   - Fix run: untick any criterion the latest report marks `Not met` or `Unknown` (`acceptanceCriteriaUncheck`), then fix only the issues routed to implementation and the review comments that need a code change. Directional issues go to the user.
   - Change only files the plan or slice names. If you need more files or scope, stop, explain why, and get approval.
   - Before changing a function's interface, find its callers (see Callers).
   - In the Todos shape, work through `# Todos` in order. After each item, commit it and append `Todo N done` with `notesAppend`. Don't edit the plan to tick items.
8. Run every check the project or plan requires, including the full CI sequence if required. Keep exit codes and full failure output, and mark pre-existing failures. Report what passed, what failed, and what didn't run and why.
9. Commit the task's work on its branch, so the change range ends at the work's final commit; `git status` must show no uncommitted task changes. Don't commit board files unless asked; the board may live in another repository.
10. Write the proof document from that committed state (see Proof document). If none is linked yet, create it with `document_create` (`path: 'proofs'`, title `Proof: TASK-XXX`) and link it with `addDocumentation`, passing the reference `document_create` returned. Otherwise update it with `document_update`, keeping evidence that still holds. It must cover the task's `Proof required` line or, for a single task, the Proof column of its Task Manifest. If you change anything after writing it, commit, rerun the affected checks and update the proof.
11. Close out:
    - Tick the criteria the proof covers (`acceptanceCriteriaCheck`) and the Definition of Done items that are met (`definitionOfDoneCheck`). Leave items that can only be met at or after merge (for example a PR review) for Phase 5.
    - Add notes with `notesAppend` and links with `addReferences`. Never overwrite either.
    - If any criterion, required check or Definition of Done item (other than those left for Phase 5) is unmet, record the blockers and stop.
    - Otherwise append `Summary:` with `notesAppend` (what was built, approved deviations, check results; a fix run adds a new one).
    - In SDD, set the status to `In Review` and hand over to `sdd-validate` (task mode) for the next round. Outside SDD, write `finalSummary` from the summary and set the task to `Done`.

## Required approval

<!-- BEGIN GENERATED: decision required_approval (edit sdd/references/decisions.yaml, then run sdd/scripts/sdd_decisions.py generate) -->

A stored plan or a status alone is not approval.

Run `sdd_status.py approval TASK-XXX` as in Before you start and act on the first line of its output in the same way. If it can't route, answer these questions the same way and state your path, such as `kind is subtask → subtasks_approved is yes → fix_subtask is no → needs_full_plan is no → Approved`.

- kind is task?
  - plan_approved is no? → Stop and ask the user
  - plan_approved is yes?
    - shape is subtasks? → Phase 2 (load `sdd-decompose`)
    - shape is todos, todos_list is no? → Phase 2 (load `sdd-decompose`)
    - shape is unstated? → Stop and ask the user
    - Otherwise → Approved; go on
- kind is subtask?
  - subtasks_approved is no? → Phase 2 on the parent (load `sdd-decompose`)
  - subtasks_approved is yes?
    - fix_subtask is yes?
      - plan_approved is yes? → Approved; go on
      - plan_approved is no? → Stop and ask the user
    - fix_subtask is no?
      - needs_full_plan is yes?
        - plan_approved is yes? → Approved; go on
        - plan_approved is no? → Run `sdd-plan` on the subtask first
      - needs_full_plan is no? → Approved; go on
- Otherwise → Not a run of `sdd-implement` (see Where a task stands in `sdd`)

<!-- END GENERATED -->

## Proof document

The proof shows someone who didn't do the work that each criterion is met.

- Show results (output, file content, a query result, a screenshot), not claims.
- Give the exact command, the directory it ran in, and its exit code.
- Name the criterion each item proves. Map every changed file to a manifest row or an approved deviation.
- Leave out secrets, tokens, credentials and personal data. If you redact something, say so.
- Trim output to the lines that show the result. Save long logs to a file and cite its path.

````markdown
# Proof: TASK-XXX, {title}

## Summary
| Acceptance criterion | Result | Evidence |
|---|---|---|
| {criterion, verbatim} | Met / Not met | §1 |

## Evidence

### 1. {criterion, short name}
What this shows: {one sentence}
Command: `{command}` (run in `{directory}`, exit code {N})
```text
{trimmed output}
```
Artefact: {file path or screenshot, if any}

## Files changed
| File | Manifest row or approved deviation |
|---|---|
| {path from `git diff --name-only <range>`, the change range in `sdd-branching`} | Row 1 |

## Checks
| Check | Result | Notes (mark pre-existing failures) |
|---|---|---|
````

## Callers

When the plan changes a function's interface (a new parameter, a different return type, a rename), find the affected callers before writing code.

1. Load `codebase-memory` to find callers, then confirm each one in the source with direct reads and `Grep`. Include mocks, patches and test helpers.
2. Search the whole repository, not just the plan's file list.
3. Track the callers that need changes. Any outside the approved files need approval first. Say where your search may have missed callers.
