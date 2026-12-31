# SDD routing inputs

<!-- Generated from decisions.yaml by scripts/sdd_decisions.py generate; edit the YAML, not this file. -->

For routing by hand when `scripts/sdd_status.py` can't. Look an input up only when a question needs it.

The board needs the status `In Review` and the label `sdd` in `backlog/config.yml`; if either is missing, ask the user to add it and restart the session. Run `git fetch`. HEAD means the head of the task's branch (fast-forward it first); for a parent, `task/TASK-XXX` HEAD (the integration or shared branch) or, under "PRs to main", the end of the range in the parent's `Feature range: <start>..<end>` comment.

- **status** (To Do / In Progress / In Review / Done): `task_view` status
- **sdd_label** (yes / no): the task has the `sdd` label
- **kind** (parent / subtask / task): `task_view`: has subtasks, or a `Checkpoint #2 approved; branching: <choice>` comment (archived subtasks drop off the list) → parent; has a parent → subtask; otherwise task
- **shape** (single / todos / subtasks / unstated): the approved plan's `**Execution shape:**` line: `Single task` → single, `Single task with Todos` → todos, `Subtasks` → subtasks; unstated if there is no plan or no such line
- **plan_approved** (yes / no): a comment line that is exactly `Checkpoint #1 approved` (a trailing full stop is allowed) on the task itself; a question or a line with more text doesn't count
- **subtasks_approved** (yes / no): a comment line that is exactly `Checkpoint #2 approved; branching: <choice>` (a trailing full stop is allowed) on the parent (the task itself, if it is a parent)
- **todos_list** (yes / no): the plan contains a `# Todos` checklist
- **needs_full_plan** (yes / no): the task's notes contain `Needs full plan`
- **fix_subtask** (yes / no): the plan's `**Status:**` line is `Fix`
- **subtasks_done** (yes / no): every subtask of the parent is `Done`: `task_view` on the parent lists its subtasks (archived ones drop off the list); `task_view` each one for its status
- **report** (none / PASS / FAIL): the latest validation report linked to the task whose range ends at HEAD, skipping rounds up to N if the task has a `Revision approved after round N` comment (use the latest); none if no such report ends at HEAD
- **approval** (yes / no): a comment line that is exactly `Checkpoint #3 approved at <sha>` (task) or `Checkpoint #4 approved at <sha>` (parent), a trailing full stop allowed, whose sha is HEAD, added after the task's latest `Revision approved after round N` comment if it has one
- **latest_report** (none / PASS / FAIL): the latest validation report linked to the task, whatever its range, skipping rounds up to N if the task has a `Revision approved after round N` comment (use the latest); none if there is no such report
- **pr_changes** (yes / no): no if the task references no pull request; otherwise `gh pr view <url> --comments` or the PR's inline comments (`gh api repos/{owner}/{repo}/pulls/<n>/comments`) show a review comment that asks for a code change, with no later commit or reply that addresses it
- **has_plan** (yes / no): the task has a stored plan
- **user_says_sdd** (yes / no): ask the user whether this is SDD work that was already approved
- **plan_complete** (yes / no): the plan (the parent's, for a subtask) has an `**Execution shape:**` line and a Task Manifest with a Proof in each row
