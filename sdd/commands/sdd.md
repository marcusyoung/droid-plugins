---
description: Start SDD work, or show where an SDD task stands
argument-hint: [TASK-ID | description of new work]
---
SDD request: $ARGUMENTS

Load the `sdd` skill.

- A task ID, or nothing while the current branch is `task/<ID>`: follow its "Where a task stands" section for that task. Report the outcome, the path and the next step in a few lines, and don't start the next step without the user's approval.
- A description of work: the user has chosen SDD, so skip the decision gate. If it matches an existing task on the board, confirm that task with the user; otherwise begin Phase 0 for the work described.
- Nothing, and not on a `task/<ID>` branch: ask what to work on.
