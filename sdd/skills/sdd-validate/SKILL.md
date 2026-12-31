---
name: sdd-validate
version: 1.0.0
description: >
  Validate an implemented Backlog task (task mode) or a whole multi-subtask feature
  (feature mode) against its acceptance criteria, Non-goals, plan, and proof documents,
  and return a PASS/FAIL validation report. Use as SDD Phase 4, or when asked to validate
  TASK-X.
requires-mcp: ["backlog"]
---

# Validate skill

Requires MCP server: `backlog`. For Backlog tool details, load `backlog-mcp`.

Validation checks finished work against what was approved. It reports and does not fix.

## Modes

| Mode | Use for | Checked against | Change range |
|---|---|---|---|
| Task | A single task or one subtask, after `sdd-implement` (Phase 4a) | The task's acceptance criteria; its Non-goals and, for a subtask, the parent's; its plan or plan slice; its `Proof required` line or, for a single task, its manifest Proof; its proof document | From the start of the task's work to the branch HEAD (see Change range in `sdd-branching`). Fix runs don't move the start, so all rounds are checked together. |
| Feature | The parent, once every subtask is `Done` (Phase 4b) | The parent's acceptance criteria and Non-goals; its Task Manifest and plan audit; every subtask's proof document and latest validation report | The feature range in the branching table in `sdd-branching`, ending at the parent's HEAD. Record both SHAs in the report. |

## Orchestrating session

1. Feature mode: if the parent is `To Do` or `In Progress` and every subtask is `Done`, set it to `In Review`.
2. Check out what is being validated, with no uncommitted changes outside the board's files. Task mode: the task's branch (see `sdd-branching`). Feature mode: after `git fetch`, the integration branch fast-forwarded to `origin/task/TASK-XXX` or, under "PRs to main", the end commit of the change range agreed with the user. Under "PRs to main", record that range on the parent with `commentsAppend` as `Feature range: <start>..<end>` (full SHAs) before validating.
3. Start a fresh `worker` subagent with the mode, task ID, repository path, change range and this skill's path. Give it none of your own conclusions, so its judgement stays independent. If no subagent is available, validate in this session and say so in the report.
4. Spot-check at least one evidence item for each FAIL gate and each HIGH or CRITICAL issue against the repository. Don't redo the whole validation. If a spot-check contradicts the report, say so when you present it.
5. Act on the result:
   - PASS: present the report at checkpoint #3 (task mode) or #4 (feature mode), then follow that checkpoint and Phase 5 in `sdd`.
   - FAIL with implementation issues only: follow Loops and exits in `sdd`, which stops at a third FAIL. Otherwise, task mode: set the task to `In Progress` and go straight back to `sdd-implement` on the same task, with no checkpoint. Feature mode: present the report and propose fix subtasks (see Fix subtasks in `sdd-decompose`).
   - Any directional issue: stop and present it to the user.

## Validator subagent

1. Read the records with the Backlog tools: `task_view` for the task (for a subtask, also the parent; in feature mode, every subtask) and `document_view` for each proof document and earlier validation report. You need the acceptance criteria, Non-goals, plan or slice, gateboard, Task Manifest, notes, comments, references, the latest `Summary:` note of the task being validated, the final summaries of `Done` subtasks, proofs and earlier reports.
2. Set the round number N: the number of `Validation: TASK-XXX round` reports for this task ID already linked to the task, plus one.
3. Collect the change set with `git diff --name-only <range>` and `git log --oneline <range>`.
4. Rerun proof commands.
   - Task mode: rerun each cited command that is read-only or safe to repeat, and compare with the recorded result. For long suites, rerun the narrowest command that covers the criterion.
   - Feature mode: run the project's required check sequence once at the end of the feature range.
   - Never rerun commands that deploy, write to shared systems or delete data; mark them "not rerun" with the reason. Don't edit tracked files.
5. Evaluate gates A to F for the mode.
6. Write the report using the template. From round 2, fill in Previous round and Changes since previous round. Route each issue: `sdd-implement` for an implementation issue (a bug, a missed criterion, a missing proof), `user` for a directional one (wrong approach or scope).
7. Save the report with `document_create` (`path: 'validation'`, title `Validation: TASK-XXX round N`) and link it to the task with `addDocumentation`, passing the reference `document_create` returned. Return the document ID and the Overall result. Don't change task status or anything else on the board.

## Gates

A task's Files list is its plan or slice Files and its "Files affected" line or, for a single task or a `Needs full plan` subtask, the Files of its own Task Manifest.

| Gate | Fails when (task mode) | Fails when (feature mode) |
|---|---|---|
| A Severity | Any CRITICAL or HIGH issue is open. | Same. |
| B Criteria coverage | Any of the task's acceptance criteria is `Not met` or `Unknown`. | Any of the parent's acceptance criteria is `Not met` or `Unknown` across the combined work. |
| C Proofs | The task has no proof document, a cited proof can't be found, or a rerun contradicts the recorded result. | A subtask lacks a proof document or a PASS validation report for its latest round, or the required check sequence fails. |
| D Scope integrity | A changed core source file is outside the task's Files list with no approved deviation in the notes, or the change does Non-goal work. | A changed core source file maps to no subtask, or the combined change does Non-goal work. Under "PRs to main", map files through the subtasks' merged PRs; a file changed in the range only by commits outside those PRs isn't the feature's: list it as unrelated, and don't fail on it. |
| E Standards | Applicable AGENTS.md rules or required project checks weren't followed, or a required check was skipped without a recorded reason. | Same, for the whole feature range. |
| F Sanitisation | A proof or the report contains a secret, token, credential or personal data. Give its location without repeating it. | Same. |

## Severity

| Level | Examples |
|---|---|
| CRITICAL | A secret or personal data exposed; a criterion demonstrably broken; risk of data loss. |
| HIGH | A criterion `Unknown`; a proof contradicted on rerun; an unmapped core source change; Non-goal work. |
| MEDIUM | An unmapped supporting file (test fixture, config, docs); a proof that passes but doesn't directly show the criterion; an optional check skipped. |

## Report template

````markdown
# Validation: TASK-XXX round N, {title}

**Date:** YYYY-MM-DD
**Mode:** task | feature
**Range:** {start SHA}..{end SHA} (full SHAs; the end is the HEAD validated)
**Validator context:** fresh subagent | same session
**Previous round:** doc-NNN | none
**Overall:** PASS | FAIL

## Gates
| Gate | Status | Note |
|---|---|---|
| A Severity | PASS | |
| B Criteria coverage | PASS | |
| C Proofs | PASS | |
| D Scope integrity | PASS | |
| E Standards | PASS | |
| F Sanitisation | PASS | |

## Acceptance criteria coverage
| Criterion | Status (Met / Not met / Unknown) | Evidence (proof §, command, file:line, or subtask ID) |
|---|---|---|

## Scope integrity
| File | Files-list entry, subtask, or approved deviation | Core or supporting | Status |
|---|---|---|---|

## Issues
| # | Severity | Gate | Issue | Evidence | Route (sdd-implement / user) |
|---|---|---|---|---|---|

## Changes since previous round
{Which earlier issues are resolved, which remain, and anything new. Omit in round 1.}

## Evidence appendix
| Command | Directory | Exit code | Rerun? | Matches proof? |
|---|---|---|---|---|
````
